# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Module D: credits of removed materials, reported beside the A to C totals."""

from dataclasses import replace

import pytest
from epsm_data import EnvironmentalFactor
from test_renovation import case  # noqa: F401  (shared fixture)

from epsm_lca import AssessmentSettings, LCAResult, RenovationResult, assess_renovation
from epsm_lca.assessment import assess, module_d_impact

CREDIT = -2.0  # synthetic kg CO2e per m2 of removed window


def _with_d(settings, *, credit=CREDIT, only=None):
    factors = {}
    for identity, values in settings.material_factors.items():
        values = dict(values)
        unit = next(iter(values.values())).unit
        if unit == "m2" and (only is None or identity in only):
            values["D"] = EnvironmentalFactor(credit, unit, "D", "Synthetic credit")
        factors[identity] = values
    return replace(
        settings,
        material_factors=factors,
        material_modules=(*settings.material_modules, "D"),
    )


def test_credits_are_reported_and_never_added_to_totals(case):  # noqa: F811
    _, _, _, _, two, settings, energy = case
    plain = assess_renovation(two, settings, energy=energy)
    report = assess_renovation(two, _with_d(settings), energy=energy)
    assert report.complete
    for before, after in zip(plain.table(), report.table(), strict=True):
        assert after["total_kgco2e"] == pytest.approx(before["total_kgco2e"])
        assert after["material_kgco2e"] == pytest.approx(before["material_kgco2e"])
        assert "module_d_kgco2e" not in before
    rows = report.table()
    # Step 1 takes out 10 m2 of windows; nothing is removed at baseline or step 2.
    assert [row["module_d_kgco2e"] for row in rows] == pytest.approx(
        [0.0, 10 * CREDIT, 0.0]
    )
    credits = [c for c in report.stages[0].contributions if c["module"] == "D"]
    assert credits and all(c["action"] == "removed" for c in credits)
    assert RenovationResult.from_dict(report.to_dict()) == report


def test_missing_d_factors_leave_only_module_d_open(case):  # noqa: F811
    _, _, _, _, two, settings, _ = case
    selected = replace(
        settings,
        material_modules=(*settings.material_modules, "D"),
        include_energy=False,
    )
    report = assess_renovation(two, selected)
    assert report.complete
    step = report.stages[0]
    assert step.module_d_kgco2e is None
    assert step.module_d_requirements and all(
        "factor D is missing" in r for r in step.module_d_requirements
    )
    assert not step.requirements


def test_old_results_keep_their_saved_form(case):  # noqa: F811
    _, _, _, _, two, settings, energy = case
    saved = assess_renovation(two, settings, energy=energy).to_dict()
    assert all("module_d_kgco2e" not in s for s in saved["stages"])
    assert "module_d_kgco2e" not in saved["baseline"]


def test_flat_assessment_reports_module_d_separately(case):  # noqa: F811
    _, _, _, _, two, settings, _ = case
    selected = replace(_with_d(settings), include_energy=False)
    result = assess(two.quantities(), two.material_flows, None, selected)
    plain = assess(
        two.quantities(),
        two.material_flows,
        None,
        replace(settings, include_energy=False),
    )
    assert result.complete
    assert result.module_d_gwp_kgco2e == pytest.approx(10 * CREDIT)
    assert result.material_gwp_kgco2e == pytest.approx(plain.material_gwp_kgco2e)
    assert (
        plain.module_d_gwp_kgco2e is None
        and "module_d_gwp_kgco2e" not in plain.to_dict()
    )
    assert LCAResult.from_dict(result.to_dict()) == result


def test_module_d_must_match_its_contributions():
    record = dict(
        module="D", gwp_kgco2e=-5.0, quantity=1.0, factor_value=-5.0, source="Synthetic"
    )
    with pytest.raises(ValueError, match="module D total disagrees"):
        LCAResult(
            "complete",
            0.0,
            None,
            0.0,
            (),
            (record,),
            include_energy=False,
            module_d_gwp_kgco2e=-4.0,
        )


def test_module_d_is_only_counted_when_selected():
    settings = AssessmentSettings(30, include_energy=False)
    row = dict(material_id="m", occurrence_id="o", area_m2=1.0)
    assert module_d_impact((row,), settings) == (None, (), ())
    with pytest.raises(ValueError, match="C4, D"):
        AssessmentSettings(30, material_modules=("A1A3", "E"))
