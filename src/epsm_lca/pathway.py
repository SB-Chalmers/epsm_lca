# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Carbon and cost of a renovation package in one call, one row per step.

``assess_pathway`` runs ``assess_renovation`` and ``assess_renovation_cost`` on
the same basis and joins them. Each row says which parts of it are covered,
excluded or incomplete, and why. Unknown values are None, never zero.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from epsm_core import Building

from ._validation import finite_sum
from .cost import CostSettings, RenovationCostResult, assess_renovation_cost
from .energy import AnnualEnergy
from .renovation import assess_renovation
from .renovation_result import RenovationResult
from .settings import AssessmentSettings

CARBON_PARTS = ("materials", "replacements", "existing_components", "energy")
COST_PARTS = ("investment", "operating_cost", "replacement_cost")
PARTS = (*CARBON_PARTS, "end_of_life", *COST_PARTS)


def _mark(status, reasons=()):
    return {"status": status, "reasons": list(dict.fromkeys(reasons))}


def _module_groups(steps):
    """Material carbon of the steps so far, split into A and C modules."""
    if any(s["material_kgco2e"] is None for s in steps):
        return None, None
    groups = {"A": [], "C": []}
    for step in steps:
        for record in step["contributions"]:
            if record.get("module") not in {"B4", "B6"}:
                groups[record["module"][0]].append(record["gwp_kgco2e"])
    return finite_sum(groups["A"]), finite_sum(groups["C"])


@dataclass(frozen=True)
class PathwayRow:
    """Carbon and cost of the baseline or of the pathway through one step.

    Attributes
    ----------
    step, year, measure_ids
        Zero is the baseline. ``year`` is the step's calendar year when known.
    status : str
        ``complete`` when every part that is not excluded is covered.
    carbon : dict
        kg CO2e by module group: ``A1-A5`` and ``C`` (materials so far), ``B4``,
        ``B6``, ``total`` and ``savings`` against the baseline, plus
        ``payback_years``.
    cost : dict
        ``currency``, ``investment`` and its ``investment_present_value``,
        ``operating_present_value``, ``replacement_present_value``,
        ``residual_value``, ``global_cost``, ``simple_payback_years`` and
        ``discounted_payback_years``. Empty without cost settings.
    coverage : dict
        For each part, ``{"status": "covered" | "excluded" | "incomplete",
        "reasons": [...]}``.
    """

    step: int
    year: int | None
    measure_ids: tuple[str, ...]
    status: str
    carbon: Mapping[str, float | None]
    cost: Mapping[str, float | str | None]
    coverage: Mapping[str, Mapping]

    def to_dict(self) -> dict:
        """Return the row as plain values, with the same keys in every release."""
        return {
            "step": self.step,
            "year": self.year,
            "measure_ids": list(self.measure_ids),
            "status": self.status,
            "carbon": dict(self.carbon),
            "cost": dict(self.cost),
            "coverage": {
                part: {"status": mark["status"], "reasons": list(mark["reasons"])}
                for part, mark in self.coverage.items()
            },
        }

    def __repr__(self):
        return (
            f"PathwayRow(step={self.step}, year={self.year}, status={self.status!r}, "
            f"total_kgco2e={self.carbon['total']!r}, "
            f"global_cost={self.cost.get('global_cost')!r})"
        )


