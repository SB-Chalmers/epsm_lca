# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Replacement of components the building already has, checked by hand.

The teaching case has 10 m2 of existing windows. Buying and removing a square
metre is 22 kg CO2e, so one replacement of all windows is 220 kg.
"""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_dated_stages import cost_case
from test_renovation import case, needs_installing_measures  # noqa: F401
from test_renovation_cost import library  # noqa: F401

from epsm_lca import (
    AssessmentSettings,
    CostSettings,
    ExistingComponents,
    RenovationResult,
    assess_renovation,
    assess_renovation_cost,
)
from epsm_lca.cost import ComponentPrice
from epsm_lca.replacement import ServiceLife


def windows(years=40, **choices):
    return ExistingComponents(
        {"window": ServiceLife(years, "Teaching assumption")}, **choices
    )


def data_lifecycle():
    """Data's lifecycle datasets, in the releases that have them."""
    lifecycle = pytest.importorskip("epsm_data.lifecycle")
    if not hasattr(lifecycle, "load_service_lives"):
        pytest.skip("this epsm_data has no lifecycle datasets")
    return lifecycle


# The catalogue building has a ventilation unit and a substation. These tests
# are about windows, so its equipment is declared to last the whole period.
KEEP_EQUIPMENT = {"equipment": "structure"}


def counted(settings, existing, **choices):
    return replace(
        settings,
        include_replacements=True,
        include_energy=False,
        existing=existing,
        start_year=2027,
        **choices,
    )


def b4_years(step):
    return sorted({c["year"] for c in step.contributions if c["module"] == "B4"})


def test_baseline_windows_are_replaced_when_their_life_ends(case):  # noqa: F811
    baseline, *_, settings, _ = case
    report = assess_renovation(
        baseline, counted(settings, windows(construction_year=2000))
    )
    assert report.complete
    # Built in 2000 with a 40-year life: replaced in 2040, year 13 of the period.
    assert report.baseline.replacement_kgco2e == pytest.approx(220)
    (line, *_) = [c for c in report.baseline.contributions if c["module"] == "B4"]
    assert (line["component"], line["existing"]) == ("window", True)
    assert (line["year"], line["calendar_year"]) == (13.0, 2040)
    assert line["installed_year"] == 2000
    assert RenovationResult.from_dict(report.to_dict()) == report


def test_an_old_component_follows_the_declared_assumption(case):  # noqa: F811
    baseline, *_, settings, _ = case
    # From 1960, 67 years old: replaced on schedule in 2000, next in 2040.
    kept = assess_renovation(
        baseline, counted(settings, windows(construction_year=1960))
    )
    assert b4_years(kept.baseline) == [13.0]
    # Never replaced: due as the period starts, and again only after it ends.
    overdue = windows(construction_year=1960, overdue="at_start")
    now = assess_renovation(baseline, counted(settings, overdue))
    assert b4_years(now.baseline) == [0.0]
    assert now.baseline.replacement_kgco2e == pytest.approx(220)
    # A declared renewal in 2015 replaces the construction year for windows.
    renewed = windows(construction_year=1960, installed={"window": 2015})
    later = assess_renovation(baseline, counted(settings, renewed))
    assert b4_years(later.baseline) == [28.0]


@needs_installing_measures
def test_a_renovation_step_ends_the_replacement_of_what_it_removes(case):  # noqa: F811
    *_, one, _, settings, _ = case
    existing = windows(10, construction_year=2020)
    lives = {"windows": ServiceLife(20, "Teaching assumption")}
    base = counted(settings, existing, service_lives=lives)
    report = assess_renovation(one, base)
    # Existing windows from 2020 are replaced in years 3, 13 and 23. New
    # windows fitted at the start are replaced once, in year 20.
    assert report.baseline.replacement_kgco2e == pytest.approx(3 * 220)
    assert report.stages[0].replacement_kgco2e == pytest.approx(220)
    assert b4_years(report.stages[0]) == [20.0]
    # Fitted in 2035 instead: the old windows are still replaced in year 3,
    # and the new ones in year 28.
    late = assess_renovation(one, replace(base, stage_years=(2035,)))
    assert b4_years(late.stages[0]) == [3.0, 28.0]
    assert late.stages[0].replacement_kgco2e == pytest.approx(2 * 220)
    assert late.stages[0].savings_kgco2e == pytest.approx(3 * 220 - (220 + 440))


