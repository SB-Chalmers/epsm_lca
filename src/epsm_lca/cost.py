# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Price recorded renovation stages; Core owns quantities and Data owns rates.

Each catalogue measure in a Core renovation stage carries geometric quantity
drivers. A Data cost estimate gives rates per driver, split into material,
labour, subcontractor and overhead. Totals stay ``None`` whenever a rate, a
driver or part of a measure's scope is missing; the priced subtotal is always
reported. No currency conversion or price indexation is applied.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from epsm_core import Building
from epsm_data.renovation import MEASURE_TYPES, CostEstimate

from ._pathway import calendar_year, calendar_years, stage_schedule
from ._tables import TableMethods
from ._timeline import (
    discounted_payback,
    present_value,
    repay,
    repay_with_events,
    years,
)
from ._validation import finite_sum, number, text
from .assessment import annual_factor_product, flow_rows, period_factor_product
from .energy import AnnualEnergy
from .existing import ExistingComponents, existing_replacements
from .indicators import payback_years
from .profiles import FactorProfile, FactorTrajectory
from .replacement import ServiceLife, installations, life_for

try:  # Data lists the cost centres; older releases have four.
    from epsm_data.renovation.candidates import COST_CATEGORIES as CATEGORIES
except ImportError:  # pragma: no cover - depends on the installed Data release
    CATEGORIES = ("material", "labour", "subcontractor", "overhead")
PRICE_BASES = {
    "m2": "area_m2",
    "kg": "mass_kg",
    "m3": "volume_m3",
    "item": "count",
    "kW": "capacity_kw",
}


@dataclass(frozen=True)
class ComponentPrice:
    """A sourced price for replacing one kind of existing component.

    ``rate`` is in the settings' currency per ``unit`` of the component's own
    quantity: ``m2``, ``kg``, ``m3``, ``item`` or ``kW``.

    Examples
    --------
    >>> ComponentPrice(6500.0, "m2", "Teaching price").unit
    'm2'
    """

    rate: float
    unit: str
    source: str

    def __post_init__(self):
        if number(self.rate, "component price", nonnegative=True) is None:
            raise ValueError("A component price needs a rate")
        if self.unit not in PRICE_BASES:
            raise ValueError("Price unit must be m2, kg, m3, item or kW")
        text(self.source, "component price source")
        object.__setattr__(self, "rate", float(self.rate))