@dataclass(frozen=True, repr=False)
class PathwayResult:
    """One row per step of a package, with the full carbon and cost results.

    ``carbon`` is the ``RenovationResult`` and ``cost`` the
    ``RenovationCostResult`` (None without cost settings); use them for
    contributions, lines and saving.
    """

    rows: tuple[PathwayRow, ...]
    carbon: RenovationResult
    cost: RenovationCostResult | None

    @property
    def baseline(self) -> PathwayRow:
        return self.rows[0]

    @property
    def stages(self) -> tuple[PathwayRow, ...]:
        return self.rows[1:]

    @property
    def complete(self) -> bool:
        return all(row.status == "complete" for row in self.rows)

    def table(self) -> list[dict]:
        """One flat record per row: carbon and cost values and a status per part."""
        return [
            {
                "step": row.step,
                "year": row.year,
                "measure_ids": list(row.measure_ids),
                "status": row.status,
                **{f"{k}_kgco2e": v for k, v in row.carbon.items() if "years" not in k},
                "carbon_payback_years": row.carbon["payback_years"],
                **row.cost,
                **{f"{part}_coverage": m["status"] for part, m in row.coverage.items()},
            }
            for row in self.rows
        ]

    def to_dataframe(self):
        """Return the ``table()`` rows as a pandas DataFrame, one row per step.

        Carbon columns end in ``_kgco2e``; cost columns are in the ``currency``
        column's currency; each part has a ``<part>_coverage`` column with
        ``covered``, ``excluded`` or ``incomplete``. A missing value is empty,
        never zero. Needs pandas.
        """
        from .io import dataframe

        return dataframe(self.table())

    def plot(self, kind: str = "carbon", *, ax=None):
        """Return a Matplotlib figure of carbon or cost by step.

        Parameters
        ----------
        kind : {'carbon', 'cost'}, optional
            ``'carbon'`` draws ``self.carbon.plot()``; ``'cost'`` draws
            ``self.cost.plot()`` and needs cost settings.
        ax : matplotlib.axes.Axes, optional
            Use an existing axis without clearing its contents.

        Returns
        -------
        matplotlib.figure.Figure
            The figure; nothing is shown or saved. Requires the plot extra.
        """
        if kind == "carbon":
            return self.carbon.plot(ax=ax)
        if kind != "cost":
            raise ValueError(f"kind is 'carbon' or 'cost'; got {kind!r}")
        if self.cost is None:
            raise ValueError("This pathway was assessed without cost settings")
        return self.cost.plot(ax=ax)

    def export(self, path, *, overwrite: bool = False):
        """Write the rows to a ``.csv``, ``.xlsx`` or ``.json`` file.

        CSV and Excel hold the ``to_dataframe()`` table and JSON holds
        ``to_dict()``. An existing file is refused unless ``overwrite=True``.
        See ``epsm_lca.io.export_result``.
        """
        from .io import export_result

        return export_result(self, path, overwrite=overwrite)

    def to_dict(self) -> dict:
        return {
            "format": "epsm-lca-pathway/1",
            "rows": [row.to_dict() for row in self.rows],
        }

    def __repr__(self):
        return (
            f"PathwayResult(steps={len(self.rows) - 1}, "
            f"status={'complete' if self.complete else 'incomplete'!r}; "
            "try .table(), .plot('carbon') or .export('pathway.xlsx'))"
        )


def _carbon_coverage(row, settings):
    gaps = row["requirements_by_part"]
    no_b4 = "Replacements are not counted (include_replacements=False)"
    coverage = {
        "materials": _mark("incomplete", gaps.get("materials", ()))
        if row["material_so_far_kgco2e"] is None
        else _mark("covered")
    }
    if not settings.include_replacements:
        coverage["replacements"] = _mark("excluded", [no_b4])
        coverage["existing_components"] = _mark("excluded", [no_b4])
    else:
        for part in ("replacements", "existing_components"):
            coverage[part] = (
                _mark("incomplete", gaps[part]) if gaps.get(part) else _mark("covered")
            )
        if settings.existing is None:
            coverage["existing_components"] = _mark(
                "excluded", ["Existing components are not described (existing=None)"]
            )
    if not settings.include_energy:
        coverage["energy"] = _mark("excluded", ["Energy is not counted"])
    elif row["energy_kgco2e"] is None:
        coverage["energy"] = _mark("incomplete", gaps.get("energy", ()))
    else:
        coverage["energy"] = _mark("covered")
    coverage["end_of_life"] = _mark(
        "excluded", ["Final demolition of the building is not assessed"]
    )
    return coverage


