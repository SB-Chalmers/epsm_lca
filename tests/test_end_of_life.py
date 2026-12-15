# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""End of life of what is in place: every occurrence once, checked by hand."""

import pytest
from epsm_core import Building
from epsm_data import Catalogue
from epsm_data.domain import BuildingElement as Role
from epsm_data.renovation import ConstructionOperation

from epsm_lca import AssessmentSettings, EndOfLifeResult, assess_end_of_life

pytestmark = pytest.mark.skipif(
    not hasattr(Building, "end_of_life_quantities"),
    reason="this epsm_core cannot list what is in place",
)


@pytest.fixture(scope="module")
def case():
    lifecycle = pytest.importorskip("epsm_data.lifecycle")
    if not hasattr(lifecycle, "load_end_of_life_factors"):
        pytest.skip("this Data release has no end-of-life factors")
    catalogue = Catalogue.load()
    baseline = Building(
        preset="illustrative-reference",
        construction_set=catalogue.for_year(
            "multi_family", 1960, state="existing"
        ).construction_set,
    )
    window = baseline.construction_set.elements[Role.WINDOW]
    renovated = baseline.renovate(
        ConstructionOperation("replace_element", Role.WINDOW, element=window)
    )
    settings = AssessmentSettings.from_building(
        renovated, period_years=50, catalogue=catalogue, include_energy=False
    )
    return baseline, renovated, settings


def test_every_occurrence_in_place_is_counted_once(case):
    _, renovated, settings = case
    result = assess_end_of_life(renovated, settings)
    assert isinstance(result, EndOfLifeResult)
    in_place = [row.quantity for row in renovated.end_of_life_quantities()]
    expected = 0.0
    for row in in_place:
        factors = settings.material_factors.get(row.material_id, {})
        if not all(module in factors for module in ("C1", "C2", "C3", "C4")):
            continue
        for module in ("C1", "C2", "C3", "C4"):
            factor = factors[module]
            amount = row.area_m2 if factor.unit == "m2" else row.mass_kg
            expected += amount * factor.value
    assert result.known_kgco2e == pytest.approx(expected)
    assert sum(result.by_module.values()) == pytest.approx(result.known_kgco2e)
    assert result.by_module["C1"] == 0.0 and result.by_module["C2"] > 0
    counted = {(c["occurrence_id"], c["module"]) for c in result.contributions}
    assert len(counted) == len(result.contributions)


def test_gaps_keep_the_total_open_and_name_the_material(case):
    _, renovated, settings = case
    result = assess_end_of_life(renovated, settings)
    table = result.table()
    lacking = [row for row in table if row["missing"]]
    assert bool(lacking) == (not result.complete)
    if lacking:
        assert result.total_kgco2e is None
        assert all(row["gwp_kgco2e"] is None for row in lacking)
        assert all(
            r.startswith(lacking[0]["material_id"]) for r in lacking[0]["missing"]
        )
    summary = result.summary()
    assert 0.9 < summary["covered_mass_share"] <= 1.0
    assert summary["requirements"] == len(result.requirements)
    assert "try .table()" in repr(result)

    # Without end-of-life factors nothing can be counted, and the result says so.
    bare = AssessmentSettings.from_building(
        renovated, period_years=50, include_energy=False, end_of_life=False
    )
    nothing = assess_end_of_life(renovated, bare)
    assert not nothing.complete and nothing.known_kgco2e == 0.0
    assert nothing.summary()["covered_mass_share"] == 0.0


def test_a_step_changes_what_is_in_place(case, tmp_path):
    baseline, renovated, settings = case
    before = assess_end_of_life(baseline, settings)
    after = assess_end_of_life(renovated, settings, after_stage=1)
    # The same window was put back, so the end of life in place is unchanged.
    assert after.known_kgco2e == pytest.approx(before.known_kgco2e)
    assert after.after_stage == 1 and before.after_stage is None
    path = after.export(tmp_path / "end_of_life.csv")
    assert "material_id" in path.read_text(encoding="utf-8").splitlines()[0]
    with pytest.raises(ValueError, match="AssessmentSettings"):
        assess_end_of_life(renovated, {})


def test_plot_shows_the_four_modules_and_labels_missing_ones():
    pytest.importorskip("matplotlib")
    from epsm_lca.end_of_life import EndOfLifeResult

    result = EndOfLifeResult(
        None,
        12.0,
        {"C2": 2.0, "C3": 4.0, "C4": 6.0},
        ("x: no C1 factor",),
        (),
        10.0,
        8.0,
    )
    figure = result.plot()
    axis = figure.axes[0]
    assert [tick.get_text() for tick in axis.get_xticklabels()] == [
        "C1",
        "C2",
        "C3",
        "C4",
    ]
    assert [patch.get_height() for patch in axis.patches] == [2.0, 4.0, 6.0]
    assert [text.get_text() for text in axis.texts] == ["Missing"]
    assert "incomplete" in axis.get_title()
    assert repr(result).endswith("try .table() or .plot()")


def test_module_d_of_what_is_in_place_stays_apart(case):
    from dataclasses import replace

    from epsm_data import EnvironmentalFactor

    _, renovated, settings = case
    factors = {
        identity: {
            **values,
            "D": EnvironmentalFactor(-0.1, values["C1"].unit, "D", "Synthetic"),
        }
        if "C1" in values
        else dict(values)
        for identity, values in settings.material_factors.items()
    }
    with_d = replace(
        settings,
        material_factors=factors,
        material_modules=(*settings.material_modules, "D"),
    )
    plain = assess_end_of_life(renovated, settings)
    result = assess_end_of_life(renovated, with_d)
    assert result.known_kgco2e == pytest.approx(plain.known_kgco2e)
    assert "module_d_kgco2e" not in plain.summary()
    assert result.module_d_contributions
    assert all(c["module"] == "D" for c in result.module_d_contributions)
    assert not any(c["module"] == "D" for c in result.contributions)
    if result.module_d_kgco2e is not None:
        assert result.module_d_kgco2e < 0
    else:
        assert result.module_d_requirements
