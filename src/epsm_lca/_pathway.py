# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""When each renovation step happens within the assessment period.

A step done in calendar year ``Y`` happens at the start of ``Y``. Its offset is
the number of years between the start of the period and that moment, so the
state it reaches is in use from period year ``offset + 1``. Steps without a
year all happen at the start of the period, which is the undated behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass


def calendar_years(value, name):
    """Validate an optional tuple of calendar years."""
    years = tuple(value or ())
    for year in years:
        calendar_year(year, name)
    return years


def calendar_year(value, name):
    """Validate one optional calendar year."""
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 9999
    ):
        raise ValueError(f"{name} must be a calendar year such as 2027")
    return value


@dataclass(frozen=True)
class Schedule:
    """Offsets, in years from the start of the period, of the baseline and each step.

    Examples
    --------
    >>> schedule = Schedule(50.0, 2027, (0.0, 0.0, 8.0))
    >>> schedule.year(2)
    2035
    >>> schedule.spans(2)
    [(1, 0.0, 8.0), (2, 8.0, 50.0)]
    >>> schedule.spans(1)
    [(1, 0.0, 50.0)]
    """

    period: float | None
    start_year: int | None
    offsets: tuple[float, ...]

    def year(self, step):
        """Calendar year of a step; None for the baseline or without a start year."""
        if step == 0 or self.start_year is None:
            return None
        return self.start_year + int(self.offsets[step])

    def calendar(self, offset):
        """Calendar year in which a moment of the period falls, if known."""
        if self.start_year is None:
            return None
        year = self.start_year + offset
        return int(year) if float(year).is_integer() else year

    def simple(self, step):
        """True when the state after ``step`` is in use for the whole period."""
        return self.offsets[step] == 0

    def spans(self, step):
        """States in use on the pathway through ``step``: ``(state, begin, end)``.

        The baseline runs until the first step, each state until the next step,
        and the last one until the end of the period. States replaced in the
        same year they were reached are left out.
        """
        ends = (*self.offsets[1 : step + 1], self.period)
        return [
            (state, self.offsets[state], end)
            for state, end in zip(range(step + 1), ends)
            if end > self.offsets[state]
        ]


def stage_schedule(stages, settings):
    """Place Core's renovation stages within the settings' period.

    Years come from ``settings.stage_years`` when given, otherwise from each
    stage's ``year`` (Core's dated renovation states). Without a
    ``start_year`` the period starts in the first stage's year.

    Raises
    ------
    ValueError
        Some stages have years and others do not, years decrease, or a stage
        falls outside the period.
    """
    stages = tuple(stages)
    declared = tuple(getattr(settings, "stage_years", ()) or ())
    if declared and len(declared) != len(stages):
        raise ValueError(
            f"stage_years names {len(declared)} years for {len(stages)} renovation steps"
        )
    years = declared or tuple(getattr(stage, "year", None) for stage in stages)
    period = settings.period_years
    start = settings.start_year
    if all(year is None for year in years):
        return Schedule(period, start, (0.0,) * (len(stages) + 1))
    if any(year is None for year in years):
        raise ValueError("Give every renovation step a year, or none of them")
    if start is None:
        start = years[0]
    offsets = [0.0]
    for step, year in enumerate(years, 1):
        offset = float(year - start)
        if offset < offsets[-1] and step > 1:
            raise ValueError("Renovation step years must not decrease")
        if offset < 0 or (period is not None and offset >= period):
            raise ValueError(
                f"Step {step} in {year} is outside the period starting in {start}"
            )
        offsets.append(offset)
    return Schedule(period, start, tuple(offsets))