def _cost_row(step, cost, settings):
    """Cost values and coverage of one row; all excluded without cost settings."""
    if cost is None:
        reason = ["No cost settings were given"]
        return {}, {part: _mark("excluded", reason) for part in COST_PARTS}
    stages = [s for s in cost.stages if s.step <= step]
    running = {o.step: o for o in cost.operating}.get(step)
    replaced = {r.step: r for r in cost.replacements}.get(step)
    coverage = {
        "investment": _mark(
            "incomplete" if any(s.total is None for s in stages) else "covered",
            [gap for s in stages for gap in s.requirements],
        )
    }
    if running is None:
        coverage["operating_cost"] = _mark(
            "incomplete", [f"Energy for step {step} was not supplied"]
        )
    else:
        coverage["operating_cost"] = _mark(
            "covered" if running.present_value is not None else "incomplete",
            running.requirements,
        )
    if not settings.include_replacements:
        coverage["replacement_cost"] = _mark(
            "excluded", ["Replacements are not counted (include_replacements=False)"]
        )
    else:
        coverage["replacement_cost"] = _mark(
            "covered" if replaced.total is not None else "incomplete",
            replaced.requirements,
        )
    values = {
        "currency": cost.currency,
        "investment": cost.investment_so_far(step),
        "investment_present_value": cost.investment_present_value(step),
        "operating_present_value": None if running is None else running.present_value,
        "replacement_present_value": None
        if replaced is None
        else replaced.present_value,
        "residual_value": None if replaced is None else replaced.residual_value,
        "global_cost": cost.global_cost(step),
        "simple_payback_years": cost.simple_payback_years(step) if step else None,
        "discounted_payback_years": cost.discounted_payback_years(step)
        if step
        else None,
    }
    return values, coverage


def assess_pathway(
    building: Building,
    settings: AssessmentSettings,
    cost_settings: CostSettings | None = None,
    *,
    energy: Mapping[int, AnnualEnergy] | None = None,
) -> PathwayResult:
    """Carbon and global cost of the baseline and every step of a package.

    Parameters
    ----------
    building : epsm_core.Building
        The final building with its recorded renovation steps.
    settings : AssessmentSettings
        Period, start year, factors and what to count for carbon.
    cost_settings : CostSettings, optional
        Estimates, prices and rates. Build them with
        ``**settings.cost_basis()``; settings that count another period, other
        step years or other replacements are refused. Without them only carbon
        is assessed.
    energy : mapping of int to AnnualEnergy, optional
        Supplied annual energy: 0 is the baseline, 1..n the state after each
        step.

    Returns
    -------
    PathwayResult
        One row per step with carbon by module group, investment, global
        cost, paybacks and the coverage of every part.

    Raises
    ------
    ValueError
        Invalid inputs, or carbon and cost settings on a different basis.

    Examples
    --------
    >>> from epsm_core import Building
    >>> result = assess_pathway(
    ...     Building(preset="illustrative-reference"),
    ...     AssessmentSettings(30, include_energy=False),
    ... )
    >>> result.baseline.coverage["energy"]["status"]
    'excluded'
    >>> result.table()[0]["total_kgco2e"]
    0.0
    """
    if cost_settings is not None:
        if not isinstance(cost_settings, CostSettings):
            raise ValueError("cost_settings must be CostSettings")
        if not isinstance(settings, AssessmentSettings):
            raise ValueError("settings must be AssessmentSettings")
        differences = cost_settings.check_basis(settings)
        if differences:
            raise ValueError(
                "Carbon and cost settings count a different basis: "
                + "; ".join(differences)
                + ". Build the cost settings with **settings.cost_basis()"
            )
    carbon = assess_renovation(building, settings, energy=energy)
    cost = (
        None
        if cost_settings is None
        else assess_renovation_cost(building, cost_settings, energy=energy)
    )
    report = carbon.to_dict()
    steps = (report["baseline"], *report["stages"])
    rows = []
    for row, indicators in zip(steps, carbon.table()):
        step = row["step"]
        production, removal = _module_groups(steps[: step + 1])
        values, cost_coverage = _cost_row(step, cost, cost_settings)
        coverage = {**_carbon_coverage(row, settings), **cost_coverage}
        coverage = {part: coverage[part] for part in PARTS}
        rows.append(
            PathwayRow(
                step=step,
                year=row["year"],
                measure_ids=tuple(row["measure_ids"]),
                status="incomplete"
                if row["status"] == "incomplete"
                or any(m["status"] == "incomplete" for m in coverage.values())
                else "complete",
                carbon={
                    "A1-A5": production,
                    "C": removal,
                    "B4": row["replacement_kgco2e"],
                    "B6": row["energy_kgco2e"],
                    "total": row["total_kgco2e"],
                    "savings": row["savings_kgco2e"],
                    "payback_years": indicators["carbon_payback_years"],
                },
                cost=values,
                coverage=coverage,
            )
        )
    return PathwayResult(tuple(rows), carbon, cost)