@dataclass(frozen=True)
class CostSettings:
    """Cost estimates by candidate ID and energy prices by carrier, in one currency.

    ``carrier_prices`` are ``FactorProfile`` records in ``<currency>/kWh``: constant,
    weekday/weekend 24-hour, monthly or 8760 hourly. ``period_years`` turns annual
    operating cost into an undiscounted period total. Varying prices need hourly
    delivered energy unless ``flat_profile_for_annual_energy`` is set.

    A price can also be a ``FactorTrajectory`` with one profile per year of
    ``period_years``; ``price_escalation`` must then be 0, since the trajectory
    states each year's price.

    With ``include_replacements``, each priced measure is bought again whenever
    its ``service_lives`` entry (by candidate or measure ID) ends within
    ``period_years``, at the same stage price, discounted to its year.

    ``discount_rate`` and ``price_escalation`` are real annual rates (0.03 is 3 %)
    used for present values, global cost and discounted payback. Investments are
    made at the start of year 1; operating cost in year ``t`` is multiplied by
    ``(1 + price_escalation)**t / (1 + discount_rate)**t``. Both are 0 by default,
    which keeps present values equal to the undiscounted period totals.

    ``start_year`` is the calendar year of year 1 and ``stage_years`` the
    calendar year of each renovation step, as in ``AssessmentSettings``; Core's
    step years are used when ``stage_years`` is empty. A step in year ``Y`` is
    paid at the start of ``Y`` and discounted from then. Operating cost uses the
    baseline's energy until the first step and each state's energy from its
    step year, and replacements are counted from each installation year.

    With ``existing`` (the same ``ExistingComponents`` as the assessment) and
    ``include_replacements``, the building's existing components are bought
    again when their lives end, at their ``existing_prices`` entry by component
    kind. A kind without a price leaves the replacement cost incomplete.

    ``removal_prices`` price the work of taking out equipment that a stage
    removes, such as the boiler a heat pump replaces. A key is the product ID
    of the removed installation and the rate is per unit of its quantity, in
    the settings' currency and at the price year of the estimates. The amount
    joins the stage's investment as labour and is also given as the stage's
    ``removal``. Removed equipment without an entry adds nothing: removing a
    window or a layer is part of the work that replaces it.

    Examples
    --------
    >>> settings = CostSettings({}, currency="SEK")
    >>> settings.currency
    'SEK'
    """

    estimates: Mapping[str, CostEstimate]
    currency: str = "SEK"
    carrier_prices: Mapping[str, FactorProfile | FactorTrajectory] = field(
        default_factory=dict
    )
    period_years: float | None = None
    export_prices: Mapping[str, FactorProfile | FactorTrajectory] = field(
        default_factory=dict
    )
    flat_profile_for_annual_energy: bool = False
    discount_rate: float = 0.0
    price_escalation: float = 0.0
    include_replacements: bool = False
    service_lives: Mapping[str, ServiceLife] = field(default_factory=dict)
    start_year: int | None = None
    stage_years: tuple[int, ...] = ()
    existing: ExistingComponents | None = None
    existing_prices: Mapping[str, ComponentPrice] = field(default_factory=dict)
    removal_prices: Mapping[str, ComponentPrice] = field(default_factory=dict)

    def __repr__(self):
        period = "None" if self.period_years is None else f"{self.period_years:g}"
        return (
            f"CostSettings(estimates={len(self.estimates)}, currency={self.currency!r}, "
            f"carriers={len(self.carrier_prices)}, period_years={period}, "
            f"discount_rate={self.discount_rate:g}; try assess_renovation_cost(...))"
        )

    def __post_init__(self):
        if self.existing is not None and not isinstance(
            self.existing, ExistingComponents
        ):
            raise ValueError("existing must be ExistingComponents")
        if any(
            not isinstance(p, ComponentPrice) for p in self.existing_prices.values()
        ):
            raise ValueError("existing_prices must map kinds to ComponentPrice")
        object.__setattr__(
            self, "existing_prices", MappingProxyType(dict(self.existing_prices))
        )
        if any(not isinstance(p, ComponentPrice) for p in self.removal_prices.values()):
            raise ValueError("removal_prices must map product IDs to ComponentPrice")
        object.__setattr__(
            self, "removal_prices", MappingProxyType(dict(self.removal_prices))
        )
        calendar_year(self.start_year, "start_year")
        object.__setattr__(
            self, "stage_years", calendar_years(self.stage_years, "stage_years")
        )
        if not isinstance(self.include_replacements, bool):
            raise ValueError("include_replacements must be True or False")
        if any(not isinstance(v, ServiceLife) for v in self.service_lives.values()):
            raise ValueError("service_lives must map IDs to ServiceLife records")
        object.__setattr__(
            self, "service_lives", MappingProxyType(dict(self.service_lives))
        )
        for name in ("discount_rate", "price_escalation"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= -1
            ):
                raise ValueError(f"{name} must be a finite rate above -1")
            object.__setattr__(self, name, float(value))
        for name in ("carrier_prices", "export_prices"):
            prices = dict(getattr(self, name))
            for carrier, price in prices.items():
                if (
                    not isinstance(price, (FactorProfile, FactorTrajectory))
                    or price.unit != f"{self.currency}/kWh"
                ):
                    raise ValueError(
                        f"{carrier}: prices must be FactorProfile records in "
                        f"{self.currency}/kWh"
                    )
                if isinstance(price, FactorTrajectory):
                    if self.period_years is None or not price.covers(self.period_years):
                        raise ValueError(
                            f"{carrier}: a price trajectory must cover period_years"
                        )
                    if self.price_escalation:
                        raise ValueError(
                            f"{carrier}: a price trajectory already states each "
                            "year's price; set price_escalation to 0"
                        )
            object.__setattr__(self, name, MappingProxyType(prices))
        if self.period_years is not None and not (
            isinstance(self.period_years, (int, float))
            and 0 < self.period_years < math.inf
        ):
            raise ValueError("period_years must be finite and positive")
        estimates = dict(self.estimates)
        for candidate_id, estimate in estimates.items():
            if not isinstance(estimate, CostEstimate):
                raise ValueError(
                    f"{candidate_id}: estimates must be epsm_data CostEstimate records"
                )
            if estimate.currency != self.currency:
                raise ValueError(
                    f"{candidate_id}: {estimate.currency} differs from {self.currency}; "
                    "convert prices before assessment"
                )
        object.__setattr__(self, "estimates", MappingProxyType(estimates))

    def check_basis(self, assessment):
        """List where these settings count a different basis than an LCA.

        Compares the period, its start year, the step years, whether
        replacements are counted, the service lives and the existing
        components with an ``AssessmentSettings``. An empty list means LCA and LCC
        are on the same basis; ``AssessmentSettings.cost_basis()`` gives
        matching values.

        Examples
        --------
        >>> from epsm_lca import AssessmentSettings
        >>> lca = AssessmentSettings(30, include_energy=False)
        >>> CostSettings({}, **lca.cost_basis()).check_basis(lca)
        []
        >>> CostSettings({}, period_years=50).check_basis(lca)
        ['period_years: LCC 50, LCA 30.0']
        """
        differences = []
        for name, value in assessment.cost_basis().items():
            mine = getattr(self, name)
            if name == "service_lives":
                mine = dict(mine)
                if self.include_replacements or assessment.include_replacements:
                    # A life only LCC knows is harmless: the LCA reports the
                    # measure as incomplete if it is on the building.
                    ids = sorted(set(value) - set(mine)) + sorted(
                        k
                        for k in set(mine) & set(value)
                        if mine[k].years != value[k].years
                    )
                    differences += [f"service life of {k} differs" for k in ids]
            elif name == "existing":
                counted = self.include_replacements or assessment.include_replacements
                if counted and mine != value:
                    differences.append("existing components differ")
            elif mine != value:
                differences.append(f"{name}: LCC {mine}, LCA {value}")
        return differences

    @classmethod
    def from_catalogue(
        cls,
        renovations,
        *,
        currency="SEK",
        price_year=None,
        price_indices=None,
        price_growth=None,
        building_type="multi_family",
        cost_model=None,
        **choices,
    ):
        """Collect the estimates and service lives of a loaded RenovationCatalogue.

        Parameters
        ----------
        renovations : epsm_data.RenovationCatalogue
        currency : str, optional
        price_year : int, optional
            Move every estimate to this year's prices, each cost item with the
            index of its own category (material, labour and so on). Without it
            the estimates keep their own price years, and a step that mixes
            years is reported as incomplete.
        price_indices : epsm_data.lifecycle.CostIndices, optional
            Index series per cost centre; Data's bundled series by default.
        price_growth : float or mapping of str to float, optional
            Yearly price change assumed after the last published index year, as
            a fraction, for all categories or per category. Needed only when
            ``price_year`` is later than the series.
        building_type : str, optional
            ``"multi_family"`` or ``"single_family"`` index series.
        cost_model : epsm_data.renovation.CostModel, optional
            Prices every measure whose catalogue estimate is missing or covers
            only part of the work, from quantities and price factors per cost
            centre. A whole catalogue estimate is kept. The model has its own
            price year, so give ``price_year`` as well.
        **choices
            Other ``CostSettings`` fields.
        """
        lives = {
            c.candidate_id: ServiceLife(
                c.service_life_years,
                "epsm_data renovation catalogue service_life_years",
            )
            for c in renovations
            if c.service_life_years is not None
        }
        choices["service_lives"] = {**lives, **choices.get("service_lives", {})}
        estimates = {c.candidate_id: c.cost for c in renovations if c.cost is not None}
        if cost_model is not None:
            for candidate in renovations:
                current = estimates.get(candidate.candidate_id)
                if current is not None and current.coverage == "complete":
                    continue
                try:
                    estimates[candidate.candidate_id] = cost_model.estimate(candidate)
                except (KeyError, ValueError):
                    # The model does not price this measure on its own.
                    continue
        if price_year is not None:
            if price_indices is None:
                try:
                    from epsm_data.lifecycle import load_cost_indices
                except ImportError:
                    raise ValueError(
                        "price_year needs price_indices: the installed epsm_data "
                        "has no cost indices"
                    ) from None
                price_indices = load_cost_indices()
            estimates = {
                key: estimate.at_price_year(
                    price_year,
                    price_indices,
                    building=building_type,
                    growth=price_growth,
                )
                for key, estimate in estimates.items()
            }
        elif price_indices is not None or price_growth is not None:
            raise ValueError("price_indices and price_growth need a price_year")
        return cls(estimates, currency=currency, **choices)


