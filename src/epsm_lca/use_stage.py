# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Use stage beyond replacement and energy: B1, B2, B3, B5 and B7 (EN 15978).

B1 in-use emissions (such as refrigerant leakage), B2 maintenance, B3 repair and
B5 refurbishment are declared per renovation measure, as carbon and cost per unit
of one of the measure's quantity drivers, either each year or every so many
years. They are counted while the measure is in the building: from the step that
installs it until a later step removes everything it installed, or the end of the
period, as for B4 replacement. B7 is the building's water use in each state times
a sourced water factor and price.

By default the declarations start from epsm_data's sourced use-stage values,
which callers can replace per candidate. Nothing else is assumed: a measure
without a declaration is reported as missing, and an empty declaration states
that it has none. Carbon is never discounted; cost is
escalated and discounted each year as in ``assess_renovation_cost``.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from epsm_core import Building

from ._pathway import stage_schedule
from ._tables import TableMethods
from ._timeline import years
from ._validation import finite_sum, number, text
from .replacement import installations
from .settings import AssessmentSettings

MEASURE_MODULES = ("B1", "B2", "B3", "B5")
MODULES = (*MEASURE_MODULES, "B7")


def _drivers():
    from epsm_data.contract import QuantityDriver

    return {driver.value for driver in QuantityDriver}


def _optional(value, label):
    return None if value is None else number(value, label)


@dataclass(frozen=True)
class UseStageActivity:
    """A sourced B1, B2, B3 or B5 activity of one renovation measure.

    ``kgco2e`` and ``cost`` are per unit of ``driver`` (a Core quantity driver
    such as ``heating_capacity_kw`` or ``element_area_m2``), per year when
    ``interval_years`` is None, otherwise each time the activity is done, every
    ``interval_years`` while the measure is in place (not at the moment it is
    removed or the period ends). Either value may be None when the source does
    not give it; that part of the result then stays unknown.

    Examples
    --------
    >>> service = UseStageActivity("B2", "heating_capacity_kw", 1.5, 120.0,
    ...                       source="Manufacturer service plan")
    >>> service.times(10.0)
    10.0
    >>> UseStageActivity("B5", "element_area_m2", 4.0, None, interval_years=15,
    ...             source="Catalogue assumption").times(40.0)
    2
    """

    module: str
    driver: str
    kgco2e: float | None
    cost: float | None
    source: str
    interval_years: float | None = None
    description: str = ""

    def __post_init__(self):
        if self.module not in MEASURE_MODULES:
            raise ValueError(
                f"Use activity module must be one of {MEASURE_MODULES}; "
                "B4 is replacement and B6 energy, B7 is water use"
            )
        if self.driver not in _drivers():
            raise ValueError(f"Unknown quantity driver {self.driver!r}")
        for name in ("kgco2e", "cost"):
            object.__setattr__(
                self, name, _optional(getattr(self, name), f"use activity {name}")
            )
        if self.kgco2e is None and self.cost is None:
            raise ValueError("A use activity needs carbon, cost or both")
        if self.interval_years is not None:
            interval = number(self.interval_years, "use activity interval")
            if interval <= 0:
                raise ValueError("Use activity interval must be positive")
            object.__setattr__(self, "interval_years", float(interval))
        text(self.source, "use activity source")
        if not isinstance(self.description, str):
            raise ValueError("Use activity description must be text")

    def times(self, years_in_place: float):
        """Years counted (yearly) or occurrences (with an interval) in that time."""
        if self.interval_years is None:
            return float(years_in_place)
        return max(math.ceil(years_in_place / self.interval_years) - 1, 0)

    def occurrences(self, begin: float, end: float):
        """``(year, share)`` pairs, in years from the start of the period.

        Yearly activities give each period year ``t`` (spanning ``t - 1`` to
        ``t``) with the share of it the measure is in place; others give each
        time the activity is done, with share 1.
        """
        if end <= begin:
            return []
        if self.interval_years is None:
            return [
                (year, overlap)
                for year, _ in years(end)
                if (overlap := min(year, end) - max(year - 1, begin)) > 0
            ]
        return [
            (begin + self.interval_years * k, 1.0)
            for k in range(1, self.times(end - begin) + 1)
        ]

    def to_dict(self):
        return {
            "module": self.module,
            "driver": self.driver,
            "kgco2e": self.kgco2e,
            "cost": self.cost,
            "source": self.source,
            "interval_years": self.interval_years,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, value):
        return cls(**value)


