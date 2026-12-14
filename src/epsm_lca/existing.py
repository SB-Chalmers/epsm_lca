# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Replacement of the components a building already has (B4 of the baseline).

A component kind, such as ``window``, has a service life. Its age at the start
of the period comes from the construction year, or from the year it was last
renewed when that is declared. From there it is replaced each time its life
ends, until the period ends or a renovation step removes it. Nothing is
guessed: an unknown kind, life, age or start year is reported as missing.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from ._pathway import calendar_year
from ._validation import text
from .replacement import ServiceLife

STRUCTURE = "structure"
OVERDUE = ("on_schedule", "at_start")


@dataclass(frozen=True)
class ExistingComponents:
    """Service lives and ages of the components a building already has.

    Parameters
    ----------
    service_lives : mapping of str to ServiceLife
        Sourced service life by component kind, such as ``"window"``.
    construction_year : int, optional
        Year the building was built. Every component is taken to be from that
        year unless ``installed`` says otherwise. Without it, the building's
        own ``construction_year`` is used when Core records one.
    installed : mapping of str to int, optional
        Year a component kind was last renewed, for example
        ``{"window": 1998}``.
    components : mapping of str to str, optional
        Component kind of existing material occurrences. A key is, most
        specific first, an occurrence ID, ``"<role>:<material ID>"``, a
        material ID or a role such as ``"ROOF"``. Without an entry, windows
        are ``"window"`` and layered materials are ``"structure"``, which lasts
        as long as the building and is never replaced. Anything else, such as
        an installation, must be named here.
    overdue : {'on_schedule', 'at_start'}, optional
        What to assume for a component older than its service life.
        ``on_schedule`` (the default) assumes it was replaced each time its
        life ended, so a 40-year window from 1960 was last replaced in 2000.
        ``at_start`` assumes it was never replaced and is replaced when the
        period starts.
    unsourced : tuple of str, optional
        Component kinds whose service life the source does not have yet. They
        are reported as missing.

    Examples
    --------
    >>> existing = ExistingComponents(
    ...     {"window": ServiceLife(40, "Teaching assumption")}, construction_year=1960)
    >>> existing.first_replacement("window", 2027)
    13.0
    >>> existing.to_dict()["construction_year"]
    1960
    """

    service_lives: Mapping[str, ServiceLife]
    construction_year: int | None = None
    installed: Mapping[str, int] = field(default_factory=dict)
    components: Mapping[str, str] = field(default_factory=dict)
    overdue: str = "on_schedule"
    unsourced: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.service_lives, Mapping) or any(
            not isinstance(life, ServiceLife) for life in self.service_lives.values()
        ):
            raise ValueError("service_lives must map component kinds to ServiceLife")
        calendar_year(self.construction_year, "construction_year")
        if not isinstance(self.installed, Mapping) or not isinstance(
            self.components, Mapping
        ):
            raise ValueError("installed and components must be mappings")
        for kind, year in self.installed.items():
            text(kind, "component kind")
            if year is None:
                raise ValueError(f"{kind}: installed year is missing")
            calendar_year(year, f"{kind}: installed year")
        for key, kind in self.components.items():
            text(key, "component selector")
            text(kind, "component kind")
        if self.overdue not in OVERDUE:
            raise ValueError("overdue must be 'on_schedule' or 'at_start'")
        for name in ("service_lives", "installed", "components"):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))
        object.__setattr__(
            self, "unsourced", tuple(text(k, "component kind") for k in self.unsourced)
        )

    @classmethod
    def from_data(cls, service_lives, *, era=None, **choices):
        """Take service lives from ``epsm_data.lifecycle.load_service_lives()``.

        Parameters
        ----------
        service_lives : epsm_data.lifecycle.ServiceLives
            Loaded dataset. Entries without a value yet become ``unsourced``.
        era : str, optional
            Construction era such as ``"SE.02"``, for era-specific entries.
        **choices
            ``construction_year``, ``installed``, ``components`` and
            ``overdue``. Service lives given here replace the dataset's.
        """
        lives, unsourced = {}, []
        for kind in service_lives.components:
            entry = service_lives.get(kind, era=era)
            if entry.service_life_years is None:
                unsourced.append(kind)
                continue
            source = entry.source
            lives[kind] = ServiceLife(
                entry.service_life_years,
                f"{source.publisher}, {source.title} ({source.version}); {entry.status}",
            )
        lives.update(choices.pop("service_lives", {}))
        return cls(
            lives, unsourced=tuple(k for k in unsourced if k not in lives), **choices
        )

    def for_building(self, building):
        """Use the building's own construction year when none is declared here.

        Core keeps ``Building.construction_year`` from 0.12; a year declared in
        these settings takes precedence.
        """
        year = getattr(building, "construction_year", None)
        if self.construction_year is not None or year is None:
            return self
        return ExistingComponents(
            self.service_lives,
            year,
            self.installed,
            self.components,
            self.overdue,
            self.unsourced,
        )

    def kind_of(self, row):
        """Component kind of one existing occurrence, or None when unknown."""
        role, material = getattr(row, "role", ""), row.material_id
        for key in (row.occurrence_id, f"{role}:{material}", material, role):
            if key and key in self.components:
                return self.components[key]
        kind = getattr(row, "kind", "material")
        return {"window": "window", "material": STRUCTURE}.get(kind)

    def installed_year(self, kind):
        """Year a component kind was installed or last renewed, if known."""
        return self.installed.get(kind, self.construction_year)

    def first_replacement(self, kind, start_year):
        """Years from the start of the period to the component's next replacement.

        Zero means it is replaced as the period starts.
        """
        life = self.service_lives[kind].years
        age = start_year - self.installed_year(kind)
        if age < life:
            return life - age
        if self.overdue == "at_start":
            return 0.0
        return (life - age % life) % life

    def to_dict(self):
        return {
            "service_lives": {k: v.to_dict() for k, v in self.service_lives.items()},
            "construction_year": self.construction_year,
            "installed": dict(self.installed),
            "components": dict(self.components),
            "overdue": self.overdue,
            "unsourced": list(self.unsourced),
        }

    @classmethod
    def from_dict(cls, value: Mapping):
        data = dict(value)
        data["service_lives"] = {
            k: ServiceLife(**v) for k, v in data.get("service_lives", {}).items()
        }
        data["unsourced"] = tuple(data.get("unsourced", ()))
        return cls(**data)

    def __repr__(self):
        return (
            f"ExistingComponents(kinds={len(self.service_lives)}, "
            f"construction_year={self.construction_year}, overdue={self.overdue!r})"
        )


