# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Apply explicit climate factors; Core owns quantities and Data owns factors.

Calculations use loaded values only. No simulation, data lookup or file access
occurs here. Settings/results remain exported for historical direct imports.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

from epsm_lca._logging import context_logger
from epsm_lca._logging import operation as logged_operation

from ._timeline import years
from ._validation import finite_sum, number, text
from .profiles import FactorProfile, FactorTrajectory
from .result import LCAResult
from .settings import AssessmentSettings

logger = context_logger(__name__)
_FIELDS = ("mass_kg", "area_m2", "volume_m3", "count", "capacity_kw")


def _get(item, name, default=None):
    return (
        item.get(name, default)
        if isinstance(item, Mapping)
        else getattr(item, name, default)
    )


def quantity_record(row):
    """Detach occurrence identity and all known bases, including removed quantities."""
    identity = text(_get(row, "material_id"), "material_id")
    result = {
        key: _get(row, key)
        for key in (
            "occurrence_id",
            "material_name",
            "element_id",
            "component_id",
            "layer_id",
            "role",
            "kind",
        )
    }
    result["material_id"] = identity
    for field in _FIELDS:
        value = _get(row, field)
        result[field] = (
            None if value is None else number(value, field, nonnegative=True)
        )
    result["factor_refs"] = dict(_get(row, "factor_refs", {}) or {})
    return result


def flow_rows(flow):
    """Missing flow fields are invalid, never an empty recorded intervention."""
    result = []
    absent = object()
    for name in ("installed", "removed"):
        rows = _get(flow, name, absent)
        if (
            rows is absent
            or isinstance(rows, (str, bytes, Mapping))
            or not isinstance(rows, Iterable)
        ):
            raise ValueError(f"Renovation flow requires an explicit {name} sequence")
        result.append(tuple(rows))
    return tuple(result)


def material_impact(
    installed,
    removed,
    settings,
    *,
    stage_id=None,
    step=None,
    requirements=(),
    modules=None,
):
    """Count each occurrence once per selected module, retaining finite evidence.

    A modules apply to installed rows and C modules to removed rows. ``modules``
    overrides that choice per action, for example ``{"removed": ("D",)}``.
    """
    missing, contributions, values = list(requirements), [], []
    for action, rows in (("installed", installed), ("removed", removed)):
        selected = (
            tuple(
                m
                for m in settings.material_modules
                if m.startswith("A" if action == "installed" else "C")
            )
            if modules is None
            else tuple(modules.get(action, ()))
        )
        for row in rows:
            record = quantity_record(row)
            identity = record["material_id"]
            for module in selected:
                factor = settings.material_factors.get(identity, {}).get(module)
                if factor is None:
                    missing.append(f"{identity}: factor {module} is missing")
                    continue
                field = {
                    "kg": "mass_kg",
                    "m2": "area_m2",
                    "m3": "volume_m3",
                    "item": "count",
                    "kW": "capacity_kw",
                }[factor.unit]
                amount = record[field]
                if amount is None:
                    missing.append(f"{identity}: known nonnegative {field} is required")
                    continue
                impact = amount * factor.value
                if not math.isfinite(impact):
                    missing.append(
                        f"{identity}: calculated {module} impact must be finite"
                    )
                    continue
                values.append(impact)
                contributions.append(
                    dict(
                        occurrence_id=record["occurrence_id"],
                        material_id=identity,
                        action=action,
                        module=module,
                        quantity=amount,
                        unit=factor.unit,
                        factor_value=factor.value,
                        gwp_kgco2e=impact,
                        source=factor.source,
                        stage_id=stage_id,
                        step=step,
                    )
                )
    total = finite_sum(values)
    if total is None:
        missing.append("Calculated material impact total must be finite")
    return (
        (None if missing else total),
        tuple(dict.fromkeys(missing)),
        tuple(contributions),
    )


def module_d_impact(removed, settings, *, stage_id=None, step=None):
    """Module D credits and loads of removed materials, reported on their own.

    Module D covers what happens beyond the system boundary: the benefit of
    reusing or recycling what is taken out, net of the loads of doing so
    (EN 15978, EN 15804). It is counted only when ``"D"`` is among the
    settings' material modules, from the material's ``D`` factor, usually
    negative. A missing D factor makes only the D total unknown; it never
    holds up the A to C result.

    Parameters
    ----------
    removed : iterable
        Removed occurrences, as for :func:`material_impact`.
    settings : AssessmentSettings
        Selected modules and factors.
    stage_id, step : optional
        Recorded on each contribution.

    Returns
    -------
    tuple
        ``(total, requirements, contributions)``. ``total`` is None when D is
        not selected or a removed material lacks its D factor or quantity.

    Examples
    --------
    >>> from epsm_lca import AssessmentSettings
    >>> module_d_impact((), AssessmentSettings(30, include_energy=False))
    (None, (), ())
    """
    if "D" not in settings.material_modules:
        return None, (), ()
    return material_impact(
        (), removed, settings, stage_id=stage_id, step=step, modules={"removed": ("D",)}
    )


