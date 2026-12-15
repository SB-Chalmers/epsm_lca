# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Stage schedules and repayment times: the cases the examples do not show."""

from types import SimpleNamespace

import pytest

from epsm_lca._pathway import stage_schedule
from epsm_lca._timeline import repay_with_events


def _settings(period_years=30, start_year=None, stage_years=()):
    return SimpleNamespace(
        period_years=period_years, start_year=start_year, stage_years=stage_years
    )


def _stages(*years):
    return [SimpleNamespace(year=year) for year in years]


def test_dated_stages_are_placed_from_the_first_stage_year():
    schedule = stage_schedule(_stages(2027, 2035), _settings())
    assert schedule.start_year == 2027
    assert schedule.offsets == (0.0, 0.0, 8.0)


def test_undated_stages_all_start_at_zero():
    schedule = stage_schedule(_stages(None, None), _settings(start_year=2027))
    assert schedule.offsets == (0.0, 0.0, 0.0)


def test_settings_stage_years_override_the_stage_years():
    schedule = stage_schedule(
        _stages(None, None), _settings(start_year=2027, stage_years=(2030, 2040))
    )
    assert schedule.offsets == (0.0, 3.0, 13.0)


@pytest.mark.parametrize(
    ("stages", "settings", "message"),
    [
        (_stages(2027, None), _settings(), "every renovation step a year"),
        (_stages(2035, 2030), _settings(), "must not decrease"),
        (_stages(2027, 2060), _settings(period_years=30), "outside the period"),
        (_stages(2025), _settings(start_year=2027), "outside the period"),
        (_stages(None), _settings(stage_years=(2027, 2030)), "names 2 years for 1"),
    ],
)
def test_a_schedule_that_does_not_fit_is_refused(stages, settings, message):
    with pytest.raises(ValueError, match=message):
        stage_schedule(stages, settings)


def test_repayment_without_an_investment_is_unknown():
    assert repay_with_events(None, [10.0, 10.0], {}) is None


def test_an_outlay_at_the_start_adds_to_the_investment():
    assert repay_with_events(50.0, [100.0, 100.0], {0.0: 50.0}) == 1.0


def test_an_outlay_before_the_start_is_refused():
    with pytest.raises(ValueError, match="must not be negative"):
        repay_with_events(100.0, [100.0], {-1.0: 10.0})