def existing_replacements(rows, stages, schedule, existing):
    """When each existing occurrence is replaced on the pathway through ``stages``.

    Returns ``(entries, requirements)``. An entry is ``(row, kind, life,
    installed_year, years)`` with ``years`` counted from the start of the
    period. An occurrence is replaced until a stage removes it; structure is
    never replaced. Carbon and cost both use this schedule.
    """
    from .assessment import flow_rows

    period = schedule.period
    removed_at = {}
    for step, stage in enumerate(stages, 1):
        for row in flow_rows(stage.material_flows)[1]:
            removed_at.setdefault(row.occurrence_id, schedule.offsets[step])
    entries, missing = [], []
    for row in rows:
        kind = existing.kind_of(row)
        if kind is None:
            missing.append(
                f"{row.material_id}: component kind is unknown; name it in "
                "the existing components"
            )
            continue
        until = removed_at.get(row.occurrence_id, period)
        if kind == STRUCTURE or until <= 0:
            continue
        life = existing.service_lives.get(kind)
        if life is None:
            missing.append(
                f"{kind}: service life is "
                + (
                    "not in the dataset yet"
                    if kind in existing.unsourced
                    else "missing"
                )
            )
            continue
        installed = existing.installed_year(kind)
        if installed is None:
            missing.append(f"{kind}: construction year or installation year is unknown")
            continue
        if schedule.start_year is None:
            missing.append("start_year is needed to age the existing components")
            continue
        if installed > schedule.start_year:
            missing.append(f"{kind}: installed in {installed}, after the period starts")
            continue
        year = existing.first_replacement(kind, schedule.start_year)
        years = []
        while year < until:
            years.append(float(year))
            year += life.years
        entries.append((row, kind, life, installed, tuple(years)))
    return entries, tuple(dict.fromkeys(missing))


def existing_replacement_impact(
    rows, stages, settings, schedule, *, step, building=None
):
    """B4 impact of replacing existing components on the pathway through ``stages``.

    Returns ``(total, requirements, contributions)`` like ``replacement_impact``.
    Each contribution names its ``component``, the year it was installed and
    the assumption used for components older than their life.
    """
    from ._validation import finite_sum
    from .assessment import material_impact

    existing = settings.existing.for_building(building)
    entries, gaps = existing_replacements(rows, stages, schedule, existing)
    missing, records, values = list(gaps), [], []
    for row, kind, life, installed, years in entries:
        if not years:
            continue
        total, gaps, parts = material_impact((row,), (row,), settings, step=step)
        missing.extend(gaps)
        for year in years:
            for part in parts:
                records.append(
                    dict(
                        part,
                        module="B4",
                        replaced_module=part["module"],
                        component=kind,
                        existing=True,
                        year=year,
                        calendar_year=schedule.calendar(year),
                        installed_year=installed,
                        overdue=existing.overdue,
                        service_life_years=life.years,
                        service_life_source=life.source,
                    )
                )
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
