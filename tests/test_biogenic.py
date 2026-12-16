# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Biogenic carbon on its own line: Boverket kg C/kg x 44/12, checked by hand."""

import json
from dataclasses import replace

import pytest
from epsm_core import Building, BuildingSnapshot
from epsm_data import Catalogue
from epsm_data.domain import BuildingElement as Role
from epsm_data.domain import CarbonReference
from epsm_data.renovation import ConstructionOperation

from epsm_lca import (
    AssessmentSettings,
    BiogenicResult,
    assess_biogenic,
    assess_renovation,
)
from epsm_lca.biogenic import CO2_PER_C, biogenic_contents

WINDOW_RECORD = "6000000104"  # Window, wood, side hung, triple-glazed


@pytest.fixture(scope="module")
def catalogue():
    return Catalogue.load()


@pytest.fixture(scope="module")
def house(catalogue):
    baseline = Building(
        preset="illustrative-reference",
        construction_set=catalogue.for_year(
            "single_family", 1970, state="existing"
        ).construction_set,
    )
    window = baseline.construction_set.elements[Role.WINDOW]
    renovated = baseline.renovate(
        ConstructionOperation("replace_element", Role.WINDOW, element=window)
    )
    return baseline, renovated


def test_boverket_content_is_carbon_and_becomes_co2():
    # Boverket's sawn timber record: 0.43 kg C/kg, and "Biogenic carbon storage
    # is 715 kg CO2/m3" at 455 kg/m3, so the value is carbon, not CO2.
    assert 0.43 * CO2_PER_C == pytest.approx(715 / 455, rel=0.01)


def test_original_building_takes_up_the_carbon_in_its_timber(catalogue, house):
    baseline, _ = house
    result = assess_biogenic(baseline, catalogue=catalogue)
    assert isinstance(result, BiogenicResult)
    timber = [
        row
        for row in baseline.quantities()
        if row.material is not None
        and row.material.embodied_carbon is not None
        and (row.material.embodied_carbon.biogenic_carbon or 0) > 0
    ]
    assert timber, "the 1970 house has timber layers"
    lines = [c for c in result.contributions if c["step"] == 0]
    for row in timber:
        line = next(c for c in lines if c["occurrence_id"] == row.occurrence_id)
        expected = row.mass_kg * row.material.embodied_carbon.biogenic_carbon * 44 / 12
        assert line["biogenic_kgco2"] == pytest.approx(-expected)
        assert line["action"] == "installed" and line["unit"] == "kg"
    window = next(c for c in lines if c["material_id"].startswith("Timber window"))
    record = catalogue.boverket_resources[WINDOW_RECORD]
    per_area = record["Conversions"][0]["Value"]
    assert window["unit"] == "m2"
    assert window["kgco2_per_unit"] == pytest.approx(
        record["CalculatedBiogenicCarbon"] * 44 / 12 * per_area
    )
    assert WINDOW_RECORD in window["source"] and "kg C/kg" in window["source"]


def test_replacing_windows_releases_what_the_new_ones_take_up(catalogue, house):
    _, renovated = house
    result = assess_biogenic(renovated, catalogue=catalogue)
    assert len(result.table()) == 2
    step = result.table()[1]
    assert step["stage_id"] == renovated.stages[0].stage_id
    assert step["uptake_kgco2"] < 0 < step["release_kgco2"]
    assert step["net_kgco2"] == pytest.approx(0.0, abs=1e-9)
    assert not step["missing"]
    area = sum(row.area_m2 for row in renovated.stages[0].material_flows.installed)
    record = catalogue.boverket_resources[WINDOW_RECORD]
    assert step["release_kgco2"] == pytest.approx(
        area * 38.2 * record["CalculatedBiogenicCarbon"] * 44 / 12
    )


def test_unknown_parts_leave_the_value_open_and_are_named(catalogue, house):
    baseline, _ = house
    result = assess_biogenic(baseline, catalogue=catalogue)
    step = result.table()[0]
    assert step["missing"], "equipment and some layers have no climate record"
    assert step["uptake_kgco2"] is None and step["net_kgco2"] is None
    assert step["release_kgco2"] == 0.0
    assert not result.complete
    assert result.summary()["uptake_kgco2"] is None
    assert any(r.startswith("reference.ftx: ") for r in result.requirements)
    assert "incomplete" in repr(result) and "try .table()" in repr(result)


