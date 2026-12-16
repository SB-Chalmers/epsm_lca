# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Assessment choices and sourced factors; no implicit factor lookup."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from epsm_core import Building
from epsm_data import Catalogue, EnvironmentalFactor

from ._pathway import calendar_year, calendar_years
from ._validation import number, text
from .existing import ExistingComponents
from .profiles import FactorProfile, FactorTrajectory, factor_from_dict
from .replacement import ServiceLife

MATERIAL_MODULES = ("A1A3", "A4", "A5", "C1", "C2", "C3", "C4")
#: Module D, loads and benefits beyond the system boundary (EN 15978). It is opt-in
#: and reported on its own, never added to the A to C totals.
CREDIT_MODULES = ("D",)
SUPPORTED_MODULES = (*MATERIAL_MODULES, "A5.1", *CREDIT_MODULES)
ENERGY_BOUNDARY = "space_heating_and_fans"


@dataclass(frozen=True)
class AssessmentSettings:
    """Explicit boundary, period and sourced factors; no implicit factor lookup.

    ``baseline='retained'`` assesses interventions only; ``include`` also counts
    the original inventory. Material factor keys are material IDs then modules.
    Carrier factors are in kgCO2e/kWh for B6. Sources remain in saved settings.

    Parameters
    ----------
    period_years : float
        Positive years, identical for each compared building state.
    energy_boundary : str, optional
        Covered uses; space heating and ventilation fans by default.
    baseline : {'retained', 'include'}, optional
        Retain existing materials or also count original construction once.
    material_modules : tuple of str, optional
        A1A3 production, A4 transport, A5 installation and C1--C4 removal,
        transport, treatment and disposal. All seven by default. Add ``"D"``
        to report reuse and recycling credits of removed materials (module D)
        on their own; they never enter the A to C totals.
    material_factors, carrier_factors : mapping, optional
        Sourced Data factors by material/module or energy carrier. A carrier
        factor is a constant B6 ``EnvironmentalFactor``, a ``FactorProfile``
        in kgCO2e/kWh (constant, weekday/weekend, monthly or hourly), or a
        ``FactorTrajectory`` with one such profile per year of the period.
    flat_profile_for_annual_energy : bool, optional
        When a carrier factor varies but only annual energy is supplied, use the
        profile's time average (flat demand) instead of reporting a missing input.
        False by default; each use is labelled in the contributions.
    include_energy : bool, optional
        False counts materials only. Excluded energy remains None.
    include_replacements : bool, optional
        Count B4 replacement of renovation work whose service life ends within
        the period. False by default.
    payback_with_replacements : bool, optional
        Count B4 in carbon payback: each replacement is carbon spent in its
        year, so payback is the time from which the energy savings have covered
        the renovation and every replacement so far. This is the same basis as
        global cost in ``assess_renovation_cost``. Left out, it follows
        ``include_replacements``: when replacements are counted in the total,
        payback counts them too. False keeps payback on the initial renovation
        carbon only. True needs ``include_replacements``.
    service_lives : mapping of str to ServiceLife, optional
        Sourced service lives by catalogue candidate ID or measure ID.
    existing : ExistingComponents, optional
        Service lives and ages of the components the building already has.
        With ``include_replacements``, they are then replaced within the
        period too (B4), until a renovation step removes them. Needs
        ``start_year``. None by default, which leaves them out.
    start_year : int, optional
        Calendar year of the first year of the period, for example 2027 for
        the period 2027--2076. Needed to place dated renovation steps; without
        it the period starts in the first step's year.
    stage_years : tuple of int, optional
        Calendar year of each renovation step, in step order. Overrides the
        years Core records on the steps, so the same simulated states can be
        assessed with another timing. A step in year ``Y`` is done at the
        start of ``Y``: its carbon is spent then, the state it reaches is in
        use from ``Y`` on, and its replacements are counted from ``Y``.
    reference_area_m2 : float, optional
        Positive floor area for per-m² results, with ``reference_area_basis``
        naming what it is (for example Atemp or conditioned floor area).

    Notes
    -----
    Mappings are copied and made read-only; no I/O is performed.

    Examples
    --------
    >>> settings = AssessmentSettings(30, include_energy=False)
    >>> settings.baseline
    'retained'
    >>> AssessmentSettings.from_dict(settings.to_dict()) == settings
    True
    """

    period_years: float
    energy_boundary: str = ENERGY_BOUNDARY
    baseline: str = "retained"
    material_modules: tuple[str, ...] = MATERIAL_MODULES
    material_factors: Mapping[str, Mapping[str, EnvironmentalFactor]] = field(
        default_factory=dict
    )
    carrier_factors: Mapping[
        str, EnvironmentalFactor | FactorProfile | FactorTrajectory
    ] = field(default_factory=dict)
    include_energy: bool = True
    flat_profile_for_annual_energy: bool = False
    reference_area_m2: float | None = None
    reference_area_basis: str | None = None
    include_replacements: bool = False
    service_lives: Mapping[str, ServiceLife] = field(default_factory=dict)
    payback_with_replacements: bool | None = None
    start_year: int | None = None
    stage_years: tuple[int, ...] = ()
    existing: ExistingComponents | None = None

    def __post_init__(self) -> None:
        if self.existing is not None:
            if not isinstance(self.existing, ExistingComponents):
                raise ValueError("existing must be ExistingComponents")
            if not self.include_replacements:
                raise ValueError("existing components need include_replacements=True")
        calendar_year(self.start_year, "start_year")
        object.__setattr__(
            self, "stage_years", calendar_years(self.stage_years, "stage_years")
        )
        if self.payback_with_replacements is None and isinstance(
            self.include_replacements, bool
        ):
            object.__setattr__(
                self, "payback_with_replacements", self.include_replacements
            )
        for name in ("include_replacements", "payback_with_replacements"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be True or False")
        if self.payback_with_replacements and not self.include_replacements:
            raise ValueError(
                "payback_with_replacements needs include_replacements=True"
            )
        if not isinstance(self.service_lives, Mapping) or any(
            not isinstance(life, ServiceLife) for life in self.service_lives.values()
        ):
            raise ValueError("service_lives must map IDs to ServiceLife records")
        object.__setattr__(
            self, "service_lives", MappingProxyType(dict(self.service_lives))
        )
        period = number(self.period_years, "period_years")
        if period <= 0:
            raise ValueError("period_years must be finite and positive")
        if (self.reference_area_m2 is None) != (self.reference_area_basis is None):
            raise ValueError("Supply reference_area_m2 together with its basis")
        if self.reference_area_m2 is not None:
            if number(self.reference_area_m2, "reference_area_m2") <= 0:
                raise ValueError("reference_area_m2 must be finite and positive")
            text(self.reference_area_basis, "reference_area_basis")
            object.__setattr__(self, "reference_area_m2", float(self.reference_area_m2))
        text(self.energy_boundary, "energy_boundary")
        if not isinstance(self.baseline, str) or self.baseline not in {
            "retained",
            "include",
        }:
            raise ValueError(
                "Supply an energy boundary and baseline='retained' or 'include'"
            )
        if not isinstance(self.include_energy, bool):
            raise ValueError("include_energy must be True or False")
        if not isinstance(self.material_modules, (tuple, list)):
            raise ValueError("material_modules must be a sequence of module names")
        modules = tuple(self.material_modules)
        if not modules or any(m not in SUPPORTED_MODULES for m in modules):
            raise ValueError(
                "Select material modules from A1A3, A4, A5, A5.1, C1, C2, C3, C4, D"
            )
        if len(set(modules)) != len(modules):
            raise ValueError("Material modules must be unique")
        if "A5" in modules and "A5.1" in modules:
            raise ValueError("Select A5 or its waste-only part A5.1, not both")
        if not isinstance(self.material_factors, Mapping) or not isinstance(
            self.carrier_factors, Mapping
        ):
            raise ValueError("Factor collections must be mappings")
        materials = {}
        for identity, factors in self.material_factors.items():
            text(identity, "material identity")
            if not isinstance(factors, Mapping):
                raise ValueError(
                    f"{identity}: factors must map module names to factors"
                )
            for module, factor in factors.items():
                if (
                    not isinstance(factor, EnvironmentalFactor)
                    or module not in SUPPORTED_MODULES
                    or module != factor.module
                    or factor.unit == "kWh"
                ):
                    raise ValueError(
                        "Material factor module/basis does not match its mapping"
                    )
            materials[identity] = MappingProxyType(dict(factors))
        carriers = dict(self.carrier_factors)
        for carrier, factor in carriers.items():
            text(carrier, "energy carrier")
            if isinstance(factor, (FactorProfile, FactorTrajectory)):
                if factor.unit != "kgCO2e/kWh":
                    raise ValueError("Operational factor profiles are in kgCO2e/kWh")
                if isinstance(factor, FactorTrajectory) and not factor.covers(period):
                    raise ValueError(
                        f"{carrier}: the factor trajectory must cover {period:g} years"
                    )
            elif (
                not isinstance(factor, EnvironmentalFactor)
                or factor.module != "B6"
                or factor.unit != "kWh"
            ):
                raise ValueError("Operational factors require module B6 and unit kWh")
        if not isinstance(self.flat_profile_for_annual_energy, bool):
            raise ValueError("flat_profile_for_annual_energy must be True or False")
        object.__setattr__(self, "period_years", period)
        object.__setattr__(self, "material_modules", modules)
        object.__setattr__(self, "material_factors", MappingProxyType(materials))
        object.__setattr__(self, "carrier_factors", MappingProxyType(carriers))

    def __deepcopy__(self, memo):
        return self  # Nested mappings and Data factors are immutable.

    @classmethod
    def from_building(
        cls,
        building: Building,
        *,
        period_years: float,
        catalogue: Catalogue | None = None,
        production: str = "conservative",
        renovations=None,
        end_of_life=None,
        **choices,
    ) -> AssessmentSettings:
        """Use sourced carbon factors supplied by Data for this renovation path.

        Parameters
        ----------
        building : epsm_core.Building
            Current building with its recorded renovation steps.
        period_years : float
            Common assessment period.
        catalogue : epsm_data.Catalogue, optional
            An explicitly loaded catalogue, needed for Boverket whole-window
            resources and their area conversion, or source-ID-only references.
            Attached external references also work without a catalogue.
            Nothing is loaded automatically.
        production : {'conservative', 'typical'}, optional
            Which Boverket production column to select; conservative by default.
        renovations : epsm_data.RenovationCatalogue, optional
            Loaded renovation catalogue whose product records are needed for
            installations such as ductwork and glazing units. Its candidates'
            service lives are also supplied for the measures on the building.
        end_of_life : epsm_data.lifecycle.EndOfLifeFactors or False, optional
            End-of-life factors (modules C1 to C4) for materials with a
            Boverket record, which has none. By default Data's bundled
            factors are used where the installed Data has them; pass your own
            table, or False for none.
        **choices
            Other settings, including explicit material-factor overrides. Unless
            a reference area is given, Core's conditioned floor area is used
            when the building has geometry.

        Returns
        -------
        AssessmentSettings
            Known factors with sources; absent factors stay absent.

        Notes
        -----
        Boverket's A5.1 is installation waste, not the whole A5 stage. It is
        retained as A5.1 evidence and is not silently used as complete A5.
        External declarations retain their stated method and unit. Undeclared
        modules remain missing; A5 does not silently supply its A5.1 part.

        Examples
        --------
        Use the explicitly loaded catalogue's existing climate records.

        >>> from epsm_data import Catalogue
        >>> from epsm_core import Building
        >>> catalogue = Catalogue.load()
        >>> constructions = catalogue.for_year('multi_family', 1960, state='existing').construction_set
        >>> building = Building(preset="illustrative-reference", construction_set=constructions)
        >>> settings = AssessmentSettings.from_building(building, period_years=30, catalogue=catalogue)
        >>> len(settings.material_factors) > 0
        True
        """
        from .boverket import building_factors

        factors = building_factors(
            building,
            catalogue=catalogue,
            production=production,
            renovations=renovations,
            end_of_life=end_of_life,
        )
        choices.setdefault(
            "material_modules", ("A1A3", "A4", "A5.1", "C1", "C2", "C3", "C4")
        )
        for identity, overrides in choices.pop("material_factors", {}).items():
            factors.setdefault(identity, {}).update(overrides)
        if renovations is not None:
            lives = {}
            for stage in building.stages:
                for quantities in stage.quantities:
                    years = renovations.get(quantities.candidate_id).service_life_years
                    if years is not None:
                        lives[quantities.candidate_id] = ServiceLife(
                            years,
                            "epsm_data renovation catalogue service_life_years",
                        )
            choices["service_lives"] = {**lives, **choices.get("service_lives", {})}
        if "reference_area_m2" not in choices and building.geometry is not None:
            choices["reference_area_m2"] = building.geometry.conditioned_floor_area_m2
            choices["reference_area_basis"] = "conditioned floor area (epsm_core)"
        return cls(period_years=period_years, material_factors=factors, **choices)

    def cost_basis(self) -> dict:
        """Period, replacements and service lives for ``CostSettings``.

        Pass the result to ``CostSettings`` or ``CostSettings.from_catalogue``
        so that LCA and LCC count the same period and the same replacements.

        Examples
        --------
        >>> AssessmentSettings(30, include_energy=False).cost_basis()["period_years"]
        30.0
        """
        return {
            "period_years": self.period_years,
            "include_replacements": self.include_replacements,
            "service_lives": dict(self.service_lives),
            "start_year": self.start_year,
            "stage_years": self.stage_years,
            "existing": self.existing,
        }

    def summary(self) -> dict:
        """Return bounded assessment choices and factor counts without I/O."""
        return {
            "period_years": self.period_years,
            "energy_boundary": self.energy_boundary,
            "baseline": self.baseline,
            "material_modules": self.material_modules,
            "include_energy": self.include_energy,
            "material_factor_count": sum(
                len(factors) for factors in self.material_factors.values()
            ),
            "carrier_factor_count": len(self.carrier_factors),
            "reference_area_m2": self.reference_area_m2,
            "reference_area_basis": self.reference_area_basis,
            "include_replacements": self.include_replacements,
            "payback_with_replacements": self.payback_with_replacements,
            "service_life_count": len(self.service_lives),
            "start_year": self.start_year,
            "stage_years": self.stage_years,
            "existing_components": self.existing is not None,
        }

    def __repr__(self) -> str:
        summary = self.summary()
        return (
            f"AssessmentSettings(years={self.period_years:g}, baseline={self.baseline!r}, "
            f"energy={self.include_energy}, "
            f"material_factors={summary['material_factor_count']}, "
            f"carrier_factors={summary['carrier_factor_count']})"
        )

    def to_dict(self) -> dict:
        return {
            "format": "epsm-lca-settings/2",
            "period_years": self.period_years,
            "energy_boundary": self.energy_boundary,
            "baseline": self.baseline,
            "material_modules": self.material_modules,
            "include_energy": self.include_energy,
            "material_factors": {
                key: {module: factor.to_dict() for module, factor in factors.items()}
                for key, factors in self.material_factors.items()
            },
            "carrier_factors": {
                key: factor.to_dict() for key, factor in self.carrier_factors.items()
            },
            "flat_profile_for_annual_energy": self.flat_profile_for_annual_energy,
            "reference_area_m2": self.reference_area_m2,
            "reference_area_basis": self.reference_area_basis,
            "include_replacements": self.include_replacements,
            "payback_with_replacements": self.payback_with_replacements,
            "service_lives": {
                key: life.to_dict() for key, life in self.service_lives.items()
            },
            "start_year": self.start_year,
            "stage_years": list(self.stage_years),
            "existing": None if self.existing is None else self.existing.to_dict(),
        }

    @classmethod
    def from_dict(cls, value: Mapping) -> AssessmentSettings:
        """Load saved settings and validate their factor records.

        Format 1 settings, which saved EPSM buildings and studies still hold,
        load without a reference area. Unversioned settings must record every
        assessment choice.
        """
        if not isinstance(value, Mapping):
            raise ValueError("Assessment settings must be a mapping")
        data = dict(value)
        if "format" not in data and any(
            name not in data
            for name in (
                "period_years",
                "energy_boundary",
                "baseline",
                "material_modules",
            )
        ):
            raise ValueError(
                "Old settings lack recorded assessment choices; supply them explicitly"
            )
        saved_format = data.pop("format", "epsm-lca-settings/1")
        if saved_format not in {"epsm-lca-settings/1", "epsm-lca-settings/2"}:
            raise ValueError("Unsupported assessment settings format")
        if saved_format == "epsm-lca-settings/1" and any(
            name in data
            for name in (
                "reference_area_m2",
                "reference_area_basis",
                "include_replacements",
                "payback_with_replacements",
                "service_lives",
                "start_year",
                "stage_years",
                "existing",
            )
        ):
            raise ValueError("Format 1 settings have no reference area or replacements")
        if not isinstance(data.get("material_factors", {}), Mapping) or not isinstance(
            data.get("carrier_factors", {}), Mapping
        ):
            raise ValueError("Saved factor collections must be mappings")
        if any(
            not isinstance(factors, Mapping)
            for factors in data.get("material_factors", {}).values()
        ):
            raise ValueError("Saved material factors must map modules to factors")
        try:
            data["material_factors"] = {
                key: {
                    module: EnvironmentalFactor(**factor)
                    for module, factor in factors.items()
                }
                for key, factors in data.get("material_factors", {}).items()
            }
            if not isinstance(data.get("service_lives", {}), Mapping):
                raise ValueError("Saved service lives must be a mapping")
            data["service_lives"] = {
                key: ServiceLife(**life)
                for key, life in data.get("service_lives", {}).items()
            }
            if data.get("existing") is not None:
                data["existing"] = ExistingComponents.from_dict(data["existing"])
            data["carrier_factors"] = {
                key: factor_from_dict(factor)
                if "kind" in factor
                else EnvironmentalFactor(**factor)
                for key, factor in data.get("carrier_factors", {}).items()
            }
            return cls(**data)
        except (TypeError, AttributeError) as error:
            raise ValueError(f"Invalid assessment settings: {error}") from error