@needs_installing_measures
def test_payback_does_not_charge_replacements_the_baseline_also_makes(case):  # noqa: F811
    *_, one, _, settings, energy = case
    settings = replace(
        counted(
            settings,
            windows(10, construction_year=2018),
            service_lives={"windows": ServiceLife(20, "Teaching assumption")},
        ),
        include_energy=True,
        payback_with_replacements=True,
    )
    energy = {step: energy[step] for step in (0, 1)}
    row = assess_renovation(one, settings, energy=energy).table()[1]
    # The old windows were due in year 1 anyway: fitting new ones then costs
    # no more carbon than the baseline, so the 100 kg saved by then repays it.
    assert row["carbon_payback_years"] == pytest.approx(1.0)


def test_unknown_ages_lives_and_kinds_are_incomplete(case):  # noqa: F811
    baseline, *_, settings, _ = case
    for existing, message in (
        (windows(), "window: construction year or installation year is unknown"),
        (
            ExistingComponents({}, construction_year=1960, unsourced=("window",)),
            "window: service life is not in the dataset yet",
        ),
        (
            ExistingComponents({}, construction_year=1960),
            "window: service life is missing",
        ),
        (
            windows(construction_year=2030),
            "window: installed in 2030, after the period starts",
        ),
    ):
        report = assess_renovation(baseline, counted(settings, existing))
        assert report.baseline.replacement_kgco2e is None
        assert message in report.baseline.requirements
    undated = replace(
        counted(settings, windows(construction_year=1960)), start_year=None
    )
    report = assess_renovation(baseline, undated)
    assert "start_year is needed to age the existing components" in (
        report.baseline.requirements
    )
    with pytest.raises(ValueError, match="need include_replacements"):
        replace(settings, existing=windows())
    with pytest.raises(ValueError, match="on_schedule"):
        windows(overdue="never")


def test_components_can_be_named_by_role_or_material(case):  # noqa: F811
    baseline, *_, settings, _ = case
    row = next(r for r in baseline.snapshot().quantities() if r.role == "EXT_WALL")
    plain = windows(construction_year=1960)
    assert plain.kind_of(row) == "structure"
    by_role = replace(plain, components={"EXT_WALL": "facade_render"})
    assert by_role.kind_of(row) == "facade_render"
    exact = replace(
        by_role, components={row.occurrence_id: "structure", "EXT_WALL": "x"}
    )
    assert exact.kind_of(row) == "structure"
    report = assess_renovation(baseline, counted(settings, by_role))
    assert "facade_render: service life is missing" in report.baseline.requirements
    saved = counted(settings, by_role)
    assert AssessmentSettings.from_dict(saved.to_dict()) == saved


def test_service_lives_come_from_the_data_lifecycle_dataset():
    source = SimpleNamespace(publisher="EPSM", title="Teaching lives", version="1")

    def entry(years, status):
        return SimpleNamespace(service_life_years=years, source=source, status=status)

    table = {"window": entry(40, "assumed"), "roof_covering": entry(None, "missing")}
    dataset = SimpleNamespace(
        components=tuple(table), get=lambda kind, era=None: table[kind]
    )
    existing = ExistingComponents.from_data(dataset, construction_year=1975)
    assert existing.service_lives["window"].years == 40
    assert (
        existing.service_lives["window"].source == "EPSM, Teaching lives (1); assumed"
    )
    assert existing.unsourced == ("roof_covering",)
    lifecycle = data_lifecycle()
    bundled = ExistingComponents.from_data(lifecycle.load_service_lives())
    assert bundled.service_lives["window"].years > 0