def factor_mean(factor):
    return (
        factor.mean
        if isinstance(factor, (FactorProfile, FactorTrajectory))
        else factor.value
    )


def annual_factor_product(factor, annual_kwh, hourly_kwh=None, *, flat=False):
    """Annual delivered energy times a constant or time-varying per-kWh factor.

    Returns ``(value, basis)``; value is None, with the reason as basis, when a
    varying factor meets annual-only energy and the flat approximation is off.
    """
    if not isinstance(factor, FactorProfile):
        return annual_kwh * factor.value, "constant"
    if hourly_kwh is not None:
        return factor.apply(hourly_kwh), f"hourly energy x {factor.kind} profile"
    if not factor.varies:
        return annual_kwh * factor.values[0], "constant"
    if flat:
        return (
            annual_kwh * factor.mean,
            f"flat-demand approximation of a {factor.kind} profile",
        )
    return None, (
        f"hourly delivered energy is needed for its {factor.kind} factor "
        "(or allow the flat-demand approximation)"
    )


def period_factor_product(factor, annual_kwh, hourly_kwh, period, *, flat=False):
    """Delivered energy times a factor over the period, with its yearly values.

    Returns ``(total, yearly, basis)``. ``yearly`` lists each year's amount, with
    a partial last year counted for its share, only for a ``FactorTrajectory``;
    otherwise it is None and every year has the same amount. ``total`` is None,
    with the reason as basis, when any year cannot be valued.
    """
    if not isinstance(factor, FactorTrajectory):
        annual, basis = annual_factor_product(factor, annual_kwh, hourly_kwh, flat=flat)
        return (None if annual is None else annual * period), None, basis
    if not factor.covers(period):
        return None, None, f"its trajectory covers fewer than {period:g} years"
    yearly, bases = [], set()
    for year, share in years(period):
        annual, basis = annual_factor_product(
            factor.years[year - 1], annual_kwh, hourly_kwh, flat=flat
        )
        if annual is None:
            return None, None, f"year {year}: {basis}"
        yearly.append(annual * share)
        bases.add(basis)
    return (
        math.fsum(yearly),
        tuple(yearly),
        "yearly trajectory: " + "; ".join(sorted(bases)),
    )


def span_factor_product(
    factor, annual_kwh, hourly_kwh, period, begin, end, *, flat=False
):
    """Delivered energy times a factor for the part of the period it is in use.

    A state in use from ``begin`` to ``end`` years after the start of the period
    counts each period year for the share of it that falls in that span.
    Returns ``(total, yearly, basis)`` like ``period_factor_product``, except
    that ``yearly`` always has one value per period year, zero outside the span.

    Examples
    --------
    >>> from epsm_data import EnvironmentalFactor
    >>> factor = EnvironmentalFactor(0.1, "kWh", "B6", "Teaching")
    >>> total, yearly, _ = span_factor_product(factor, 1000, None, 4, 1, 3)
    >>> total, yearly
    (200.0, (0.0, 100.0, 100.0, 0.0))
    """
    trajectory = isinstance(factor, FactorTrajectory)
    if trajectory and not factor.covers(period):
        return None, None, f"its trajectory covers fewer than {period:g} years"
    yearly, bases = [], set()
    for year, _ in years(period):
        share = max(0.0, min(year, end, period) - max(year - 1, begin))
        if not share:
            yearly.append(0.0)
            continue
        annual, basis = annual_factor_product(
            factor.years[year - 1] if trajectory else factor,
            annual_kwh,
            hourly_kwh,
            flat=flat,
        )
        if annual is None:
            return None, None, f"year {year}: {basis}" if trajectory else basis
        yearly.append(annual * share)
        bases.add(basis)
    basis = "; ".join(sorted(bases))
    return (
        math.fsum(yearly),
        tuple(yearly),
        "yearly trajectory: " + basis if trajectory else basis,
    )


