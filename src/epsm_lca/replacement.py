# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""B4 replacement of renovation work whose service life ends within the period.

Work installed by a renovation measure is replaced each time its service life
ends while it is still in the building and the period has not ended: for work
installed at the start of the period that is ``ceil(period / life) - 1`` times,
at years ``life``, ``2 * life`` and so on (EN 15978). Work installed by a dated
step is counted from its installation year, and work that a later step removes
is replaced only until then. Each replacement installs the same occurrence
again and removes the worn one, so it counts the selected installation (A) and
removal (C) modules once more. Existing components of the baseline are
replaced only when their service lives and ages are given; see ``existing``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from ._validation import finite_sum, number, text


@dataclass(frozen=True)
class ServiceLife:
    """A sourced service life in years for a renovation candidate or measure.

    Examples
    --------
    >>> ServiceLife(25, "Catalogue assumption").replacement_years(60)
    (25.0, 50.0)
    """

    years: float
    source: str

    def __post_init__(self):
        if number(self.years, "service life years") <= 0:
            raise ValueError("Service life years must be finite and positive")
        text(self.source, "service life source")
        object.__setattr__(self, "years", float(self.years))

    def replacement_years(self, period, installed=0.0, until=None):
        """Years, from the start of the period, in which the work is replaced.

        ``installed`` is when the work was installed and ``until`` when a later
        step removes it; both are years from the start of the period. Work is
        not replaced at the moment the period ends or the work is removed.

        Examples
        --------
        >>> ServiceLife(20, "Catalogue assumption").replacement_years(50, 8)
        (28.0, 48.0)
        >>> ServiceLife(20, "Catalogue assumption").replacement_years(50, 8, until=40)
        (28.0,)
        """
        end = period if until is None else min(period, until)
        count = max(math.ceil((end - installed) / self.years) - 1, 0)
        return tuple(installed + self.years * k for k in range(1, count + 1))

    def to_dict(self):
        return {"years": self.years, "source": self.source}


def life_for(service_lives: Mapping, measure_id, candidate_id=None):
    """Service life by catalogue candidate ID, else by measure ID."""
    if candidate_id is not None and candidate_id in service_lives:
        return service_lives[candidate_id]
    return service_lives.get(measure_id)


def installations(stages):
    """Every occurrence the stages installed, with when it came and went.

    Returns ``(row, stage, installed_step, removed_step)`` records in
    installation order; ``removed_step`` is None for work still present after
    the last stage.
    """
    from .assessment import flow_rows

    records, present = [], {}
    for step, stage in enumerate(stages, 1):
        installed, removed = flow_rows(stage.material_flows)
        for row in removed:
            index = present.pop(row.occurrence_id, None)
            if index is not None:
                records[index] = (*records[index][:3], step)
        for row in installed:
            present[row.occurrence_id] = len(records)
            records.append((row, stage, step, None))
    return records


def surviving_installations(stages):
    """Installed occurrences still present after ``stages``, with their stage.

    Returns ``{occurrence_id: (row, stage)}``. Occurrences removed by a later
    stage are dropped, so replaced windows are not replaced again.
    """
    return {
        row.occurrence_id: (row, stage)
        for row, stage, _, removed in installations(stages)
        if removed is None
    }


def replacement_impact(stages, settings, *, step, schedule=None):
    """B4 impact of replacing renovation work while it is in the building.

    Returns ``(total, requirements, contributions)`` like ``material_impact``.
    Each contribution keeps its original module as ``replaced_module`` and the
    replacement ``year``, counted from the start of the period; its module is
    ``B4``. With a known start year it also has the ``calendar_year``.
    """
    from ._pathway import stage_schedule
    from .assessment import material_impact

    if schedule is None:
        schedule = stage_schedule(stages, settings)
    period = settings.period_years
    missing, records, values = [], [], []
    for row, stage, installed_step, removed_step in installations(stages):
        occurrence = row.occurrence_id
        installed = schedule.offsets[installed_step]
        until = period if removed_step is None else schedule.offsets[removed_step]
        if until <= installed:
            continue
        recorded = getattr(stage, "installed_by", None)
        if recorded is None:
            missing.append(
                "Core does not record which measure installed each material; "
                "update epsm_core to count replacements"
            )
            continue
        measure = dict(recorded).get(occurrence)
        if measure is None:
            missing.append(f"{occurrence}: the installing measure is unknown")
            continue
        candidates = {q.measure_id: q.candidate_id for q in stage.quantities}
        life = life_for(settings.service_lives, measure, candidates.get(measure))
        if life is None:
            missing.append(f"{measure}: service life is missing")
            continue
        replaced = life.replacement_years(period, installed, until)
        if not replaced:
            continue
        total, gaps, parts = material_impact(
            (row,), (row,), settings, stage_id=stage.stage_id, step=step
        )
        missing.extend(gaps)
        for year in replaced:
            for part in parts:
                record = dict(
                    part,
                    module="B4",
                    replaced_module=part["module"],
                    measure_id=measure,
                    year=year,
                    service_life_years=life.years,
                    service_life_source=life.source,
                )
                if schedule.start_year is not None:
                    record["calendar_year"] = schedule.calendar(year)
                records.append(record)
            if total is not None:
                values.append(total)
    total = finite_sum(values)
    if total is None:
        missing.append("Calculated replacement impact total must be finite")
    return (
        (None if missing else total),
        tuple(dict.fromkeys(missing)),
        tuple(records),
    )