def test_existing_components_are_bought_again_at_their_price(library):  # noqa: F811
    renovations, after, _, _ = cost_case(library)
    baseline = after.stages[0].before
    named = [r.material_id for r in baseline.quantities() if r.kind == "equipment"]
    unnamed = CostSettings(
        {},
        period_years=60,
        include_replacements=True,
        start_year=2027,
        existing=windows(construction_year=1965),
    )
    gaps = assess_renovation_cost(after, unnamed).replacements[0].requirements
    assert [g.split(":")[0] for g in gaps if "component kind is unknown" in g] == named
    area = sum(r.area_m2 for r in baseline.quantities() if r.kind == "window")
    existing = windows(construction_year=1965, components=KEEP_EQUIPMENT)
    settings = CostSettings.from_catalogue(
        renovations,
        period_years=60,
        discount_rate=0.03,
        include_replacements=True,
        start_year=2027,
        existing=existing,
        existing_prices={"window": ComponentPrice(6500.0, "m2", "Teaching price")},
    )
    result = assess_renovation_cost(after, settings)
    before = result.replacements[0]
    # 62 years old in 2027: replaced on schedule in 2005, then 2045 and 2085.
    assert sorted({line["year"] for line in before.lines}) == [18.0, 58.0]
    assert before.total == pytest.approx(2 * 6500 * area)
    assert before.present_value == pytest.approx(6500 * area * (1.03**-18 + 1.03**-58))
    # The 2085 windows have 38 of their 40 years left in 2087.
    assert before.residual_value == pytest.approx(6500 * area * 38 / 40 / 1.03**60)
    unpriced = assess_renovation_cost(after, replace(settings, existing_prices={}))
    assert unpriced.replacements[0].total is None
    assert "window: replacement price is missing" in (
        unpriced.replacements[0].requirements
    )


@needs_installing_measures
def test_carbon_and_cost_share_the_existing_component_schedule(library):  # noqa: F811
    renovations, after, _, _ = cost_case(library)
    existing = windows(construction_year=1965, components=KEEP_EQUIPMENT)
    lca = AssessmentSettings.from_building(
        after,
        period_years=60,
        catalogue=library,
        renovations=renovations,
        material_modules=("A1A3",),
        include_energy=False,
        include_replacements=True,
        start_year=2027,
        existing=existing,
    )
    lcc = CostSettings.from_catalogue(
        renovations,
        **lca.cost_basis(),
        existing_prices={"window": ComponentPrice(6500.0, "m2", "Teaching price")},
    )
    assert lcc.check_basis(lca) == []
    carbon = assess_renovation(after, lca).baseline
    assert carbon.replacement_kgco2e > 0
    cost = assess_renovation_cost(after, lcc).replacements[0]
    assert b4_years(carbon) == sorted({line["year"] for line in cost.lines})
    assert replace(lcc, existing=None).check_basis(lca) == [
        "existing components differ"
    ]


def test_a_data_carrier_scenario_becomes_a_yearly_trajectory():
    from epsm_lca.profiles import FactorTrajectory

    asked = []

    def values_for(start_year, years):
        asked.append((start_year, years))
        return [0.05 - 0.01 * year for year in range(years)]

    scenario = SimpleNamespace(
        values_for=values_for,
        unit="kgCO2e/kWh",
        describe=lambda: "Teaching scenario",
    )
    grid = FactorTrajectory.from_scenario(scenario, start_year=2027, period_years=2.5)
    assert asked == [(2027, 3)]
    assert [round(y.mean, 2) for y in grid.years] == [0.05, 0.04, 0.03]
    assert (grid.unit, grid.source) == ("kgCO2e/kWh", "Teaching scenario")
    lifecycle = data_lifecycle()
    bundled = lifecycle.load_carrier_scenarios().get(
        "electricity", "climate_factor", "constant"
    )
    loaded = FactorTrajectory.from_scenario(bundled, start_year=2027, period_years=50)
    assert loaded.covers(50)


def test_the_buildings_own_construction_year_is_used(case):  # noqa: F811
    baseline, *_, settings, _ = case
    if not hasattr(baseline, "construction_year"):
        pytest.skip("this epsm_core has no construction year")
    built = baseline.copy()
    built.construction_year = 2000
    report = assess_renovation(built, counted(settings, windows()))
    assert b4_years(report.baseline) == [13.0]
    assert RenovationResult.from_dict(report.to_dict()) == report
    # A year declared in the settings takes precedence.
    declared = counted(settings, windows(construction_year=2010))
    assert b4_years(assess_renovation(built, declared).baseline) == [23.0]
