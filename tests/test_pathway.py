# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""One call for carbon and cost, with every part of a row marked."""

from dataclasses import replace

import pytest
from test_dated_stages import cost_case
from test_renovation import case, needs_installing_measures  # noqa: F401
from test_renovation_cost import library  # noqa: F401

from epsm_lca import (
    AssessmentSettings,
    CostSettings,
    assess_pathway,
    assess_renovation,
    assess_renovation_cost,
)
from epsm_lca.replacement import ServiceLife


def test_rows_split_carbon_by_module_group(case):  # noqa: F811
    *_, two, settings, energy = case
    dated = replace(settings, start_year=2027, stage_years=(2027, 2035))
    result = assess_pathway(two, dated, energy=energy)
    assert result.complete and result.cost is None
    baseline, windows, insulation = result.rows
    assert (baseline.year, windows.year, insulation.year) == (None, 2027, 2035)
    assert windows.measure_ids == ("windows",)
    # 10 m2 of windows: 20 kg/m2 to make and fit, 2 kg/m2 to remove the old.
    assert windows.carbon["A1-A5"] == pytest.approx(200)
    assert windows.carbon["C"] == pytest.approx(20)
    assert insulation.carbon["A1-A5"] + insulation.carbon["C"] == pytest.approx(500)
    assert insulation.carbon["B6"] == pytest.approx(8 * 900 + 22 * 800)
    assert insulation.carbon["total"] == pytest.approx(25300)
    assert insulation.carbon["savings"] == pytest.approx(4700)
    assert insulation.carbon["B4"] is None
    marks = {part: mark["status"] for part, mark in insulation.coverage.items()}
    assert marks == {
        "materials": "covered",
        "replacements": "excluded",
        "existing_components": "excluded",
        "energy": "covered",
        "end_of_life": "excluded",
        "investment": "excluded",
        "operating_cost": "excluded",
        "replacement_cost": "excluded",
    }
    assert result.carbon == assess_renovation(two, dated, energy=energy)
    flat = result.table()[2]
    assert flat["B6_kgco2e"] == insulation.carbon["B6"]
    assert flat["energy_coverage"] == "covered"
    assert "try .table()" in repr(result)


@needs_installing_measures
def test_missing_inputs_mark_their_part_and_stay_unknown(case):  # noqa: F811
    *_, two, settings, energy = case
    partial = {step: energy[step] for step in (0, 1)}
    counted = replace(
        settings,
        include_replacements=True,
        service_lives={"windows": ServiceLife(20, "Teaching assumption")},
    )
    result = assess_pathway(two, counted, energy=partial)
    last = result.rows[2]
    assert last.status == "incomplete"
    assert last.carbon["B6"] is None and last.carbon["total"] is None
    assert last.carbon["A1-A5"] is not None
    assert last.coverage["materials"]["status"] == "covered"
    assert last.coverage["energy"]["status"] == "incomplete"
    assert last.coverage["energy"]["reasons"]
    assert last.coverage["replacements"] == {
        "status": "incomplete",
        "reasons": ["insulation: service life is missing"],
    }
    assert result.rows[1].status == "complete"
    assert set(last.to_dict()) == {
        "step",
        "year",
        "measure_ids",
        "status",
        "carbon",
        "cost",
        "coverage",
    }


