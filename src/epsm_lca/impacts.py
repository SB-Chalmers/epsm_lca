# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""EN 15804+A2 indicators beyond climate, on the same steps as the climate result.

Each indicator is assessed exactly like climate impact: the same quantities, steps,
period, modules and replacements, with that indicator's factors in place of the
climate ones. Factors come from EPD values saved on this machine (see
``epsm_data.sources.epd``) or are passed in. Boverket's database and the energy
carrier factors give climate values only, so a material or carrier without a value
for an indicator is reported as missing, never counted as zero.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from types import MappingProxyType

from epsm_core import Building
from epsm_data import Catalogue, EnvironmentalFactor

from ._tables import TableMethods
from .boverket import _external_reference
from .renovation import assess_renovation
from .renovation_result import RenovationResult
from .settings import AssessmentSettings

#: Indicators assessed when none are named: the EN 15804+A2 core indicators other
#: than climate, and total primary energy use. Climate is ``assess_renovation``.
DEFAULT_INDICATORS = (
    "ODP",
    "AP",
    "EP-freshwater",
    "EP-marine",
    "EP-terrestrial",
    "POCP",
    "ADPE",
    "ADPF",
    "WDP",
    "PERT",
    "PENRT",
)


def _epd():
    try:
        from epsm_data.sources import epd
    except ImportError:  # pragma: no cover - Data always ships sources.epd
        epd = None
    if epd is None or not hasattr(epd, "INDICATORS"):
        raise ValueError(
            "This epsm_data release keeps climate values only; "
            "EN 15804 indicators need a newer epsm_data"
        )
    return epd


def indicator_unit(indicator: str) -> str:
    """The unit of an EN 15804 indicator per declared unit, such as ``mol H+ eq``.

    Examples
    --------
    >>> indicator_unit("PENRT")
    'MJ'
    """
    known = _epd().INDICATORS
    if indicator not in known:
        raise ValueError(
            f"Unknown EN 15804 indicator {indicator!r}; known codes are {sorted(known)}"
        )
    return known[indicator]["unit"]


def material_indicator_factors(
    building: Building,
    indicator: str,
    *,
    catalogue: Catalogue | None = None,
    directory=None,
) -> dict[str, dict[str, EnvironmentalFactor]]:
    """Factors of one indicator for every material whose EPD values are saved.

    The rows are the same as :func:`epsm_lca.boverket.building_factors`: the
    building now and both sides of every renovation step. A material counts only
    when it uses an external reference (EPD) and that EPD's saved values hold the
    indicator. Boverket materials have no such values and are left out, so they
    show as missing in the assessment.

    Parameters
    ----------
    building : epsm_core.Building
        The building with its renovation history.
    indicator : str
        A code from ``epsm_data.sources.epd.INDICATORS``, for example ``"AP"``.
    catalogue : epsm_data.Catalogue, optional
        Loaded catalogue for references named only by identifier.
    directory : path, optional
        Folder of saved EPD values; Data's EPD folder by default.

    Returns
    -------
    dict
        ``{material_id: {module: EnvironmentalFactor}}``. Each value is in the
        indicator's unit per the factor's quantity unit.
    """
    unit = indicator_unit(indicator)
    epd = _epd()
    if not isinstance(building, Building):
        raise ValueError("building must be an epsm_core Building")
    if catalogue is not None and not isinstance(catalogue, Catalogue):
        raise ValueError("catalogue must be an explicitly loaded epsm_data Catalogue")
    rows = list(building.quantities())
    for stage in building.stages:
        rows.extend(stage.before.quantities())
        rows.extend(stage.after.quantities())
    factors = {}
    for row in rows:
        reference = _external_reference(row.material, dict(row.factor_refs), catalogue)
        if reference is None:
            continue
        saved = epd.load_resolved_indicators(reference.identifier, directory) or {}
        values = {
            module: value
            for module, value in saved.get(indicator, {}).items()
            if value is not None
        }
        if not values:
            continue
        source = (
            f"{reference.identifier} | EN 15804 {indicator} ({unit}) | {reference.url}"
        )
        if reference.proxy_for is not None:
            source += f" | proxy for: {reference.proxy_for}"
        found = {
            module: EnvironmentalFactor(value, reference.unit, module, source)
            for module, value in values.items()
        }
        if "A5.1" not in found and "A5" in found:
            # As for climate: a declared A5 has no separate waste share, so all
            # of it is counted, which is never less.
            whole = found["A5"]
            found["A5.1"] = EnvironmentalFactor(
                whole.value, whole.unit, "A5.1", f"{source}; whole A5 counted as A5.1"
            )
        if row.material_id in factors and factors[row.material_id] != found:
            raise ValueError(
                f"{row.material_id}: conflicting {indicator} values along the renovation path"
            )
        factors[row.material_id] = found
    return factors


_COLUMNS = (
    ("material", "material_kgco2e"),
    ("material_so_far", "material_so_far_kgco2e"),
    ("replacement", "replacement_kgco2e"),
    ("energy", "energy_kgco2e"),
    ("total", "total_kgco2e"),
    ("savings", "savings_kgco2e"),
)