def export_credit(energy, settings):
    """Module D: avoided grid impact of exported energy over the period, outside the total.

    Uses the exported carrier's own B6 factor, weighted hourly when available.
    Returns ``(kgco2e or None, lines, requirements)``; the value is a negative
    credit and is never added to B6 or to combined totals.
    """
    lines, missing, values = [], [], []
    exported = _get(energy, "exported_by_carrier", None) or {}
    hourly = _get(energy, "exported_hourly_by_carrier", None) or {}
    for carrier, annual_kwh in exported.items():
        if not annual_kwh:
            continue
        factor = settings.carrier_factors.get(carrier)
        if factor is None:
            missing.append(f"{carrier} export: operational factor is missing")
            continue
        period_value, _, basis = period_factor_product(
            factor,
            annual_kwh,
            hourly.get(carrier),
            settings.period_years,
            flat=settings.flat_profile_for_annual_energy,
        )
        if period_value is None:
            missing.append(f"{carrier} export: {basis}")
            continue
        credit = -period_value
        values.append(credit)
        lines.append(
            {
                "carrier": carrier,
                "module": "D",
                "quantity": annual_kwh * settings.period_years,
                "unit": "kWh",
                "gwp_kgco2e": credit,
                "basis": basis,
                "source": factor.source,
            }
        )
    total = finite_sum(values) if not missing else None
    return total, tuple(lines), tuple(missing)


def energy_impact(energy, settings, *, span=None):
    """Assess one annual building state; never accumulate ancestors' operating years.

    ``span`` is ``(begin, end)`` in years from the start of the period when the
    state is in use for only part of it; each contribution then lists its
    impact per period year. Without it the state is in use for the whole period.
    """
    if not settings.include_energy:
        return None, (), ()
    missing, contributions, values = [], [], []
    if (
        not _get(energy, "complete", False)
        or not _get(energy, "annual", False)
        or _get(energy, "boundary") != settings.energy_boundary
    ):
        missing.append(
            "Complete annual delivered energy for the selected boundary is required"
        )
    carriers = _get(energy, "delivered_by_carrier", {})
    if carriers is None:
        carriers = {}
    if not isinstance(carriers, Mapping):
        raise ValueError("Delivered energy must map carrier names to annual kWh")
    if not carriers:
        missing.append("Delivered energy by carrier is missing")
    hourly = _get(energy, "hourly_by_carrier", None) or {}
    for carrier, value in carriers.items():
        text(carrier, "energy carrier")
        factor = settings.carrier_factors.get(carrier)
        if value is None:
            missing.append(f"{carrier}: annual delivered energy is missing")
            continue
        annual_kwh = number(
            value, f"{carrier}: annual delivered energy", nonnegative=True
        )
        if factor is None:
            missing.append(f"{carrier}: operational factor is missing")
            continue
        if span is None:
            duration = settings.period_years
            impact, yearly, basis = period_factor_product(
                factor,
                annual_kwh,
                hourly.get(carrier),
                settings.period_years,
                flat=settings.flat_profile_for_annual_energy,
            )
        else:
            duration = span[1] - span[0]
            impact, yearly, basis = span_factor_product(
                factor,
                annual_kwh,
                hourly.get(carrier),
                settings.period_years,
                *span,
                flat=settings.flat_profile_for_annual_energy,
            )
        if impact is None:
            missing.append(f"{carrier}: {basis}")
            continue
        period_kwh = annual_kwh * duration
        if not math.isfinite(period_kwh) or not math.isfinite(impact):
            missing.append(
                f"{carrier}: calculated period energy and operational impact must be finite"
            )
            continue
        values.append(impact)
        record = dict(
            carrier=carrier,
            module="B6",
            quantity=period_kwh,
            unit="kWh",
            factor_value=impact / period_kwh if period_kwh else factor_mean(factor),
            gwp_kgco2e=impact,
            source=factor.source,
            factor_basis=basis,
        )
        if yearly is not None:
            record["yearly_gwp_kgco2e"] = list(yearly)
        contributions.append(record)
    total = finite_sum(values)
    if total is None:
        missing.append("Calculated operational impact total must be finite")
    return (
        (None if missing else total),
        tuple(dict.fromkeys(missing)),
        tuple(contributions),
    )