@dataclass(frozen=True)
class OperatingCost:
    """Delivered-energy cost of one row (0 = baseline, n = after stage n).

    ``annual`` and ``annual_by_carrier`` are the yearly cost of the state
    itself. Without stage years ``period`` holds that state for the whole
    period. On a dated pathway ``period``, ``present_value`` and ``yearly``
    follow the states in use each year: the baseline until the first stage and
    each state from its stage year.
    """

    step: int
    state_id: str
    currency: str
    annual_by_carrier: Mapping[str, float]
    annual: float | None
    period: float | None
    lines: tuple[dict, ...] = ()
    requirements: tuple[str, ...] = ()
    present_value: float | None = None
    yearly: tuple[float, ...] | None = None

    @property
    def status(self):
        return "incomplete" if self.requirements else "complete"

    def to_dict(self):
        return {
            "step": self.step,
            "state_id": self.state_id,
            "currency": self.currency,
            "status": self.status,
            "annual": self.annual,
            "period": self.period,
            "present_value": self.present_value,
            "yearly": None if self.yearly is None else list(self.yearly),
            "annual_by_carrier": dict(self.annual_by_carrier),
            "lines": [dict(line) for line in self.lines],
            "requirements": list(self.requirements),
        }


@dataclass(frozen=True)
class StageCost:
    """Cost of one renovation stage, with every priced line and every gap.

    ``year`` is the calendar year of the stage when known and ``offset_years``
    the years from the start of the period to it. ``present_value`` is the
    total discounted from the stage's year to the start of the period.
    ``removal`` is the part of the priced subtotal that pays for taking out
    existing equipment; it is inside the totals and the labour category, and in
    no measure's subtotal.
    """

    step: int
    stage_id: str
    measure_ids: tuple[str, ...]
    currency: str
    lines: tuple[dict, ...]
    by_category: Mapping[str, float]
    by_measure: Mapping[str, float]
    labour_hours: float
    priced_subtotal: float
    total: float | None
    price_years: tuple[int, ...]
    requirements: tuple[str, ...] = ()
    year: int | None = None
    offset_years: float = 0.0
    present_value: float | None = None
    removal: float = 0.0

    def __post_init__(self):
        if self.present_value is None and not self.offset_years:
            object.__setattr__(self, "present_value", self.total)

    @property
    def status(self):
        return "incomplete" if self.requirements else "complete"

    def to_dict(self):
        return {
            "step": self.step,
            "stage_id": self.stage_id,
            "measure_ids": list(self.measure_ids),
            "currency": self.currency,
            "status": self.status,
            "year": self.year,
            "offset_years": self.offset_years,
            "total": self.total,
            "present_value": self.present_value,
            "priced_subtotal": self.priced_subtotal,
            "removal": self.removal,
            "by_category": dict(self.by_category),
            "by_measure": dict(self.by_measure),
            "labour_hours": self.labour_hours,
            "price_years": list(self.price_years),
            "requirements": list(self.requirements),
            "lines": [dict(line) for line in self.lines],
        }