def test_known_zero_content_counts_as_zero(catalogue, house):
    baseline, _ = house
    contents, gaps = biogenic_contents(baseline.quantities(), catalogue=catalogue)
    zeros = [c for c in contents.values() if c.kgco2_per_unit == 0]
    assert zeros, "mineral layers have a Boverket value of zero"
    assert not set(contents) & set(gaps)


def test_without_the_catalogue_whole_windows_are_a_gap(house):
    baseline, _ = house
    _, gaps = biogenic_contents(baseline.quantities())
    window = next(key for key in gaps if key.startswith("Timber window"))
    assert "pass the catalogue" in gaps[window]


def test_external_declarations_are_a_gap_not_a_zero():
    baseline = Building(preset="illustrative-reference")
    reference = CarbonReference(
        identifier="test:window-epd",
        name="Test window declaration",
        url="https://example.com/window-epd",
        method="Declared test GWP method",
        unit="m2",
        modules={"A1A3": 12.0},
    )
    window = replace(
        baseline.construction_set.elements[Role.WINDOW],
        boverket_id=None,
        carbon_reference=reference,
    )
    building = Building.from_snapshot(
        BuildingSnapshot.from_dict(
            json.loads(
                json.dumps(
                    Building(
                        preset="illustrative-reference",
                        construction_set=baseline.construction_set.with_element(
                            Role.WINDOW, window
                        ),
                    )
                    .snapshot()
                    .to_dict()
                )
            )
        )
    )
    _, gaps = biogenic_contents(building.quantities())
    row = next(row for row in building.quantities() if row.kind == "window")
    assert "external declarations" in gaps[row.material_id]


def test_fossil_totals_do_not_change(catalogue, house):
    _, renovated = house
    settings = AssessmentSettings.from_building(
        renovated, period_years=50, catalogue=catalogue, include_energy=False
    )
    before = assess_renovation(renovated, settings).to_dict()
    assess_biogenic(renovated, catalogue=catalogue)
    assert assess_renovation(renovated, settings).to_dict() == before
    assert not any(
        "biogenic" in str(c.get("module", "")).lower()
        for stage in assess_renovation(renovated, settings).stages
        for c in stage.contributions
    )


def test_in_place_carbon_is_what_remains(catalogue, house):
    _, renovated = house
    result = assess_biogenic(renovated, catalogue=catalogue)
    if not hasattr(renovated, "end_of_life_quantities"):
        pytest.skip("this epsm_core cannot list what is in place")
    # Gaps in the original inventory are still in place, so it stays open.
    assert result.in_place_kgco2 is None
    table = result.to_dataframe() if _has_pandas() else None
    if table is not None:
        assert list(table["step"]) == [0, 1]


def test_refuses_what_is_not_a_building():
    with pytest.raises(ValueError, match="epsm_core Building"):
        assess_biogenic({})


def _has_pandas():
    try:
        import pandas  # noqa: F401
    except ImportError:
        return False
    return True


def test_plot_shows_uptake_and_release_and_labels_missing_steps():
    pytest.importorskip("matplotlib").use("Agg")
    from epsm_lca import BiogenicResult

    def step(n, uptake, release):
        net = None if uptake is None or release is None else uptake + release
        return {
            "step": n,
            "stage_id": None,
            "uptake_kgco2": uptake,
            "release_kgco2": release,
            "net_kgco2": net,
            "missing": [],
        }

    result = BiogenicResult(
        (step(0, -500.0, 0.0), step(1, None, 120.0)), None, ("Timber: content missing",)
    )
    figure = result.plot()
    axis = figure.axes[0]
    assert len(axis.patches) == 3
    assert [text.get_text() for text in axis.texts] == ["Missing"]
    assert "incomplete, 1 gaps" in axis.get_title()
    assert repr(result).endswith("try .table() or .plot()")
    assert len(repr(result)) <= 160