@dataclass(frozen=True)
class WaterFactor:
    """Carbon and price of one m³ of water supplied and treated (B7).

    Examples
    --------
    >>> WaterFactor(0.3, 40.0, "Water utility, 2025").kgco2e_per_m3
    0.3
    """

    kgco2e_per_m3: float | None
    price_per_m3: float | None
    source: str

    def __post_init__(self):
        for name in ("kgco2e_per_m3", "price_per_m3"):
            value = _optional(getattr(self, name), f"water {name}")
            if value is not None and value < 0:
                raise ValueError(f"Water {name} must not be negative")
            object.__setattr__(self, name, value)
        text(self.source, "water factor source")

    def to_dict(self):
        return {
            "kgco2e_per_m3": self.kgco2e_per_m3,
            "price_per_m3": self.price_per_m3,
            "source": self.source,
        }


def data_defaults():
    """Data's sourced use-stage values: ``(activities, water_factor, currency)``.

    ``activities`` maps each renovation candidate that Data declares (sourced or
    assumed) to its ``UseStageActivity`` tuple; candidates Data has no source for are
    left out, so they are reported as missing. Returns None with an epsm_data
    release that has no use-stage values.
    """
    try:
        from epsm_data.lifecycle import load_use_stage
    except ImportError:
        return None
    values = load_use_stage()
    activities = {}
    for candidate_id, entry in values.entries.items():
        if not entry.complete:
            continue
        source = (
            f"{entry.source.title} ({entry.source.publisher}); epsm_data use stage, "
            f"{entry.status}"
        )
        activities[candidate_id] = tuple(
            UseStageActivity(
                item.module,
                item.driver,
                item.kgco2e,
                item.cost,
                source,
                interval_years=item.interval_years,
                description=item.description,
            )
            for item in entry.activities
        )
    water = values.water
    factor = None
    if water.price_per_m3 is not None or water.kgco2e_per_m3 is not None:
        factor = WaterFactor(
            water.kgco2e_per_m3,
            water.price_per_m3,
            f"price: {water.price_source.title} ({water.price_source.publisher}), "
            f"{water.price_status}; carbon: {water.carbon_status}",
        )
    return activities, factor, values.currency


def _removed_at(stages, schedule):
    """When each installed measure leaves the building, by ``(step, measure_id)``.

    A measure leaves when a later step has removed everything it installed;
    one that installed nothing, or still has something in place, stays.
    """
    by_measure = {}
    for row, stage, installed_step, removed_step in installations(stages):
        measure = dict(getattr(stage, "installed_by", None) or {}).get(
            row.occurrence_id
        )
        if measure is not None:
            by_measure.setdefault((installed_step, measure), []).append(removed_step)
    return {
        key: schedule.offsets[max(steps)]
        for key, steps in by_measure.items()
        if None not in steps
    }


def _activities_for(activities, quantities):
    if quantities.candidate_id in activities:
        return activities[quantities.candidate_id]
    return activities.get(quantities.measure_id)


def _measure_part(stages, schedule, activities, *, step, growth):
    """B1, B2, B3 and B5 records of the measures in ``stages``."""
    removed = _removed_at(stages, schedule)
    period = schedule.period
    missing, records = [], []
    for installed_step, stage in enumerate(stages, 1):
        begin = schedule.offsets[installed_step]
        quantified = {q.measure_id for q in stage.quantities}
        for measure_id in stage.measure_ids:
            if measure_id not in quantified:
                missing.append(
                    f"{measure_id}: not a catalogue measure; no quantities for its use stage"
                )
        for quantities in stage.quantities:
            declared = _activities_for(activities, quantities)
            if declared is None:
                missing.append(
                    f"{quantities.measure_id}: no use-stage declaration for "
                    f"{quantities.candidate_id} (declare () for none)"
                )
                continue
            end = removed.get((installed_step, quantities.measure_id), period)
            drivers = dict(quantities.drivers)
            for activity in declared:
                amount = drivers.get(activity.driver)
                if amount is None:
                    missing.append(
                        f"{quantities.measure_id}: quantity driver {activity.driver} is missing"
                    )
                    continue
                for year, share in activity.occurrences(begin, end):
                    record = {
                        "module": activity.module,
                        "step": step,
                        "installed_step": installed_step,
                        "measure_id": quantities.measure_id,
                        "candidate_id": quantities.candidate_id,
                        "driver": activity.driver,
                        "quantity": amount,
                        "year": year,
                        "share": share,
                        "kgco2e": None
                        if activity.kgco2e is None
                        else amount * activity.kgco2e * share,
                        "cost": None
                        if activity.cost is None
                        else amount * activity.cost * share,
                        "present_value": None
                        if activity.cost is None
                        else amount * activity.cost * share * growth**year,
                        "description": activity.description,
                        "source": activity.source,
                    }
                    if schedule.start_year is not None:
                        record["calendar_year"] = (
                            schedule.start_year + year - 1
                            if activity.interval_years is None
                            else schedule.calendar(year)
                        )
                    records.append(record)
    return missing, records