def test_carbon_and_cost_come_from_one_call_on_one_basis(library):  # noqa: F811
    renovations, after, energy, price = cost_case(library)
    lca = AssessmentSettings.from_building(
        after,
        period_years=60,
        start_year=2027,
        stage_years=(2035,),
        catalogue=library,
        renovations=renovations,
        material_modules=("A1A3",),
        include_energy=False,
    )
    lcc = CostSettings.from_catalogue(
        renovations, **lca.cost_basis(), discount_rate=0.03, carrier_prices=price
    )
    result = assess_pathway(after, lca, lcc, energy=None)
    stage = result.stages[0]
    assert stage.coverage["operating_cost"]["status"] == "incomplete"
    assert stage.cost["global_cost"] is None
    priced = assess_renovation_cost(after, lcc, energy=energy)
    energy_lca = replace(lca, include_energy=True)
    full = assess_pathway(after, energy_lca, lcc, energy=energy)
    stage = full.stages[0]
    assert stage.cost["currency"] == "SEK"
    assert stage.cost["investment"] == pytest.approx(priced.stages[0].total)
    assert stage.cost["investment_present_value"] == pytest.approx(
        priced.stages[0].total / 1.03**8
    )
    assert stage.cost["global_cost"] == pytest.approx(priced.global_cost(1))
    assert stage.cost["simple_payback_years"] == pytest.approx(
        priced.simple_payback_years(1)
    )
    assert full.baseline.cost["investment"] == 0.0
    assert full.baseline.cost["global_cost"] == pytest.approx(priced.global_cost(0))
    assert stage.coverage["investment"]["status"] == "covered"
    assert stage.coverage["replacement_cost"]["status"] == "excluded"
    # No electricity factor was given, so the energy part of carbon is open.
    assert stage.coverage["energy"]["status"] == "incomplete"
    assert stage.status == "incomplete"
    with pytest.raises(ValueError, match="different basis: period_years"):
        assess_pathway(after, lca, replace(lcc, period_years=50, carrier_prices={}))
    with pytest.raises(ValueError, match="stage_years"):
        assess_pathway(after, lca, replace(lcc, stage_years=(2030,)))


def test_every_result_has_the_shared_results_shape(case, tmp_path):  # noqa: F811
    import json

    pytest.importorskip("pandas")
    pytest.importorskip("matplotlib")
    *_, two, settings, energy = case
    dated = replace(settings, start_year=2027, stage_years=(2027, 2035))
    partial = {step: energy[step] for step in (0, 1)}
    lcc = CostSettings({}, **dated.cost_basis())
    result = assess_pathway(two, dated, lcc, energy=partial)
    carbon, cost = result.carbon, result.cost
    step = carbon.to_dict()["stages"][0]
    from epsm_lca import LCAResult

    single = LCAResult("complete", 10, 20, 30)
    for item in (result, carbon, cost, single):
        frame = item.to_dataframe()
        assert len(item.table()) >= 1 and frame is not None
        text = repr(item)
        assert (
            len(text) <= 160 and "\n" not in text and ("try" in text or "see" in text)
        )
        for name in ("out.csv", "out.xlsx", "out.json"):
            folder = tmp_path / type(item).__name__
            folder.mkdir(exist_ok=True)
            written = item.export(folder / name)
            assert written.is_file() and len(list(folder.iterdir())) <= 3
        with pytest.raises(FileExistsError):
            item.export(folder / "out.csv")
        item.export(folder / "out.csv", overwrite=True)
        with pytest.raises(ValueError, match="csv"):
            item.export(folder / "out.txt")
        assert json.loads((folder / "out.json").read_text(encoding="utf-8"))
        assert item.plot().axes
        with pytest.raises(ValueError, match="kind"):
            item.plot("other")
    assert result.plot("cost").axes and step["step"] == 1

    rows = result.to_dataframe()
    assert list(rows["step"]) == [0, 1, 2]
    assert rows["total_kgco2e"].isna()[2]  # energy for step 2 is missing, not zero
    assert rows["energy_coverage"][2] == "incomplete"
    assert carbon.to_dataframe()["measure_ids"][1] == "windows"

    costs = cost.table()
    assert [row["step"] for row in costs] == [0, 1, 2]
    assert costs[1]["status"] == "incomplete" and costs[1]["requirements"]
    assert costs[1]["investment"] is None and costs[0]["investment"] == 0
    assert "see .table()" in repr(cost)

    with pytest.raises(ValueError, match="without cost settings"):
        assess_pathway(two, dated, energy=energy).plot("cost")