@dataclass(frozen=True)
class ReplacementCost:
    """Measures of one state bought again within the period, and what is left.

    ``lines`` are the purchases by year; a line with ``existing`` replaces a
    component the building already had. ``residual_lines`` give each measure's
    remaining life at the end of the period, valued as the share of its last
    purchase still unused (EN 15459 straight-line residual value), and
    ``residual_value`` is their present value.
    """

    step: int
    currency: str
    lines: tuple[dict, ...]
    total: float | None
    present_value: float | None
    requirements: tuple[str, ...] = ()
    residual_lines: tuple[dict, ...] = ()
    residual_value: float | None = None

    @property
    def status(self):
        return "incomplete" if self.requirements else "complete"

    def to_dict(self):
        return {
            "step": self.step,
            "currency": self.currency,
            "status": self.status,
            "total": self.total,
            "present_value": self.present_value,
            "lines": [dict(line) for line in self.lines],
            "residual_lines": [dict(line) for line in self.residual_lines],
            "residual_value": self.residual_value,
            "requirements": list(self.requirements),
        }


@dataclass(frozen=True)
class RenovationCostResult(TableMethods):
    """Costs of every recorded renovation stage of one building."""

    stages: tuple[StageCost, ...]
    currency: str
    producer: Mapping[str, str] = field(default_factory=dict)
    operating: tuple[OperatingCost, ...] = ()
    discount_rate: float = 0.0
    price_escalation: float = 0.0
    period_years: float | None = None
    replacements: tuple[ReplacementCost, ...] = ()

    def __repr__(self):
        return (
            f"RenovationCostResult(steps={len(self.stages)}, status={self.status!r}, "
            f"currency={self.currency!r}); try .table() or .plot()"
        )

    @property
    def priced_subtotal(self):
        return finite_sum(s.priced_subtotal for s in self.stages) or 0.0

    @property
    def total(self):
        if not self.stages or any(s.total is None for s in self.stages):
            return None
        return finite_sum(s.total for s in self.stages)

    @property
    def status(self):
        parts = (*self.stages, *self.operating, *self.replacements)
        return (
            "complete" if all(p.status == "complete" for p in parts) else "incomplete"
        )

    def investment_so_far(self, step):
        """Stage costs through ``step``; None when any of them is incomplete."""
        totals = [s.total for s in self.stages if s.step <= step]
        return None if None in totals else finite_sum(totals) or 0.0

    def investment_present_value(self, step):
        """Stage costs through ``step``, each discounted from its own year."""
        values = [s.present_value for s in self.stages if s.step <= step]
        return None if None in values else finite_sum(values) or 0.0

    def _repay(self, step, growth, rate):
        """Payback from yearly savings, with later stages as outlays in their year.

        Returns ``(found, years)``; ``found`` is False when the savings are not
        followed year by year and the caller should use the annual saving.
        """
        yearly = self._yearly_savings(step, growth)
        if yearly is None:
            return False, None
        stages = [s for s in self.stages if s.step <= step]
        if any(s.total is None for s in stages):
            return True, None
        if not any(s.offset_years for s in stages):
            return True, repay(self.investment_so_far(step), yearly)
        first, later = 0.0, {}
        for s in stages:
            value = s.total / (1 + rate) ** s.offset_years
            if s.offset_years:
                later[s.offset_years] = later.get(s.offset_years, 0.0) + value
            else:
                first += value
        return True, repay_with_events(first, yearly, later)

    def simple_payback_years(self, step):
        """Undiscounted years until operating savings repay stages 1..``step``.

        The saving is the baseline's annual operating cost minus this state's.
        None when either cost is unknown or the state does not save money. On a
        dated pathway the years are counted from the start of the period, each
        stage is paid in its year, and the savings must repay within the period.

        Examples
        --------
        >>> RenovationCostResult((), "SEK").simple_payback_years(1) is None
        True
        """
        found, payback = self._repay(step, 1.0, 0.0)
        if found:
            return payback
        return payback_years(self.investment_so_far(step), self.annual_saving(step))

    def annual_saving(self, step):
        """Baseline annual operating cost minus this state's; None if unknown."""
        annual = {o.step: o.annual for o in self.operating}
        if annual.get(0) is None or annual.get(step) is None:
            return None
        return annual[0] - annual[step]

    def _yearly_savings(self, step, growth):
        """Yearly savings when costs differ by year, else None.

        ``growth`` is the yearly factor ``(1 + escalation) / (1 + rate)``.
        """
        states = {o.step: o for o in self.operating}
        base, state = states.get(0), states.get(step)
        if (
            base is None
            or state is None
            or (base.yearly is None and state.yearly is None)
            or base.annual is None
            or state.annual is None
        ):
            return None
        shares = list(years(self.period_years))

        def series(o):
            return o.yearly or [o.annual * share for _, share in shares]

        return [
            (b - a) * growth**year
            for (year, _), b, a in zip(shares, series(base), series(state))
        ]

    def global_cost(self, step):
        """Stage costs through ``step`` plus this row's operating present value.

        Step 0 is the baseline's operating present value alone. Each stage is
        discounted from its own year. Counted
        replacements add their present value and subtract the residual value
        of the work still in use at the end of the period. None when an
        investment, the state's operating cost or its replacements are
        incomplete.

        Examples
        --------
        >>> RenovationCostResult((), "SEK").global_cost(0) is None
        True
        """
        investment = 0.0 if step == 0 else self.investment_present_value(step)
        running = {o.step: o.present_value for o in self.operating}.get(step)
        if investment is None or running is None:
            return None
        if self.replacements:
            replaced = {r.step: r for r in self.replacements}.get(step)
            if (
                replaced is None
                or replaced.present_value is None
                or replaced.residual_value is None
            ):
                return None
            running += replaced.present_value - replaced.residual_value
        return investment + running

    def discounted_payback_years(self, step):
        """Years until discounted operating savings repay stages 1..``step``.

        With price trajectories or dated stages, savings are followed year by
        year and must repay within the period; a later stage is an outlay in
        its year, discounted like the savings.
        """
        found, payback = self._repay(
            step,
            (1 + self.price_escalation) / (1 + self.discount_rate),
            self.discount_rate,
        )
        if found:
            return payback
        return discounted_payback(
            self.investment_so_far(step),
            self.annual_saving(step),
            rate=self.discount_rate,
            escalation=self.price_escalation,
        )

    def table(self):
        """One record per row (0 is the baseline) with what global cost is made of.

        ``investment`` is undiscounted; the present values are discounted to
        the start of the period. ``global_cost`` is the investment, energy and
        replacement present values minus the residual value. Unknown values
        are None, and ``requirements`` says what is missing.

        Examples
        --------
        >>> RenovationCostResult((), "SEK").table()
        [{'step': 0, 'year': None, 'status': 'incomplete', 'currency': 'SEK', 'investment': 0.0, 'investment_present_value': 0.0, 'energy_cost_per_year': None, 'energy_present_value': None, 'replacement_present_value': None, 'residual_value': None, 'global_cost': None, 'simple_payback_years': None, 'discounted_payback_years': None, 'requirements': ['Energy for step 0 was not supplied']}]
        """
        running = {o.step: o for o in self.operating}
        replaced = {r.step: r for r in self.replacements}
        stages = {s.step: s for s in self.stages}
        rows = []
        for step in range(len(self.stages) + 1):
            energy, again = running.get(step), replaced.get(step)
            gaps = [g for s in self.stages if s.step <= step for g in s.requirements]
            gaps += (
                [f"Energy for step {step} was not supplied"]
                if energy is None
                else energy.requirements
            )
            gaps += [] if again is None else again.requirements
            rows.append(
                {
                    "step": step,
                    "year": stages[step].year if step else None,
                    "status": "complete"
                    if self.global_cost(step) is not None
                    else "incomplete",
                    "currency": self.currency,
                    "investment": self.investment_so_far(step),
                    "investment_present_value": self.investment_present_value(step),
                    "energy_cost_per_year": None if energy is None else energy.annual,
                    "energy_present_value": None
                    if energy is None
                    else energy.present_value,
                    "replacement_present_value": None
                    if again is None
                    else again.present_value,
                    "residual_value": None if again is None else again.residual_value,
                    "global_cost": self.global_cost(step),
                    "simple_payback_years": self.simple_payback_years(step)
                    if step
                    else None,
                    "discounted_payback_years": self.discounted_payback_years(step)
                    if step
                    else None,
                    "requirements": list(dict.fromkeys(gaps)),
                }
            )
        return rows

    def plot(self, *, ax=None, show=False):
        """Return a Matplotlib figure of global cost per row, split into its parts.

        Each bar stacks the present values of investment, energy and
        replacements; the residual value is drawn below zero, and a marker
        shows the global cost. A row whose global cost is incomplete is
        labelled instead of drawn as if it were complete. Requires the plot
        extra; nothing is saved.
        """
        from .plotting import plot_cost

        return plot_cost(self, ax=ax, show=show)

    def summary(self):
        return {
            "currency": self.currency,
            "status": self.status,
            "total": self.total,
            "priced_subtotal": self.priced_subtotal,
            "step_count": len(self.stages),
            "incomplete_steps": [s.step for s in self.stages if s.status != "complete"],
            "annual_operating_by_step": {o.step: o.annual for o in self.operating},
            "simple_payback_years_by_step": {
                s.step: self.simple_payback_years(s.step) for s in self.stages
            },
            "discount_rate": self.discount_rate,
            "price_escalation": self.price_escalation,
            "stage_year_by_step": {s.step: s.year for s in self.stages},
            "investment_present_value_by_step": {
                s.step: self.investment_present_value(s.step) for s in self.stages
            },
            "global_cost_by_step": {
                o.step: self.global_cost(o.step) for o in self.operating
            },
            "discounted_payback_years_by_step": {
                s.step: self.discounted_payback_years(s.step) for s in self.stages
            },
            "replacement_cost_by_step": {r.step: r.total for r in self.replacements},
            "residual_value_by_step": {
                r.step: r.residual_value for r in self.replacements
            },
        }

    def to_dict(self):
        return {
            **self.summary(),
            "producer": dict(self.producer),
            "stages": [s.to_dict() for s in self.stages],
            "operating": [o.to_dict() for o in self.operating],
            "replacements": [r.to_dict() for r in self.replacements],
        }