def _water_part(schedule, water, factor, *, step, growth):
    """B7 records of the states in use through ``step``."""
    if water is None:
        return [], []
    if factor is None:
        return ["Water factor is required for B7"], []
    missing, records = [], []
    for state, begin, end in (
        schedule.spans(step) if step else [(0, 0.0, schedule.period)]
    ):
        volume = water.get(state)
        if volume is None:
            missing.append(f"Step {state}: annual water use is missing")
            continue
        for year, _ in years(end):
            share = min(year, end) - max(year - 1, begin)
            if share <= 0:
                continue
            cost = (
                None
                if factor.price_per_m3 is None
                else volume * factor.price_per_m3 * share
            )
            records.append(
                {
                    "module": "B7",
                    "step": step,
                    "state": state,
                    "quantity": volume,
                    "year": year,
                    "share": share,
                    "kgco2e": None
                    if factor.kgco2e_per_m3 is None
                    else volume * factor.kgco2e_per_m3 * share,
                    "cost": cost,
                    "present_value": None if cost is None else cost * growth**year,
                    "description": "Water supply and treatment",
                    "source": factor.source,
                }
            )
    return missing, records


def _total(records, field, module=None):
    values = [r[field] for r in records if module is None or r["module"] == module]
    if any(value is None for value in values):
        return None
    return finite_sum(values) if values else 0.0


class UseStageResult(TableMethods):
    """B1, B2, B3, B5 and B7 carbon and cost for the baseline and every step.

    Row ``n`` is the building through step ``n``, as in ``RenovationResult``:
    measures of steps 1 to ``n`` with their activities over the period (from
    their step's year on a dated pathway), and the water use of each state while
    it is in use. Carbon is in kg CO2e and not discounted; ``cost`` is
    undiscounted and ``present_value`` escalated and discounted each year.
    """

    def __init__(self, rows, *, currency=None, settings=None):
        self._rows = tuple(MappingProxyType(dict(row)) for row in rows)
        self._currency = currency
        self._settings = None if settings is None else dict(settings)

    @property
    def complete(self) -> bool:
        """True when every row's carbon and cost are known."""
        return all(row["status"] == "complete" for row in self._rows)

    @property
    def currency(self):
        return self._currency

    def table(self) -> list[dict]:
        """One row per step with carbon by module, totals, cost and what is missing."""
        keys = (
            "step",
            *(f"{module}_kgco2e" for module in MODULES),
            "total_kgco2e",
            "cost",
            "present_value",
            "status",
            "requirements",
        )
        return [{key: row[key] for key in keys} for row in self._rows]

    def contributions(self, step: int | None = None) -> tuple[dict, ...]:
        """Every counted activity or water year, for one step or all of them."""
        return tuple(
            dict(record)
            for row in self._rows
            if step is None or row["step"] == step
            for record in row["contributions"]
        )

    def to_dict(self) -> dict:
        return {
            "rows": [
                {
                    **dict(row),
                    "requirements": list(row["requirements"]),
                    "contributions": [dict(r) for r in row["contributions"]],
                }
                for row in self._rows
            ],
            "currency": self._currency,
            "settings": self._settings,
        }

    @classmethod
    def from_dict(cls, value: Mapping) -> UseStageResult:
        rows = [
            {
                **row,
                "requirements": tuple(row["requirements"]),
                "contributions": tuple(row["contributions"]),
            }
            for row in value["rows"]
        ]
        return cls(rows, currency=value.get("currency"), settings=value.get("settings"))

    def __eq__(self, other):
        if not isinstance(other, UseStageResult):
            return NotImplemented
        return json.dumps(self.to_dict(), sort_keys=True) == json.dumps(
            other.to_dict(), sort_keys=True
        )

    __hash__ = None

    def __repr__(self) -> str:
        last = self._rows[-1]
        total = last["total_kgco2e"]
        shown = "unknown" if total is None else f"{total:.6g}"
        return (
            f"UseStageResult(steps={len(self._rows) - 1}, status={last['status']!r}, "
            f"final_kgco2e={shown}); try .table() or .contributions()"
        )


