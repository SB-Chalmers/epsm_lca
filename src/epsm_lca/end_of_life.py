# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""End of life (C1-C4) of everything still in place in a building."""

from __future__ import annotations

from dataclasses import dataclass

from epsm_core import Building

from ._tables import TableMethods
from ._validation import finite_sum
from .assessment import material_impact, module_d_impact
from .settings import AssessmentSettings

MODULES = ("C1", "C2", "C3", "C4")


@dataclass(frozen=True)
class EndOfLifeResult(TableMethods):
    """Climate impact of taking down what is in place, reported on its own.

    It is never added to a renovation result: a renovation counts the end of
    life of what it removes, and this counts what is still there afterwards, so
    the two together cover every part once.

    Attributes
    ----------
    total_kgco2e : float or None
        Sum over C1 to C4; None when any part lacks a factor or a quantity.
    known_kgco2e : float
        Sum over the parts that could be counted, for an incomplete result.
    by_module : dict
        Known impact per module.
    requirements : tuple of str
        What is missing, per material.
    contributions : tuple of dict
        One record per occurrence and module.
    mass_kg, covered_mass_kg : float
        Known mass in place and the part of it that has all four factors.
    module_d_kgco2e : float or None
        Module D (reuse and recycling beyond the system boundary) of what is in
        place, when the settings select ``"D"``. Never part of the C1 to C4
        totals; None when not selected or a factor is missing.
    module_d_requirements, module_d_contributions : tuple
        What module D lacks, and its records, kept apart from C1 to C4.

    Examples
    --------
    >>> EndOfLifeResult(0.0, 0.0, {}, (), (), 0.0, 0.0).complete
    True
    """

    total_kgco2e: float | None
    known_kgco2e: float
    by_module: dict
    requirements: tuple[str, ...]
    contributions: tuple[dict, ...]
    mass_kg: float
    covered_mass_kg: float
    after_stage: int | None = None
    module_d_kgco2e: float | None = None
    module_d_requirements: tuple[str, ...] = ()
    module_d_contributions: tuple[dict, ...] = ()

    @property
    def complete(self):
        """True when every part in place has its end-of-life factors."""
        return self.total_kgco2e is not None

    def table(self):
        """One record per material: quantity, impact per module and what is missing."""
        rows = {}
        for item in self.contributions:
            row = rows.setdefault(
                item["material_id"],
                {
                    "material_id": item["material_id"],
                    "quantity": 0.0,
                    "unit": item["unit"],
                    **dict.fromkeys(MODULES),
                    "gwp_kgco2e": 0.0,
                    "source": item["source"],
                    "missing": [],
                },
            )
            if item["module"] == MODULES[0]:
                row["quantity"] += item["quantity"]
            row[item["module"]] = (row[item["module"]] or 0.0) + item["gwp_kgco2e"]
            row["gwp_kgco2e"] += item["gwp_kgco2e"]
        for requirement in self.requirements:
            identity = requirement.split(": ", 1)[0]
            row = rows.setdefault(
                identity,
                {
                    "material_id": identity,
                    "quantity": None,
                    "unit": None,
                    **dict.fromkeys(MODULES),
                    "gwp_kgco2e": None,
                    "source": None,
                    "missing": [],
                },
            )
            row["missing"].append(requirement)
        for row in rows.values():
            if row["missing"]:
                row["gwp_kgco2e"] = None
        return list(rows.values())

    def summary(self):
        """Totals, mass coverage and the number of gaps."""
        return {
            "after_stage": self.after_stage,
            "complete": self.complete,
            "total_kgco2e": self.total_kgco2e,
            "known_kgco2e": self.known_kgco2e,
            "by_module": dict(self.by_module),
            "mass_kg": self.mass_kg,
            "covered_mass_share": None
            if not self.mass_kg
            else self.covered_mass_kg / self.mass_kg,
            "requirements": len(self.requirements),
            **(
                {"module_d_kgco2e": self.module_d_kgco2e}
                if self.module_d_kgco2e is not None or self.module_d_requirements
                else {}
            ),
        }

    def plot(self, *, ax=None, show=False):
        """Return a Matplotlib figure of the known impact per module, C1 to C4.

        Requires the plot extra. A module with no known value is labelled
        "Missing". No file is saved.
        """
        from .plotting import plot_end_of_life

        return plot_end_of_life(self, ax=ax, show=show)

    def __repr__(self):
        status = "complete" if self.complete else "incomplete"
        return (
            f"EndOfLifeResult(status={status!r}, known_kgco2e={self.known_kgco2e:.0f}); "
            "try .table() or .plot()"
        )


def assess_end_of_life(building, settings, *, after_stage=None):
    """Assess the end of life (C1-C4) of everything still in place.

    Parameters
    ----------
    building : epsm_core.Building
        The building, with or without renovation steps.
    settings : AssessmentSettings
        Its ``material_factors`` supply C1 to C4 per material; with
        ``AssessmentSettings.from_building`` they come from Data's end-of-life
        factors. Its other choices are not used.
    after_stage : int, optional
        Order of a renovation step: what is in place right after it. By default
        the building after all its steps.

    Returns
    -------
    EndOfLifeResult
        Reported on its own, not added to any other result.

    Raises
    ------
    ValueError
        If the inputs are of the wrong type, or the installed epsm_core cannot
        list what is in place.
    """
    if not isinstance(building, Building):
        raise ValueError("building must be an epsm_core Building")
    if not isinstance(settings, AssessmentSettings):
        raise ValueError("settings must be AssessmentSettings")
    if not hasattr(building, "end_of_life_quantities"):
        raise ValueError(
            "The installed epsm_core cannot list what is in place "
            "(Building.end_of_life_quantities)"
        )
    rows = [
        row.quantity for row in building.end_of_life_quantities(after_stage=after_stage)
    ]
    scoped = type(settings).from_dict(
        settings.to_dict() | {"material_modules": list(MODULES)}
    )
    total, requirements, contributions = material_impact((), rows, scoped)
    known = finite_sum(c["gwp_kgco2e"] for c in contributions) or 0.0
    by_module = {
        module: finite_sum(
            c["gwp_kgco2e"] for c in contributions if c["module"] == module
        )
        or 0.0
        for module in MODULES
    }
    module_d, module_d_gaps, module_d_records = module_d_impact(rows, settings)
    lacking = {r.split(": ", 1)[0] for r in requirements}
    masses = [(r.material_id, r.mass_kg) for r in rows if r.mass_kg is not None]
    return EndOfLifeResult(
        total_kgco2e=total,
        known_kgco2e=known,
        by_module=by_module,
        requirements=tuple(requirements),
        contributions=tuple(contributions),
        mass_kg=sum(mass for _, mass in masses),
        covered_mass_kg=sum(
            mass for identity, mass in masses if identity not in lacking
        ),
        after_stage=after_stage,
        module_d_kgco2e=module_d,
        module_d_requirements=tuple(dict.fromkeys(module_d_gaps)),
        module_d_contributions=tuple(module_d_records),
    )