def replacement_cost(building, settings, stage_costs, schedule=None):
    """Replacement purchases of every row's priced measures while they are in use.

    A measure is bought again each time its service life ends, counted from
    its stage's year, until the period ends or a later stage removes its work.
    Each measure still in use at the end also gets a residual line: the share
    of its last purchase (the original or the last replacement) whose life runs
    past the period, discounted from the period's end. Work whose life ends
    exactly with the period leaves nothing.
    """
    stages = tuple(building.stages)
    if schedule is None:
        schedule = stage_schedule(stages, settings)
    period = settings.period_years or 0
    original = None
    if settings.existing is not None and settings.period_years is not None:
        baseline = stages[0].before if stages else building.snapshot()
        try:
            original = tuple(baseline.quantities())
        except ValueError:
            original = None
    results = []
    for step in range(len(stages) + 1):
        lines, residual, missing = [], [], []
        if settings.period_years is None:
            missing.append("period_years is needed to count replacements")
        elif settings.existing is not None:
            _existing_purchases(
                original,
                stages[:step],
                settings,
                schedule,
                lines,
                residual,
                missing,
                settings.existing.for_building(building),
            )
        removed_in = {
            row.occurrence_id: removed
            for row, _, _, removed in installations(stages[:step])
        }
        for stage, cost in zip(stages[:step], stage_costs):
            recorded = dict(getattr(stage, "installed_by", ()) or ())
            candidates = {q.measure_id: q.candidate_id for q in stage.quantities}
            installed = schedule.offsets[cost.step]
            for measure_id, amount in cost.by_measure.items():
                own = [
                    removed_in.get(k) for k, m in recorded.items() if m == measure_id
                ]
                gone = bool(own) and None not in own
                until = max(schedule.offsets[r] for r in own) if gone else period
                if until <= installed:
                    continue  # a later stage removed this work in the same year
                life = life_for(
                    settings.service_lives, measure_id, candidates.get(measure_id)
                )
                if life is None:
                    missing.append(f"{measure_id}: service life is missing")
                    continue
                if cost.total is None:
                    missing.append(
                        f"{measure_id}: stage {cost.step} cost is incomplete; "
                        "its replacement cost is unknown"
                    )
                replaced = life.replacement_years(period, installed, until)
                for year in replaced:
                    lines.append(
                        {
                            "measure_id": measure_id,
                            "stage": cost.step,
                            "year": year,
                            "calendar_year": schedule.calendar(year),
                            "cost": amount,
                            "present_value": amount
                            / (1 + settings.discount_rate) ** year,
                            "service_life_years": life.years,
                            "service_life_source": life.source,
                        }
                    )
                if gone:
                    continue  # removed work has no value left at the end
                last = replaced[-1] if replaced else installed
                remaining = max(last + life.years - period, 0.0)
                left = amount * remaining / life.years
                residual.append(
                    {
                        "measure_id": measure_id,
                        "stage": cost.step,
                        "last_purchase_year": last,
                        "remaining_life_years": remaining,
                        "residual": left,
                        "present_value": left / (1 + settings.discount_rate) ** period,
                        "service_life_years": life.years,
                        "service_life_source": life.source,
                    }
                )
        missing = tuple(dict.fromkeys(missing))
        results.append(
            ReplacementCost(
                step,
                settings.currency,
                tuple(lines),
                None if missing else finite_sum(x["cost"] for x in lines) or 0.0,
                None
                if missing
                else finite_sum(x["present_value"] for x in lines) or 0.0,
                missing,
                tuple(residual),
                None
                if missing
                else finite_sum(x["present_value"] for x in residual) or 0.0,
            )
        )
    return tuple(results)


