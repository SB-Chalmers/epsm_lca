# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Biogenic carbon, reported as its own line and never added to fossil GWP.

Boverket's climate database gives each resource a calculated biogenic carbon
content in kg of carbon per kg of product (``CalculatedBiogenicCarbon``). Its
sawn timber record, for example, holds 0.43 kg C/kg and states a storage of
715 kg CO2/m3 at 455 kg/m3, which is 0.43 x 44/12. This module turns the
content into kg CO2 with the 44/12 molar mass ratio, as EN 16449 does, and
follows the sign convention of EN 15804+A2: carbon taken up by products that
are installed is negative, carbon released from products that are removed is
positive. The two lines are kept apart from the GWP-GHG totals that the other
assessments report, which leave biogenic carbon out in the same way as
Boverket's values.
"""

from __future__ import annotations

from dataclasses import dataclass

from epsm_core import Building
from epsm_data import Catalogue
from epsm_data.contract import BOVERKET_REF, CARBON_REFERENCE, CARBON_REFERENCE_ID

from ._tables import TableMethods
from ._validation import finite_sum, number
from .assessment import flow_rows, quantity_record

#: kg CO2 per kg of carbon, the ratio of molar masses (EN 16449).
CO2_PER_C = 44.0 / 12.0


@dataclass(frozen=True)
class BiogenicContent:
    """Biogenic carbon of one material, as kg CO2 per unit of quantity.

    Attributes
    ----------
    kgco2_per_unit : float
        Carbon content times 44/12.
    unit : {'kg', 'm2'}
        The quantity it applies to; whole windows use Boverket's kg/m2.
    source : str
        Where the content comes from.
    """

    kgco2_per_unit: float
    unit: str
    source: str


def _resource_content(resource, row):
    """Content of a raw Boverket resource, or a reason it cannot be used."""
    identity = resource["ResourceId"]
    carbon = resource.get("CalculatedBiogenicCarbon")
    if carbon is None:
        return None, "Boverket record has no biogenic carbon value"
    carbon = number(carbon, f"Boverket {identity} biogenic carbon", nonnegative=True)
    source = (
        f"Boverket {identity}; version {resource.get('SourceVersion')}; "
        f"CalculatedBiogenicCarbon {carbon:g} kg C/kg x 44/12"
    )
    if row["kind"] != "window" or carbon == 0:
        return BiogenicContent(carbon * CO2_PER_C, "kg", source), None
    conversions = [
        c["Value"]
        for c in resource.get("Conversions", [])
        if c["Field"] == "Area" and c["Unit"] == "kg/m²"
    ]
    if len(conversions) != 1:
        return None, "Boverket window record has no single kg/m2 conversion"
    per_area = number(conversions[0], "Boverket window kg/m2", nonnegative=True)
    return (
        BiogenicContent(
            carbon * CO2_PER_C * per_area, "m2", f"{source}; {per_area:g} kg/m2"
        ),
        None,
    )


def biogenic_contents(rows, *, catalogue=None, renovations=None):
    """Find the biogenic carbon of every material in the given quantity rows.

    Parameters
    ----------
    rows : iterable
        Core quantity rows, for example ``building.quantities()``.
    catalogue : epsm_data.Catalogue, optional
        Needed for materials that point at a Boverket record by its ID only,
        such as whole windows.
    renovations : epsm_data.RenovationCatalogue, optional
        Its Boverket records cover installed products such as glazing units.

    Returns
    -------
    contents : dict
        ``BiogenicContent`` per material ID.
    gaps : dict
        Why a material has no known content, per material ID.

    Notes
    -----
    A product declared through an external EPD (a CarbonReference) is a gap:
    its biogenic carbon is not read yet. A Boverket record with zero carbon
    is a known zero.
    """
    if catalogue is not None and not isinstance(catalogue, Catalogue):
        raise ValueError("catalogue must be an explicitly loaded epsm_data Catalogue")
    resources = dict(catalogue.boverket_resources) if catalogue is not None else {}
    if renovations is not None:
        resources.update(renovations.boverket_resources)
    contents, gaps = {}, {}
    for row in rows:
        record = quantity_record(row)
        identity = record["material_id"]
        if identity in contents or identity in gaps:
            continue
        refs = record["factor_refs"]
        material = getattr(row, "material", None)
        carbon = getattr(material, "embodied_carbon", None)
        if carbon is not None and carbon.biogenic_carbon is not None:
            value = number(
                carbon.biogenic_carbon,
                f"{identity} biogenic carbon",
                nonnegative=True,
            )
            contents[identity] = BiogenicContent(
                value * CO2_PER_C,
                "kg",
                f"Boverket {carbon.resource_id}; Data resolved record; "
                f"biogenic carbon {value:g} kg C/kg x 44/12",
            )
            continue
        resource_id = (
            str(carbon.resource_id) if carbon is not None else refs.get(BOVERKET_REF)
        )
        resource = resources.get(resource_id) if resource_id is not None else None
        if resource is not None:
            content, gap = _resource_content(resource, record)
            if content is None:
                gaps[identity] = gap
            else:
                contents[identity] = content
        elif (
            getattr(material, "carbon_reference", None) is not None
            or CARBON_REFERENCE in refs
            or CARBON_REFERENCE_ID in refs
        ):
            gaps[identity] = "biogenic carbon of external declarations is not read"
        elif resource_id is not None:
            gaps[identity] = (
                f"Boverket record {resource_id} is not loaded; pass the catalogue"
            )
        else:
            gaps[identity] = "no climate record"
    return contents, gaps


def _lines(rows, contents, gaps, *, action, step, stage_id):
    """Biogenic CO2 per occurrence, signed by action, with what is missing."""
    lines, missing = [], []
    sign = -1.0 if action == "installed" else 1.0
    for row in rows:
        record = quantity_record(row)
        identity = record["material_id"]
        content = contents.get(identity)
        if content is None:
            missing.append(f"{identity}: {gaps.get(identity, 'no climate record')}")
            continue
        field = "mass_kg" if content.unit == "kg" else "area_m2"
        amount = record[field]
        if amount is None:
            if content.kgco2_per_unit == 0:
                amount = 0.0
            else:
                missing.append(f"{identity}: known nonnegative {field} is required")
                continue
        lines.append(
            dict(
                occurrence_id=record["occurrence_id"],
                material_id=identity,
                action=action,
                quantity=amount,
                unit=content.unit,
                kgco2_per_unit=content.kgco2_per_unit,
                biogenic_kgco2=sign * amount * content.kgco2_per_unit,
                source=content.source,
                stage_id=stage_id,
                step=step,
            )
        )
    return lines, missing


@dataclass(frozen=True)
class BiogenicResult(TableMethods):
    """Biogenic carbon over a building's renovation path, on its own line.

    Uptake (installed products) is negative and release (removed products) is
    positive, as in EN 15804+A2. None of it is added to the GWP-GHG totals of
    ``assess_renovation``, ``assess_pathway`` or ``assess_end_of_life``.

    Attributes
    ----------
    steps : tuple of dict
        One record per step: 0 is the original building, then each renovation.
    in_place_kgco2 : float or None
        Biogenic CO2 held by what is in place after the last step; None when
        any part of it is unknown.
    requirements : tuple of str
        What is missing, per material.
    contributions : tuple of dict
        One record per occurrence installed or removed.

    Examples
    --------
    >>> BiogenicResult((), 0.0, ()).complete
    True
    """

    steps: tuple[dict, ...]
    in_place_kgco2: float | None
    requirements: tuple[str, ...]
    contributions: tuple[dict, ...] = ()

    @property
    def complete(self):
        """True when every installed, removed and remaining part is known."""
        return not self.requirements

    def table(self):
        """One row per step: uptake, release and their sum, in kg CO2."""
        return [dict(step) for step in self.steps]

    def plot(self, *, ax=None, show=False):
        """Draw uptake and release per step; a missing value is labelled, never zero.

        Needs matplotlib (``pip install 'epsm_lca[plot]'``). Returns the figure.
        """
        from .plotting import plot_biogenic

        return plot_biogenic(self, ax=ax, show=show)

    def summary(self):
        """Path totals of uptake and release, and what is still in place."""
        uptake = [s["uptake_kgco2"] for s in self.steps]
        release = [s["release_kgco2"] for s in self.steps]
        return {
            "complete": self.complete,
            "uptake_kgco2": None if None in uptake else finite_sum(uptake),
            "release_kgco2": None if None in release else finite_sum(release),
            "in_place_kgco2": self.in_place_kgco2,
            "requirements": len(self.requirements),
        }

    def __repr__(self):
        status = "complete" if self.complete else "incomplete"
        return (
            f"BiogenicResult(status={status!r}, steps={len(self.steps)}); "
            "try .table() or .plot()"
        )


def assess_biogenic(building, *, catalogue=None, renovations=None):
    """Report the biogenic carbon of a building and its renovations on its own.

    Parameters
    ----------
    building : epsm_core.Building
        The building, with or without renovation steps.
    catalogue : epsm_data.Catalogue, optional
        The catalogue the building's constructions come from; needed for
        whole windows and other records referenced by ID.
    renovations : epsm_data.RenovationCatalogue, optional
        Product records of installed renovation products.

    Returns
    -------
    BiogenicResult
        Step 0 counts the original building as installed, so its uptake is
        the carbon stored in it. Each renovation step has the uptake of what
        it installs and the release of what it removes. Values are kg CO2;
        an unknown part leaves that step's value None and names the material.

    Notes
    -----
    Release is counted when a product is removed, which is the conservative
    reading of EN 15804+A2 (all stored carbon leaves the building system).
    Storage over time and the timing of uptake in forests are not modelled.

    Examples
    --------
    >>> from epsm_core import Building
    >>> from epsm_data import Catalogue
    >>> catalogue = Catalogue.load()
    >>> constructions = catalogue.for_year(
    ...     'single_family', 1970, state='existing').construction_set
    >>> building = Building(
    ...     preset="illustrative-reference", construction_set=constructions)
    >>> result = assess_biogenic(building, catalogue=catalogue)
    >>> result.steps[0]['uptake_kgco2'] is None or result.steps[0]['uptake_kgco2'] < 0
    True
    """
    if not isinstance(building, Building):
        raise ValueError("building must be an epsm_core Building")
    stages = tuple(building.stages)
    original = tuple(stages[0].before.quantities() if stages else building.quantities())
    flows = [(original, ())]
    for stage in stages:
        flows.append(flow_rows(stage.material_flows))
    every = [row for installed, removed in flows for row in (*installed, *removed)]
    contents, gaps = biogenic_contents(
        every, catalogue=catalogue, renovations=renovations
    )
    steps, requirements, contributions = [], [], []
    for step, (installed, removed) in enumerate(flows):
        stage_id = None if step == 0 else stages[step - 1].stage_id
        values = {}
        missing_here = []
        for action, rows in (("installed", installed), ("removed", removed)):
            lines, missing = _lines(
                rows, contents, gaps, action=action, step=step, stage_id=stage_id
            )
            contributions.extend(lines)
            missing_here.extend(missing)
            values[action] = (
                None
                if missing
                else finite_sum(line["biogenic_kgco2"] for line in lines) or 0.0
            )
        requirements.extend(missing_here)
        uptake, release = values["installed"], values["removed"]
        steps.append(
            {
                "step": step,
                "stage_id": stage_id,
                "uptake_kgco2": uptake,
                "release_kgco2": release,
                "net_kgco2": None
                if uptake is None or release is None
                else finite_sum((uptake, release)),
                "missing": list(dict.fromkeys(missing_here)),
            }
        )
    in_place = None
    if hasattr(building, "end_of_life_quantities"):
        rows = [row.quantity for row in building.end_of_life_quantities()]
        # Everything in place was installed at step 0 or by a renovation, so
        # its content is already known; stored carbon is reported as positive.
        lines, missing = _lines(
            rows, contents, gaps, action="removed", step=None, stage_id=None
        )
        if not missing:
            in_place = finite_sum(line["biogenic_kgco2"] for line in lines) or 0.0
        requirements.extend(missing)
    else:
        requirements.append(
            "The installed epsm_core cannot list what is in place "
            "(Building.end_of_life_quantities)"
        )
    return BiogenicResult(
        steps=tuple(steps),
        in_place_kgco2=in_place,
        requirements=tuple(dict.fromkeys(requirements)),
        contributions=tuple(contributions),
    )
