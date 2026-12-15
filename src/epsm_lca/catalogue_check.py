# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Find what a renovation catalogue lacks for climate and cost results."""

from __future__ import annotations

from dataclasses import dataclass
from inspect import signature

from epsm_core import Building

from ._tables import TableMethods
from .cost import CostSettings, assess_renovation_cost
from .renovation import assess_renovation
from .settings import AssessmentSettings

KINDS = (
    ("climate factor", "factor "),
    ("service life", "service life is missing"),
    ("price", "no cost estimate"),
    ("unpriced scope", "unpriced scope"),
    ("price year", "different price years"),
)


def _kind(requirement):
    return next((kind for kind, text in KINDS if text in requirement), "other")


@dataclass(frozen=True)
class CatalogueCheck(TableMethods):
    """What each candidate and package lacks, on one building.

    ``rows`` holds one record per candidate and ready-made package: whether it
    applies to the building, and for carbon and for cost either ``"complete"``
    or ``"incomplete"`` with the requirements that hold it up.

    Examples
    --------
    >>> CatalogueCheck(()).complete
    True
    """

    rows: tuple[dict, ...]

    @property
    def complete(self):
        """True when every measure that applies has a climate and a cost total."""
        return not self.gaps()

    def table(self):
        """One record per candidate and package, in catalogue order."""
        return [dict(row) for row in self.rows]

    def gaps(self, kind=None):
        """Missing inputs as ``(item id, kind, requirement)`` records, without repeats.

        Parameters
        ----------
        kind : str, optional
            Only ``"climate factor"``, ``"service life"``, ``"price"``,
            ``"unpriced scope"``, ``"price year"`` or ``"other"``.
        """
        found = []
        for row in self.rows:
            for requirement in (*row["carbon_missing"], *row["cost_missing"]):
                record = {
                    "id": row["id"],
                    "kind": _kind(requirement),
                    "missing": requirement,
                }
                if kind in (None, record["kind"]) and record not in found:
                    found.append(record)
        return found

    def summary(self):
        """Counts: items checked, not applicable, complete, and gaps by kind."""
        applicable = [row for row in self.rows if row["applies"]]
        by_kind = {}
        for gap in self.gaps():
            by_kind[gap["kind"]] = by_kind.get(gap["kind"], 0) + 1
        return {
            "checked": len(self.rows),
            "not_applicable": len(self.rows) - len(applicable),
            "carbon_complete": sum(r["carbon"] == "complete" for r in applicable),
            "cost_complete": sum(r["cost"] == "complete" for r in applicable),
            "gaps_by_kind": by_kind,
        }

    def __repr__(self):
        counts = self.summary()
        gaps = sum(counts["gaps_by_kind"].values())
        return (
            f"CatalogueCheck({counts['checked']} items, {gaps} gaps); "
            "try .table() or .gaps()"
        )


def check_catalogue(
    building,
    renovations,
    *,
    catalogue=None,
    period_years=50,
    design_outdoor_temperature_c=None,
    price_year=None,
    select=None,
    cost_model=None,
):
    """List what a renovation catalogue lacks for climate and cost results.

    Every candidate, and every ready-made package, is applied to ``building`` as
    one renovation step and assessed without operating energy. A step is
    complete when every installed, removed and replaced part has its climate
    factors and service life, and every measure has a whole price.

    Parameters
    ----------
    building : epsm_core.Building
        The building to try the measures on. A measure that does not fit it,
        such as basement insulation on a building without a basement, is
        reported as not applicable with the reason.
    renovations : epsm_data.RenovationCatalogue
    catalogue : epsm_data.Catalogue, optional
        The catalogue the building's constructions come from, for its factors.
    period_years : float, optional
        Assessment period, which decides the replacements that are counted.
    design_outdoor_temperature_c : float, optional
        The site's design outdoor temperature, which sizes heat pumps.
    price_year : int, optional
        Move every price to this year, as in ``CostSettings.from_catalogue``.
        Without it, a package whose prices come from different years is a gap.
    select : mapping, optional
        Keyword arguments for each package's ``select``, such as
        ``{"roof_topology": "cold_attic", "ventilation": "S"}``.
    cost_model : epsm_data.renovation.CostModel, optional
        Prices the measures that have no whole catalogue price, as in
        ``CostSettings.from_catalogue``. Give ``price_year`` with it.

    Returns
    -------
    CatalogueCheck

    Raises
    ------
    ValueError
        If ``building`` is not a Core building without renovation steps.
    """
    from epsm_core.measures import apply_candidates

    if not isinstance(building, Building) or building.stages:
        raise ValueError(
            "building must be an epsm_core Building without renovation steps"
        )
    cost_settings = CostSettings.from_catalogue(
        renovations,
        period_years=period_years,
        price_year=price_year,
        cost_model=cost_model,
    )
    sizing = {}
    if design_outdoor_temperature_c is not None:
        if "design_outdoor_temperature_c" not in signature(apply_candidates).parameters:
            raise ValueError(
                "The installed epsm_core cannot size measures from a design "
                "outdoor temperature; leave design_outdoor_temperature_c out"
            )
        sizing["design_outdoor_temperature_c"] = design_outdoor_temperature_c
    items = [("candidate", c.candidate_id, (c,)) for c in renovations]
    rows = []
    for package in getattr(renovations, "packages", ()):
        try:
            chosen = package.select(
                renovations, building.construction_set, **dict(select or {})
            )
            members = tuple(renovations.get(i) for i in chosen.candidate_ids)
            items.append(("package", package.package_id, members))
        except (ValueError, KeyError) as error:
            rows.append(_not_applicable("package", package.package_id, error))
    for kind, identifier, candidates in items:
        standalone = [c for c in candidates if c.kind.standalone]
        if not standalone:
            rows.append(
                _not_applicable(
                    kind, identifier, "applied together with its host measure"
                )
            )
            continue
        try:
            child = apply_candidates(building, *candidates, **sizing)
        except (ValueError, KeyError) as error:
            rows.append(_not_applicable(kind, identifier, error))
            continue
        settings = AssessmentSettings.from_building(
            child,
            period_years=period_years,
            catalogue=catalogue,
            renovations=renovations,
            include_energy=False,
            include_replacements=True,
            service_lives=cost_settings.service_lives,
        )
        carbon = assess_renovation(child, settings).stages[0]
        cost = assess_renovation_cost(child, cost_settings).stages[0]
        rows.append(
            {
                "kind": kind,
                "id": identifier,
                "applies": True,
                "reason": "",
                "carbon": "complete" if not carbon.requirements else "incomplete",
                "carbon_missing": list(carbon.requirements),
                "cost": "complete" if not cost.requirements else "incomplete",
                "cost_missing": list(cost.requirements),
            }
        )
    order = {identifier: n for n, (_, identifier, _) in enumerate(items)}
    rows.sort(key=lambda r: (r["kind"] == "package", order.get(r["id"], len(order))))
    return CatalogueCheck(tuple(rows))


def _not_applicable(kind, identifier, reason):
    return {
        "kind": kind,
        "id": identifier,
        "applies": False,
        "reason": str(reason),
        "carbon": None,
        "carbon_missing": [],
        "cost": None,
        "cost_missing": [],
    }