def _existing_purchases(
    rows, stages, settings, schedule, lines, residual, missing, existing
):
    """Add the purchases and residual values of replaced existing components."""
    if rows is None:
        missing.append("Existing components need the baseline material quantities")
        return
    period, rate = settings.period_years, settings.discount_rate
    entries, gaps = existing_replacements(rows, stages, schedule, existing)
    missing.extend(gaps)
    removed = {
        row.occurrence_id
        for stage in stages
        for row in flow_rows(stage.material_flows)[1]
    }
    for row, kind, life, installed, due in entries:
        if not due:
            continue
        price = settings.existing_prices.get(kind)
        if price is None:
            missing.append(f"{kind}: replacement price is missing")
            continue
        quantity = getattr(row, PRICE_BASES[price.unit], None)
        if quantity is None:
            missing.append(f"{kind}: quantity in {price.unit} is unknown")
            continue
        amount = quantity * price.rate
        shared = {
            "component": kind,
            "occurrence_id": row.occurrence_id,
            "existing": True,
            "stage": 0,
            "service_life_years": life.years,
            "service_life_source": life.source,
        }
        for year in due:
            lines.append(
                {
                    **shared,
                    "year": year,
                    "calendar_year": schedule.calendar(year),
                    "installed_year": installed,
                    "cost": amount,
                    "present_value": amount / (1 + rate) ** year,
                    "price_source": price.source,
                }
            )
        if row.occurrence_id in removed:
            continue  # removed work has no value left at the end
        remaining = max(due[-1] + life.years - period, 0.0)
        left = amount * remaining / life.years
        residual.append(
            {
                **shared,
                "last_purchase_year": due[-1],
                "remaining_life_years": remaining,
                "residual": left,
                "present_value": left / (1 + rate) ** period,
            }
        )


def _priced(price, annual_kwh, hourly_kwh, settings):
    """Annual cost and, for a trajectory, each year's cost over the period."""
    if not isinstance(price, FactorTrajectory):
        annual, basis = annual_factor_product(
            price, annual_kwh, hourly_kwh, flat=settings.flat_profile_for_annual_energy
        )
        return annual, None, basis
    total, yearly, basis = period_factor_product(
        price,
        annual_kwh,
        hourly_kwh,
        settings.period_years,
        flat=settings.flat_profile_for_annual_energy,
    )
    return (None if total is None else total / settings.period_years), yearly, basis