def pathway_energy_impact(spans, energy, settings, schedule):
    """B6 of a staged pathway: each state's energy for the years it is in use.

    ``spans`` are ``(state, begin, end)`` from ``Schedule.spans``; ``energy``
    maps states to supplied annual energy. Every state in use needs its own
    energy. Each contribution names its state and its years: from the start of
    ``from_year`` until the start of ``until_year``.
    """
    if not settings.include_energy:
        return None, (), ()
    missing, contributions, values = [], [], []
    for state, begin, end in spans:
        supplied = energy.get(state)
        if supplied is None:
            name = "the baseline" if state == 0 else f"step {state}"
            missing.append(
                f"Energy for {name} is required: it is in use for "
                f"{end - begin:g} years of the period"
            )
            continue
        total, gaps, records = energy_impact(supplied, settings, span=(begin, end))
        missing.extend(gaps)
        if total is not None:
            values.append(total)
        for record in records:
            contributions.append(
                dict(
                    record,
                    state_step=state,
                    from_offset_years=begin,
                    to_offset_years=end,
                    from_year=schedule.calendar(begin),
                    until_year=schedule.calendar(end),
                    source_energy=supplied.source,
                )
            )
    total = finite_sum(values)
    if total is None:
        missing.append("Calculated operational impact total must be finite")
    return (
        (None if missing else total),
        tuple(dict.fromkeys(missing)),
        tuple(contributions),
    )


@logged_operation(
    "lca.assessment",
    result_details=lambda result: {
        "status": result.status,
        "requirement_count": len(result.requirements),
        "contribution_count": result.summary()["contribution_count"],
    },
)
def assess(
    quantities,
    flows,
    energy,
    settings=None,
    *,
    baseline_quantities=None,
    requirements=(),
) -> LCAResult:
    """Assess a reached state and all its interventions (the existing EPSM route).

    Parameters
    ----------
    quantities : iterable
        Current physical occurrences, with kg, m2, m3 or item quantities.
    flows : iterable
        Ordered interventions with explicit installed and removed sequences.
    energy : object or mapping
        Complete annual delivered energy by carrier, boundary and annual flag.
    settings : AssessmentSettings, optional
        Declared period and factors; absent settings produce an incomplete result.
    baseline_quantities : iterable, optional
        Original inventory, required for include-baseline after renovation.
    requirements : iterable of str, optional
        Unresolved physical history passed by Core/EPSM.

    Returns
    -------
    LCAResult
        Fixed totals, sourced contributions and missing-input explanations.

    Notes
    -----
    New building-based use is taught through assess_renovation. No input is
    changed and no energy calculation is started.

    Examples
    --------
    >>> result = assess((), (), None)
    >>> result.status
    'incomplete'
    """
    if settings is None:
        return LCAResult(
            "incomplete",
            None,
            None,
            None,
            (*requirements, "Assessment settings are required"),
        )
    if not isinstance(settings, AssessmentSettings):
        raise ValueError("settings must be AssessmentSettings")
    missing, contributions, values = list(requirements), [], []
    flows = tuple(flows)
    if settings.baseline == "include":
        if flows and baseline_quantities is None:
            missing.append("Original baseline inventory is required")
        else:
            total, gaps, records = material_impact(
                quantities if baseline_quantities is None else baseline_quantities,
                (),
                settings,
                step=0,
            )
            missing.extend(gaps)
            contributions.extend(records)
            if total is not None:
                values.append(total)
    credits, credit_gaps = [], []
    for flow in flows:
        installed, removed = flow_rows(flow)
        total, gaps, records = material_impact(
            installed,
            removed,
            settings,
            stage_id=_get(flow, "stage_id"),
            step=_get(flow, "order"),
        )
        missing.extend(gaps)
        contributions.extend(records)
        if total is not None:
            values.append(total)
        credit, gaps, records = module_d_impact(
            removed, settings, stage_id=_get(flow, "stage_id"), step=_get(flow, "order")
        )
        credit_gaps.extend(gaps)
        contributions.extend(records)
        credits.append(credit)
    module_d = (
        None
        if "D" not in settings.material_modules or credit_gaps or None in credits
        else finite_sum(credits)
        if credits
        else 0.0
    )
    material = finite_sum(values)
    if material is None:
        missing.append("Calculated material impact total must be finite")
    material = None if missing else material
    operational, energy_missing, records = energy_impact(energy, settings)
    missing.extend(energy_missing)
    contributions.extend(records)
    total = None
    if not missing:
        total = (
            finite_sum((material, operational)) if settings.include_energy else material
        )
        if total is None:
            missing.append("Calculated combined impact total must be finite")
    return LCAResult(
        "incomplete" if missing else "complete",
        material,
        operational,
        total,
        tuple(dict.fromkeys(missing)),
        tuple(contributions),
        include_energy=settings.include_energy,
        assessment=settings.to_dict(),
        module_d_gwp_kgco2e=module_d,
        module_d_requirements=tuple(dict.fromkeys(credit_gaps)),
    )