class IndicatorResult(TableMethods):
    """One renovation result per EN 15804 indicator, on the same steps.

    Each indicator's :class:`~epsm_lca.RenovationResult` keeps the field names of
    the climate result (``material_kgco2e`` and so on), but its values are in the
    indicator's unit; :meth:`table` gives them under neutral names with the unit.
    """

    def __init__(self, results: Mapping[str, RenovationResult]):
        checked = {}
        for code, result in results.items():
            indicator_unit(code)
            if not isinstance(result, RenovationResult):
                raise ValueError(f"{code}: result must be a RenovationResult")
            checked[code] = result
        if not checked:
            raise ValueError("An indicator result needs at least one indicator")
        self._results = MappingProxyType(checked)

    @property
    def indicators(self) -> tuple[str, ...]:
        """The indicator codes, in the order they were assessed."""
        return tuple(self._results)

    @property
    def complete(self) -> bool:
        """True when every indicator is complete for every step."""
        return all(result.complete for result in self._results.values())

    def result(self, indicator: str) -> RenovationResult:
        """The full renovation result of one indicator."""
        if indicator not in self._results:
            raise KeyError(
                f"{indicator!r} was not assessed; try one of {self.indicators}"
            )
        return self._results[indicator]

    def table(self) -> list[dict]:
        """One row per indicator and step, with its unit and what is missing.

        ``missing`` counts the step's unresolved inputs, such as materials whose
        source has no value for the indicator; :meth:`result` lists them.
        """
        rows = []
        for code, result in self._results.items():
            unit = indicator_unit(code)
            for row in (result.baseline, *result.stages):
                data = row.to_dict()
                rows.append(
                    {
                        "indicator": code,
                        "unit": unit,
                        "step": data["step"],
                        "measure_ids": data["measure_ids"],
                        **{name: data.get(field) for name, field in _COLUMNS},
                        "status": data["status"],
                        "missing": len(data["requirements"]),
                    }
                )
        return rows

    def coverage(self) -> list[dict]:
        """Factor coverage per indicator and step (see ``RenovationResult.coverage``)."""
        return [
            {"indicator": code, **record}
            for code, result in self._results.items()
            for record in result.coverage()
        ]

    def to_dict(self) -> dict:
        """Return a JSON-compatible mapping of every indicator's result."""
        return {"indicators": {code: r.to_dict() for code, r in self._results.items()}}

    @classmethod
    def from_dict(cls, value: Mapping) -> IndicatorResult:
        """Rebuild a result from :meth:`to_dict` output."""
        return cls(
            {
                code: RenovationResult.from_dict(saved)
                for code, saved in value["indicators"].items()
            }
        )

    def __eq__(self, other):
        if not isinstance(other, IndicatorResult):
            return NotImplemented
        return json.dumps(self.to_dict(), sort_keys=True) == json.dumps(
            other.to_dict(), sort_keys=True
        )

    __hash__ = None

    def __repr__(self) -> str:
        done = sum(result.complete for result in self._results.values())
        return (
            f"IndicatorResult({len(self._results)} indicators, {done} complete; "
            "try .table() or .result('AP'))"
        )


def assess_indicators(
    building: Building,
    settings: AssessmentSettings,
    indicators=None,
    *,
    factors: Mapping[str, Mapping[str, Mapping[str, EnvironmentalFactor]]]
    | None = None,
    carrier_factors: Mapping[str, Mapping[str, EnvironmentalFactor]] | None = None,
    energy=None,
    catalogue: Catalogue | None = None,
    directory=None,
) -> IndicatorResult:
    """Assess EN 15804+A2 indicators beyond climate for the baseline and every step.

    Parameters
    ----------
    building : epsm_core.Building
        The final building, with Core's recorded renovation history.
    settings : AssessmentSettings
        The climate settings: period, modules, baseline, replacements and energy.
        Their climate factors are replaced by each indicator's own.
    indicators : iterable of str, optional
        Codes from ``epsm_data.sources.epd.INDICATORS``; :data:`DEFAULT_INDICATORS`
        when not given.
    factors : mapping, optional
        ``{indicator: {material_id: {module: EnvironmentalFactor}}}``. An indicator
        given here uses exactly these factors; the others are read from saved EPD
        values with :func:`material_indicator_factors`.
    carrier_factors : mapping, optional
        ``{indicator: {carrier: EnvironmentalFactor}}`` for B6. Without them an
        indicator's energy use is reported as missing whenever
        ``settings.include_energy`` is on; turn it off to assess materials only.
    energy : mapping of int to AnnualEnergy, optional
        As for :func:`epsm_lca.assess_renovation`.
    catalogue, directory : optional
        Passed to :func:`material_indicator_factors`.

    Returns
    -------
    IndicatorResult
        One renovation result per indicator.

    Examples
    --------
    >>> from epsm_core import Building
    >>> building = Building(preset="illustrative-reference")
    >>> settings = AssessmentSettings(50, baseline="include", include_energy=False)
    >>> result = assess_indicators(building, settings, ["AP"], factors={"AP": {}})
    >>> result.table()[0]["unit"], result.complete
    ('mol H+ eq', False)
    """
    if not isinstance(settings, AssessmentSettings):
        raise ValueError("settings must be AssessmentSettings")
    codes = tuple(DEFAULT_INDICATORS if indicators is None else indicators)
    if isinstance(indicators, str):
        codes = (indicators,)
    if not codes or len(set(codes)) != len(codes):
        raise ValueError("Name each indicator once")
    for code in (*codes, *(factors or {}), *(carrier_factors or {})):
        indicator_unit(code)
    results = {}
    for code in codes:
        materials = (
            factors[code]
            if factors is not None and code in factors
            else material_indicator_factors(
                building, code, catalogue=catalogue, directory=directory
            )
        )
        own = replace(
            settings,
            material_factors=materials,
            carrier_factors=(carrier_factors or {}).get(code, {}),
        )
        results[code] = assess_renovation(building, own, energy=energy)
    return IndicatorResult(results)
