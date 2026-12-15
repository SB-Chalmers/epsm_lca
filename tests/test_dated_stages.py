# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Staged packages: renovation steps done in calendar years, checked by hand.

The teaching case has 10 m2 of windows (220 kg CO2e to install and remove) and
wall insulation (280 kg). Electricity is 0.1 kg CO2e/kWh; the building uses
10 000 kWh a year, 9 000 after the windows and 8 000 after the insulation.
"""

from dataclasses import fields, replace

import pytest
from epsm_core.building import RenovationStage
from epsm_core.measures import apply_candidates
from epsm_data import RenovationCatalogue
from test_renovation import case, needs_installing_measures  # noqa: F401
from test_renovation_cost import building, library, overlay  # noqa: F401

from epsm_lca import (
    AnnualEnergy,
    AssessmentSettings,
    CostSettings,
    RenovationResult,
    assess_renovation,
    assess_renovation_cost,
)
from epsm_lca.profiles import FactorProfile, FactorTrajectory
from epsm_lca.replacement import ServiceLife

core_dates_steps = any(f.name == "year" for f in fields(RenovationStage))


def staged(settings, *years, start=2027):
    return replace(settings, start_year=start, stage_years=years)


def test_energy_switches_at_each_step_year(case):  # noqa: F811
    *_, two, settings, energy = case
    report = assess_renovation(two, staged(settings, 2027, 2035), energy=energy)
    assert report.complete
    windows, insulation = report.stages
    assert (windows.year, windows.offset_years) == (2027, 0.0)
    assert (insulation.year, insulation.offset_years) == (2035, 8.0)
    assert report.baseline.year is None
    # Windows from 2027: 30 years at 900 kg. Insulation from 2035: 8 years at
    # 900 kg, then 22 years at 800 kg.
    assert windows.energy_kgco2e == pytest.approx(27000)
    assert insulation.energy_kgco2e == pytest.approx(8 * 900 + 22 * 800)
    assert insulation.material_so_far_kgco2e == pytest.approx(220 + 280)
    assert insulation.total_kgco2e == pytest.approx(500 + 24800)
    assert insulation.savings_kgco2e == pytest.approx(30000 - 25300)
    spans = [
        (c["state_step"], c["from_year"], c["until_year"], c["quantity"])
        for c in insulation.contributions
        if c["module"] == "B6"
    ]
    assert spans == [(1, 2027, 2035, 72000.0), (2, 2035, 2057, 176000.0)]
    assert {c["calendar_year"] for c in insulation.contributions if "action" in c} == {
        2035
    }
    assert RenovationResult.from_dict(report.to_dict()) == report


def test_the_baseline_runs_until_a_later_first_step(case):  # noqa: F811
    *_, two, settings, energy = case
    report = assess_renovation(two, staged(settings, 2030, 2035), energy=energy)
    windows, insulation = report.stages
    assert windows.energy_kgco2e == pytest.approx(3 * 1000 + 27 * 900)
    assert insulation.energy_kgco2e == pytest.approx(3 * 1000 + 5 * 900 + 22 * 800)
    # Without the baseline's energy the pathway cannot be completed.
    partial = {step: energy[step] for step in (1, 2)}
    gap = assess_renovation(two, staged(settings, 2030, 2035), energy=partial)
    assert gap.stages[1].energy_kgco2e is None
    assert any("Energy for the baseline" in r for r in gap.stages[1].requirements)


def test_steps_in_the_start_year_match_the_undated_result(case):  # noqa: F811
    *_, two, settings, energy = case
    undated = assess_renovation(two, settings, energy=energy)
    dated = assess_renovation(two, staged(settings, 2027, 2027), energy=energy)
    for before, after in zip(undated.table(), dated.table()):
        assert before == after
    # Without a start year the period starts in the first step's year.
    inferred = assess_renovation(
        two, replace(settings, stage_years=(2027, 2035)), energy=energy
    )
    assert [s.offset_years for s in inferred.stages] == [0.0, 8.0]


def test_carbon_payback_counts_a_later_step_in_its_year(case):  # noqa: F811
    *_, two, settings, energy = case
    report = assess_renovation(two, staged(settings, 2027, 2029), energy=energy)
    # 220 kg at the start, saving 100 kg a year; 280 kg more after two years
    # leaves 300 kg unpaid, repaid at 200 kg a year in another 1.5 years.
    assert report.table()[2]["carbon_payback_years"] == pytest.approx(3.5)
    assert report.table()[1]["carbon_payback_years"] == pytest.approx(2.2)
    late = assess_renovation(two, staged(settings, 2027, 2035), energy=energy)
    # The windows are repaid after 2.2 years, and by 2035 the 800 kg saved
    # already cover the insulation as well.
    assert late.table()[2]["carbon_payback_years"] == pytest.approx(2.2)


def test_yearly_factors_follow_the_calendar(case):  # noqa: F811
    *_, two, settings, energy = case
    grid = FactorTrajectory.from_values(
        [0.1] * 10 + [0.05] * 20, "kgCO2e/kWh", "Teaching scenario"
    )
    report = assess_renovation(
        two,
        staged(replace(settings, carrier_factors={"electricity": grid}), 2027, 2035),
        energy=energy,
    )
    # 9 000 kWh for 8 years and 8 000 kWh for 2 years at 0.1, then 20 years at 0.05.
    expected = 8 * 900 + 2 * 800 + 20 * 400
    assert report.stages[1].energy_kgco2e == pytest.approx(expected)
    assert report.baseline.energy_kgco2e == pytest.approx(10 * 1000 + 20 * 500)


@needs_installing_measures
def test_replacements_count_from_the_installation_year(case):  # noqa: F811
    *_, two, settings, energy = case
    lives = {
        "windows": ServiceLife(20, "Teaching assumption"),
        "insulation": ServiceLife(50, "Teaching assumption"),
    }
    counted = replace(settings, include_replacements=True, service_lives=lives)
    early = assess_renovation(two, staged(counted, 2027, 2035), energy=energy)
    assert [s.replacement_kgco2e for s in early.stages] == pytest.approx([220, 220])
    years = {c["calendar_year"] for c in early.stages[1].contributions if "year" in c}
    assert years == {2047}
    # Windows fitted in 2040 last until 2060, after the period ends in 2056.
    late = assess_renovation(two, staged(counted, 2040, 2045), energy=energy)
    assert [s.replacement_kgco2e for s in late.stages] == [0, 0]


@needs_installing_measures
def test_removed_work_is_replaced_only_while_it_is_in_the_building(case):  # noqa: F811
    baseline, windows, _, _, _, settings, _ = case
    twice = baseline.renovate(windows).renovate(windows)
    counted = replace(
        settings,
        include_energy=False,
        include_replacements=True,
        service_lives={"windows": ServiceLife(4, "Teaching assumption")},
    )
    report = assess_renovation(twice, staged(counted, 2027, 2037))
    first, second = report.stages
    # Alone, the first windows are replaced in years 4, 8, ... 28: 7 times.
    assert first.replacement_kgco2e == pytest.approx(7 * 220)
    # Removed in 2037, they are replaced in years 4 and 8 only; the second set
    # is replaced in years 14, 18, 22 and 26.
    assert second.replacement_kgco2e == pytest.approx(6 * 220)
    years = sorted({c["year"] for c in second.contributions if c["module"] == "B4"})
    assert years == [4.0, 8.0, 14.0, 18.0, 22.0, 26.0]


def test_step_years_must_be_ordered_and_inside_the_period(case):  # noqa: F811
    *_, two, settings, energy = case
    for years, message in (
        ((2027,), "2 renovation steps"),
        ((2035, 2030), "must not decrease"),
        ((2027, 2057), "outside the period"),
        ((2026, 2030), "outside the period"),
    ):
        with pytest.raises(ValueError, match=message):
            assess_renovation(two, staged(settings, *years), energy=energy)
    with pytest.raises(ValueError, match="calendar year"):
        replace(settings, start_year=2027.5)
    with pytest.raises(ValueError, match="calendar year"):
        replace(settings, stage_years=(True,))
    saved = staged(settings, 2027, 2035)
    assert AssessmentSettings.from_dict(saved.to_dict()) == saved


@pytest.mark.skipif(not core_dates_steps, reason="this epsm_core has undated steps")
def test_core_step_years_are_used_and_can_be_overridden(case):  # noqa: F811
    baseline, windows, insulation, _, _, settings, energy = case
    two = baseline.renovate(windows, year=2027).renovate(insulation, year=2035)
    energy = {
        step: AnnualEnergy.for_building(
            state,
            delivered_by_carrier=dict(energy[step].delivered_by_carrier),
            source="Assumed annual teaching values",
        )
        for step, state in enumerate((baseline, two.stages[0].after.to_building(), two))
    }
    report = assess_renovation(two, replace(settings, start_year=2027), energy=energy)
    assert [s.year for s in report.stages] == [2027, 2035]
    assert report.stages[1].energy_kgco2e == pytest.approx(8 * 900 + 22 * 800)
    assert RenovationResult.from_dict(report.to_dict()) == report
    moved = assess_renovation(two, staged(settings, 2027, 2030), energy=energy)
    assert moved.stages[1].energy_kgco2e == pytest.approx(3 * 900 + 27 * 800)


def cost_case(library):  # noqa: F811
    renovations = RenovationCatalogue.load(library, costs=overlay())
    before = building(library)
    after = apply_candidates(before, renovations.get("insulate_wall.stone_wool_200"))
    energy = {
        step: AnnualEnergy.for_building(
            state,
            delivered_by_carrier={"electricity": kwh},
            source="Assumed annual teaching values",
        )
        for step, (state, kwh) in enumerate(((before, 100000), (after, 60000)))
    }
    price = {"electricity": FactorProfile.constant(2.0, "SEK/kWh", "Teaching price")}
    return renovations, after, energy, price


def test_a_dated_stage_is_paid_and_discounted_from_its_year(library):  # noqa: F811
    renovations, after, energy, price = cost_case(library)
    settings = CostSettings.from_catalogue(
        renovations,
        period_years=60,
        discount_rate=0.03,
        include_replacements=True,
        carrier_prices=price,
        start_year=2027,
        stage_years=(2035,),
    )
    result = assess_renovation_cost(after, settings, energy=energy)
    (stage,) = result.stages
    assert (stage.year, stage.offset_years) == (2035, 8.0)
    assert stage.present_value == pytest.approx(stage.total / 1.03**8)
    # 200 000 SEK a year for 8 years, then 120 000 SEK a year for 52 years.
    running = result.operating[1]
    assert running.yearly == pytest.approx([200000.0] * 8 + [120000.0] * 52)
    assert running.period == pytest.approx(8 * 200000 + 52 * 120000)
    present = sum(
        (200000 if year <= 8 else 120000) / 1.03**year for year in range(1, 61)
    )
    assert running.present_value == pytest.approx(present)
    # Insulation fitted in 2035 (year 8) is bought again when its catalogue
    # service life ends, and part of that purchase is left when the period ends.
    # Data 0.10 gives ETICS 40 years (BBSR 2017); earlier releases gave 50.
    life = renovations.get("insulate_wall.stone_wool_200").service_life_years
    again = 8 + life
    assert again < 60 < again + life
    left_years = again + life - 60
    replaced = result.replacements[1]
    (line,) = replaced.lines
    assert (line["year"], line["calendar_year"]) == (again, 2027 + again)
    (left,) = replaced.residual_lines
    assert left["remaining_life_years"] == left_years
    assert result.global_cost(1) == pytest.approx(
        stage.total / 1.03**8
        + present
        + stage.total / 1.03**again
        - left_years / life * stage.total / 1.03**60
    )
    # Nothing is saved before 2035; then 80 000 SEK a year repays the stage.
    assert result.simple_payback_years(1) == pytest.approx(8 + stage.total / 80000)
    assert result.summary()["stage_year_by_step"] == {1: 2035}
    undated = assess_renovation_cost(
        after, replace(settings, start_year=None, stage_years=()), energy=energy
    )
    assert undated.stages[0].present_value == undated.stages[0].total
    assert undated.operating[1].yearly is None


def test_a_dated_pathway_needs_the_energy_of_every_state_in_use(library):  # noqa: F811
    renovations, after, energy, price = cost_case(library)
    settings = CostSettings.from_catalogue(
        renovations,
        period_years=60,
        carrier_prices=price,
        start_year=2027,
        stage_years=(2035,),
    )
    result = assess_renovation_cost(after, settings, energy={1: energy[1]})
    (running,) = result.operating
    assert running.period is None and running.annual is None
    assert any("Energy for the baseline" in r for r in running.requirements)
    assert result.global_cost(1) is None


@needs_installing_measures
def test_carbon_and_cost_replace_work_in_the_same_years(library):  # noqa: F811
    renovations, after, _, _ = cost_case(library)
    lca = AssessmentSettings.from_building(
        after,
        period_years=60,
        catalogue=library,
        renovations=renovations,
        material_modules=("A1A3",),
        include_energy=False,
        include_replacements=True,
        start_year=2027,
        stage_years=(2032,),
    )
    lcc = CostSettings.from_catalogue(renovations, **lca.cost_basis())
    assert lcc.check_basis(lca) == []
    assert (lcc.start_year, lcc.stage_years) == (2027, (2032,))
    carbon = assess_renovation(after, lca).stages[0]
    cost = assess_renovation_cost(after, lcc).replacements[1]
    # Stage in 2032 (year 5), bought again when its service life ends.
    again = 5 + renovations.get("insulate_wall.stone_wool_200").service_life_years
    assert {c["year"] for c in carbon.contributions if c["module"] == "B4"} == {again}
    assert {line["year"] for line in cost.lines} == {again}
    moved = replace(lcc, stage_years=(2035,))
    assert moved.check_basis(lca) == ["stage_years: LCC (2035,), LCA (2032,)"]


def test_cost_table_and_plot_show_what_global_cost_is_made_of(library, tmp_path):  # noqa: F811
    renovations, after, energy, price = cost_case(library)
    settings = CostSettings.from_catalogue(
        renovations,
        period_years=60,
        discount_rate=0.03,
        include_replacements=True,
        carrier_prices=price,
        start_year=2027,
        stage_years=(2035,),
    )
    result = assess_renovation_cost(after, settings, energy=energy)
    baseline, stage = result.table()
    assert (baseline["investment"], baseline["year"]) == (0.0, None)
    assert baseline["global_cost"] == pytest.approx(baseline["energy_present_value"])
    assert stage["year"] == 2035 and stage["status"] == "complete"
    assert stage["global_cost"] == pytest.approx(
        stage["investment_present_value"]
        + stage["energy_present_value"]
        + stage["replacement_present_value"]
        - stage["residual_value"]
    )
    assert stage["energy_cost_per_year"] == pytest.approx(120000)
    open_rows = assess_renovation_cost(after, settings, energy={0: energy[0]}).table()
    assert open_rows[1]["status"] == "incomplete"
    assert open_rows[1]["requirements"] == ["Energy for step 1 was not supplied"]
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    figure = result.plot()
    labels = figure.axes[0].get_legend_handles_labels()[1]
    assert set(labels) == {
        "Investment",
        "Energy",
        "Replacements",
        "Residual value (subtracted)",
        "Global cost",
    }
    figure.savefig(tmp_path / "cost.png", dpi=110)