def assess_use_stage(
    building: Building,
    settings: AssessmentSettings,
    activities: Mapping[str, tuple[UseStageActivity, ...]] | None = None,
    *,
    water: Mapping[int, float] | None = None,
    water_factor: WaterFactor | None = None,
    discount_rate: float = 0.0,
    price_escalation: float = 0.0,
    currency: str | None = None,
    defaults: bool = True,
) -> UseStageResult:
    """Count B1, B2, B3, B5 and B7 for the baseline and every renovation step.

    Parameters
    ----------
    building : epsm_core.Building
        The final building, with Core's recorded renovation history.
    settings : AssessmentSettings
        The period and, on a dated pathway, ``start_year`` or ``stage_years``.
    activities : mapping, optional
        ``{candidate_id or measure_id: (UseStageActivity, ...)}``, looked up by
        catalogue candidate first, then by measure. ``()`` states that a measure
        has no use-stage activities; a measure that is not listed is reported as
        missing. Entries here replace Data's defaults for the same key.
    water : mapping of int to float, optional
        Annual water use in m³ per state: 0 is the baseline, 1..n the steps.
        Leave out to count no B7.
    water_factor : WaterFactor, optional
        For ``water``; Data's water price (carbon still unknown) by default.
    discount_rate, price_escalation : float, optional
        Real annual rates for ``present_value``, as in ``CostSettings``.
    currency : str, optional
        The currency of the declared costs, kept with the result; Data's (SEK)
        when its defaults are used.
    defaults : bool, optional
        Start from epsm_data's sourced use-stage values
        (``epsm_data.lifecycle.load_use_stage``). True by default; False uses
        only what is passed.

    Returns
    -------
    UseStageResult

    Examples
    --------
    >>> from epsm_core import Building
    >>> building = Building(preset="illustrative-reference")
    >>> result = assess_use_stage(
    ...     building, AssessmentSettings(50), water={0: 100.0},
    ...     water_factor=WaterFactor(0.3, 40.0, "Example utility"), defaults=False)
    >>> row = result.table()[0]
    >>> row["B7_kgco2e"], row["cost"]
    (1500.0, 200000.0)
    """
    if not isinstance(building, Building):
        raise ValueError("building must be an epsm_core Building")
    if not isinstance(settings, AssessmentSettings):
        raise ValueError("settings must be AssessmentSettings")
    given = dict(activities or {})
    activities = {}
    found = data_defaults() if defaults else None
    if found is not None:
        default_activities, default_water, default_currency = found
        activities.update(default_activities)
        if water_factor is None:
            water_factor = default_water
        if currency is None:
            currency = default_currency
    activities.update(given)
    for key, declared in activities.items():
        if not isinstance(declared, tuple) or not all(
            isinstance(item, UseStageActivity) for item in declared
        ):
            raise ValueError(f"{key}: activities must be a tuple of UseStageActivity")
    if water is not None:
        water = dict(water)
        for state, volume in water.items():
            if number(volume, f"water use of step {state}") < 0:
                raise ValueError("Water use must not be negative")
    if water_factor is not None and not isinstance(water_factor, WaterFactor):
        raise ValueError("water_factor must be a WaterFactor")
    for name, value in (
        ("discount_rate", discount_rate),
        ("price_escalation", price_escalation),
    ):
        if number(value, name) <= -1:
            raise ValueError(f"{name} must be above -1")
    growth = (1 + price_escalation) / (1 + discount_rate)
    stages = tuple(building.stages)
    schedule = stage_schedule(stages, settings)
    rows = []
    for step in range(len(stages) + 1):
        missing, records = _measure_part(
            stages[:step], schedule, activities, step=step, growth=growth
        )
        gaps, water_records = _water_part(
            schedule, water, water_factor, step=step, growth=growth
        )
        missing.extend(gaps)
        records.extend(water_records)
        by_module = {
            f"{module}_kgco2e": _total(records, "kgco2e", module) for module in MODULES
        }
        carbon = None if missing else _total(records, "kgco2e")
        cost = None if missing else _total(records, "cost")
        present = None if cost is None else _total(records, "present_value")
        if not missing and carbon is None:
            missing.append("Some declared activities have no carbon value")
        if not missing and cost is None:
            missing.append("Some declared activities have no cost")
        missing = tuple(dict.fromkeys(missing))
        rows.append(
            {
                "step": step,
                **by_module,
                "total_kgco2e": carbon,
                "cost": cost,
                "present_value": present,
                "status": "incomplete" if missing else "complete",
                "requirements": missing,
                "contributions": tuple(records),
            }
        )
    saved = {
        "period_years": settings.period_years,
        "start_year": settings.start_year,
        "stage_years": list(settings.stage_years),
        "discount_rate": discount_rate,
        "price_escalation": price_escalation,
        "defaults": found is not None,
        "activities": {
            key: [item.to_dict() for item in declared]
            for key, declared in given.items()
        },
        "water": None if water is None else {str(k): v for k, v in water.items()},
        "water_factor": None if water_factor is None else water_factor.to_dict(),
    }
    return UseStageResult(rows, currency=currency, settings=saved)