def operating_cost(building, settings, energy, schedule=None):
    """Price supplied delivered energy for every state that has it.

    On a dated pathway each row follows the states in use year by year, so the
    states before it need energy too.
    """
    stages = tuple(building.stages)
    if schedule is None:
        schedule = stage_schedule(stages, settings)
    snapshot = building.snapshot()
    states = [stages[0].before if stages else snapshot]
    states.extend(
        stages[i + 1].before if i + 1 < len(stages) else snapshot
        for i in range(len(stages))
    )
    results, priced = [], {}
    for step, supplied in sorted(energy.items()):
        if (
            isinstance(step, bool)
            or not isinstance(step, int)
            or not 0 <= step < len(states)
        ):
            raise ValueError(
                "Energy step must identify baseline 0 or an existing renovation step"
            )
        if not isinstance(supplied, AnnualEnergy):
            raise ValueError(
                "Supply AnnualEnergy records; use AnnualEnergy.for_building"
            )
        if supplied.state_id != states[step].sha256:
            raise ValueError(
                f"Energy for step {step} describes a different building state"
            )
        lines, requirements, by_carrier, yearly_by_carrier = [], [], {}, {}
        for carrier, annual_kwh in supplied.delivered_by_carrier.items():
            price = settings.carrier_prices.get(carrier)
            if price is None:
                requirements.append(f"{carrier}: energy price is missing")
                continue
            annual, yearly, basis = _priced(
                price, annual_kwh, supplied.hourly_by_carrier.get(carrier), settings
            )
            if annual is None:
                requirements.append(f"{carrier}: {basis}")
                continue
            by_carrier[carrier] = annual
            if yearly is not None:
                yearly_by_carrier[carrier] = yearly
            lines.append(
                {
                    "carrier": carrier,
                    "annual_kwh": annual_kwh,
                    "annual_cost": annual,
                    "average_price": annual / annual_kwh if annual_kwh else price.mean,
                    "price_kind": price.kind,
                    "basis": basis,
                    "source": price.source,
                }
            )
        exports_priced = True
        for carrier, annual_kwh in supplied.exported_by_carrier.items():
            if not annual_kwh:
                continue
            price = settings.export_prices.get(carrier)
            revenue, yearly, basis = (
                (None, None, "export price is missing")
                if price is None
                else _priced(
                    price,
                    annual_kwh,
                    supplied.exported_hourly_by_carrier.get(carrier),
                    settings,
                )
            )
            if revenue is None:
                requirements.append(f"{carrier} export: {basis}")
                exports_priced = False
                continue
            key = f"{carrier}_export"
            by_carrier[key] = -revenue
            if yearly is not None:
                yearly_by_carrier[key] = tuple(-v for v in yearly)
            lines.append(
                {
                    "carrier": key,
                    "annual_kwh": annual_kwh,
                    "annual_cost": -revenue,
                    "average_price": revenue / annual_kwh,
                    "price_kind": price.kind,
                    "basis": basis,
                    "source": price.source,
                }
            )
        if settings.period_years is None:
            requirements.append("period_years is needed for a period operating cost")
        complete = exports_priced and all(
            c in by_carrier for c in supplied.delivered_by_carrier
        )
        annual = finite_sum(by_carrier.values()) if complete else None
        shares = [share for _, share in years(settings.period_years or 0)]
        yearly = None
        if annual is not None and yearly_by_carrier:
            yearly = tuple(
                math.fsum(
                    yearly_by_carrier[c][i] if c in yearly_by_carrier else a * share
                    for c, a in by_carrier.items()
                )
                for i, share in enumerate(shares)
            )
        priced[step] = (supplied, by_carrier, annual, yearly, lines, requirements)
    growth = (1 + settings.price_escalation) / (1 + settings.discount_rate)
    for step, (supplied, by_carrier, annual, yearly, lines, requirements) in sorted(
        priced.items()
    ):
        requirements = list(requirements)
        period = present = None
        if settings.period_years is not None and schedule.simple(step):
            if annual is not None and yearly is None:
                period = annual * settings.period_years
                present = present_value(
                    annual,
                    settings.period_years,
                    rate=settings.discount_rate,
                    escalation=settings.price_escalation,
                )
        elif settings.period_years is not None:
            shares = [share for _, share in years(settings.period_years)]
            total = [0.0] * len(shares)
            for state, begin, end in schedule.spans(step):
                if state not in priced:
                    name = "the baseline" if state == 0 else f"step {state}"
                    requirements.append(
                        f"Energy for {name} is required: it is in use for "
                        f"{end - begin:g} years of the period"
                    )
                    continue
                _, _, state_annual, state_yearly, _, state_gaps = priced[state]
                if state != step:
                    requirements.extend(state_gaps)
                if state_annual is None:
                    continue
                for i, share in enumerate(shares):
                    used = max(
                        0.0, min(i + 1, end, settings.period_years) - max(i, begin)
                    )
                    if used:
                        value = (
                            state_yearly[i] / share if state_yearly else state_annual
                        )
                        total[i] += value * used
            yearly = None if requirements else tuple(total)
            if requirements:
                annual = None
        if yearly is not None:
            period = math.fsum(yearly)
            present = math.fsum(v * growth**year for year, v in enumerate(yearly, 1))
        results.append(
            OperatingCost(
                step,
                supplied.state_id,
                settings.currency,
                MappingProxyType(by_carrier),
                annual,
                period,
                tuple(lines),
                tuple(dict.fromkeys(requirements)),
                present,
                yearly,
            )
        )
    return tuple(results)


def assess_renovation_cost(
    building: Building,
    settings: CostSettings,
    *,
    energy: Mapping[int, AnnualEnergy] | None = None,
) -> RenovationCostResult:
    """Price every renovation stage recorded on a Core building, and supplied energy use.

    Parameters
    ----------
    building : epsm_core.Building
        The renovated building; its stages carry the measures' quantity drivers.
    settings : CostSettings
        Cost estimates by candidate ID and energy prices by carrier.
    energy : mapping of int to AnnualEnergy, optional
        Delivered energy per state, as for ``assess_renovation``: 0 is the
        baseline and n the state after stage n. Hourly values are weighted by
        hourly prices; present values use the settings' discount rate.

    Returns
    -------
    RenovationCostResult
        Per-stage lines, category and measure subtotals, labour hours, gaps, and
        the operating cost of each state with supplied energy.

    Examples
    --------
    >>> from epsm_core import Building
    >>> result = assess_renovation_cost(Building(preset="illustrative-reference"),
    ...                                 CostSettings({}))
    >>> result.stages
    ()
    """
    if not isinstance(building, Building):
        raise ValueError("building must be an epsm_core Building")
    if not isinstance(settings, CostSettings):
        raise ValueError("settings must be CostSettings")
    schedule = stage_schedule(building.stages, settings)
    stages = []
    for step, stage in enumerate(building.stages, 1):
        lines, requirements, years = [], [], set()
        quantified = {q.measure_id: q for q in stage.quantities}
        for measure_id in stage.measure_ids:
            if measure_id not in quantified:
                requirements.append(
                    f"{measure_id}: not a catalogue measure; no quantities to price"
                )
        for quantities in stage.quantities:
            estimate = settings.estimates.get(quantities.candidate_id)
            kind = MEASURE_TYPES.get(quantities.measure_type)
            if estimate is None and kind is not None and kind.priced_with_host:
                continue  # e.g. sealing: its work is inside the host measure's rates
            if estimate is None:
                requirements.append(
                    f"{quantities.measure_id}: no cost estimate for {quantities.candidate_id}"
                )
                continue
            years.add(estimate.price_year)
            if estimate.coverage == "partial":
                requirements.append(
                    f"{quantities.measure_id}: unpriced scope: "
                    + ", ".join(estimate.missing_scope)
                )
            drivers = dict(quantities.drivers)
            for item in estimate.items:
                amount = drivers.get(item.driver)
                if amount is None:
                    requirements.append(
                        f"{quantities.measure_id}: quantity driver {item.driver} is missing"
                    )
                    continue
                value = amount * item.rate
                if not math.isfinite(value):
                    requirements.append(f"{quantities.measure_id}: cost must be finite")
                    continue
                lines.append(
                    {
                        "measure_id": quantities.measure_id,
                        "candidate_id": quantities.candidate_id,
                        "measure_type": quantities.measure_type,
                        "category": item.category,
                        "description": item.description,
                        "driver": item.driver,
                        "quantity": amount,
                        "rate": item.rate,
                        "cost": value,
                        "labour_hours": None
                        if item.labour_hours is None
                        else item.labour_hours * amount,
                        "price_year": estimate.price_year,
                        "source": item.source,
                    }
                )
        removal = 0.0
        if settings.removal_prices:
            from .assessment import flow_rows

            for row in flow_rows(stage.material_flows)[1]:
                price = settings.removal_prices.get(row.material_id)
                if price is None:
                    continue
                amount = getattr(row, PRICE_BASES[price.unit], None)
                if amount is None:
                    requirements.append(
                        f"{row.material_id}: quantity in {price.unit} is unknown; "
                        "its removal cannot be priced"
                    )
                    continue
                removal += amount * price.rate
                lines.append(
                    {
                        "measure_id": None,
                        "candidate_id": None,
                        "measure_type": None,
                        "category": "labour",
                        "description": f"Remove {row.material_id}",
                        "driver": None,
                        "quantity": amount,
                        "rate": price.rate,
                        "cost": amount * price.rate,
                        "labour_hours": None,
                        "price_year": None,
                        "source": price.source,
                        "removal": True,
                        "occurrence_id": row.occurrence_id,
                    }
                )
        if len(years) > 1:
            requirements.append(
                "Estimates use different price years; choose one with "
                "CostSettings.from_catalogue(..., price_year=)"
            )
        by_category = {
            c: finite_sum(line["cost"] for line in lines if line["category"] == c)
            or 0.0
            for c in CATEGORIES
        }
        by_measure = {}
        for line in lines:
            if line["measure_id"] is None:
                continue  # removal work belongs to the stage, not to one measure
            by_measure[line["measure_id"]] = (
                by_measure.get(line["measure_id"], 0.0) + line["cost"]
            )
        subtotal = finite_sum(line["cost"] for line in lines) or 0.0
        requirements = tuple(dict.fromkeys(requirements))
        stages.append(
            StageCost(
                step,
                stage.stage_id,
                stage.measure_ids,
                settings.currency,
                tuple(lines),
                MappingProxyType(by_category),
                MappingProxyType(by_measure),
                finite_sum(
                    line["labour_hours"]
                    for line in lines
                    if line["labour_hours"] is not None
                )
                or 0.0,
                subtotal,
                None if requirements else subtotal,
                tuple(sorted(years)),
                requirements,
                schedule.year(step),
                schedule.offsets[step],
                None
                if requirements
                else subtotal / (1 + settings.discount_rate) ** schedule.offsets[step],
                removal,
            )
        )
    from ._version import __version__

    return RenovationCostResult(
        tuple(stages),
        settings.currency,
        {"epsm_lca": __version__, "method": "catalogue-unit-rates/1"},
        operating_cost(building, settings, energy or {}, schedule),
        settings.discount_rate,
        settings.price_escalation,
        settings.period_years,
        replacement_cost(building, settings, stages, schedule)
        if settings.include_replacements
        else (),
    )
