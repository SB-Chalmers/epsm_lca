# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""Use the installed Data catalogue's real Boverket values and quantity bases."""

from dataclasses import replace

import pytest
from epsm_core import Building
from epsm_data import Catalogue
from epsm_data.domain import BuildingElement as Role
from epsm_data.renovation import ConstructionOperation

from epsm_lca import AssessmentSettings, assess_renovation


def test_boverket_window_factors_use_explicit_area_conversion_and_source():
    catalogue = Catalogue.load()
    baseline = Building(
        preset="illustrative-reference",
        construction_set=catalogue.for_year(
            "multi_family", 1960, state="existing"
        ).construction_set,
    )
    window = baseline.construction_set.elements[Role.WINDOW]
    renovated = baseline.renovate(
        ConstructionOperation("replace_element", Role.WINDOW, element=window)
    )
    config = AssessmentSettings.from_building(
        renovated,
        period_years=30,
        catalogue=catalogue,
        include_energy=False,
        material_modules=("A1A3", "A4", "A5.1"),
    )
    rows = [row for row in renovated.quantities() if row.kind == "window"]
    assert rows and all(row.mass_kg is None for row in rows)
    factor = config.material_factors[rows[0].material_id]["A1A3"]
    assert factor.unit == "m2" and factor.value == pytest.approx(95.5)
    assert (
        "02.07.000" in factor.source
        and "38.2" in factor.source
        and "Conservative" in factor.source
    )
    report = assess_renovation(renovated, config)
    assert report.complete
    assert report.stages[0].material_kgco2e == pytest.approx(
        sum(row.area_m2 for row in rows) * 97.55898
    )
    assert all(row["mass_kg"] is None for row in report.stages[0].removed_quantities)
    typical = AssessmentSettings.from_building(
        renovated, period_years=30, catalogue=catalogue, production="typical"
    )
    assert typical.material_factors[rows[0].material_id]["A1A3"].value == pytest.approx(
        76.4
    )


def test_default_boverket_assessment_keeps_missing_disposal_factors_visible():
    catalogue = Catalogue.load()
    baseline = Building(
        preset="illustrative-reference",
        construction_set=catalogue.for_year(
            "multi_family", 1960, state="existing"
        ).construction_set,
    )
    window = baseline.construction_set.elements[Role.WINDOW]
    renovated = baseline.renovate(
        ConstructionOperation("replace_element", Role.WINDOW, element=window)
    )
    settings = AssessmentSettings.from_building(
        renovated,
        period_years=30,
        catalogue=catalogue,
        include_energy=False,
        end_of_life=False,
    )
    report = assess_renovation(renovated, settings)
    assert not report.complete
    assert report.stages[0].removed_quantities
    assert any("C4" in r for r in report.stages[0].requirements)
    assert "A5.1" in settings.material_modules and "A5" not in settings.material_modules
    with pytest.raises(ValueError, match="not both"):
        replace(settings, material_modules=("A5", "A5.1"))


def test_material_embodied_values_work_without_catalogue_loading():
    catalogue = Catalogue.load()
    baseline = Building(
        preset="illustrative-reference",
        construction_set=catalogue.for_year(
            "multi_family", 1960, state="existing"
        ).construction_set,
    )
    settings = AssessmentSettings.from_building(baseline, period_years=30)
    material = next(
        row.material
        for row in baseline.quantities()
        if row.material is not None and row.material.embodied_carbon is not None
    )
    identity = material.json_id or str(material.uuid)
    assert (
        settings.material_factors[identity]["A1A3"].value
        == material.embodied_carbon.A1_A3_conservative
    )
    assert "Boverket" in settings.material_factors[identity]["A4"].source


def _replaced_window(catalogue):
    baseline = Building(
        preset="illustrative-reference",
        construction_set=catalogue.for_year(
            "multi_family", 1960, state="existing"
        ).construction_set,
    )
    window = baseline.construction_set.elements[Role.WINDOW]
    return baseline.renovate(
        ConstructionOperation("replace_element", Role.WINDOW, element=window)
    )


def test_data_end_of_life_factors_complete_a_window_replacement():
    lifecycle = pytest.importorskip("epsm_data.lifecycle")
    if not hasattr(lifecycle, "load_end_of_life_factors"):
        pytest.skip("this Data release has no end-of-life factors")
    catalogue = Catalogue.load()
    renovated = _replaced_window(catalogue)
    choices = {"period_years": 30, "catalogue": catalogue, "include_energy": False}
    without = AssessmentSettings.from_building(renovated, end_of_life=False, **choices)
    settings = AssessmentSettings.from_building(renovated, **choices)
    report = assess_renovation(renovated, settings)
    assert report.complete

    removed = report.stages[0].removed_quantities[0]
    factors = settings.material_factors[removed["material_id"]]
    # Data gives kg CO2e per kg; the window's Boverket record converts kg to m2.
    kg_per_m2 = factors["A1A3"].value / float(
        factors["A1A3"].source.split("source value ")[1].split()[0]
    )
    entry = lifecycle.load_end_of_life_factors().get(
        dict(removed["factor_refs"])["boverket_id"]
    )
    for module in ("C1", "C2", "C3", "C4"):
        assert factors[module].unit == "m2"
        assert factors[module].value == pytest.approx(
            entry.modules[module].value_kgco2e_per_kg * kg_per_m2
        )
        assert module not in without.material_factors[removed["material_id"]]
    assert "Syke" in factors["C3"].source and "assumed" in factors["C1"].source

    # The step total is the same production plus the end of life of what came out.
    area = sum(row["area_m2"] for row in report.stages[0].removed_quantities)
    end_of_life = area * sum(factors[m].value for m in ("C1", "C2", "C3", "C4"))
    production = assess_renovation(
        renovated, replace(without, material_modules=("A1A3", "A4", "A5.1"))
    )
    assert report.stages[0].material_kgco2e == pytest.approx(
        production.stages[0].material_kgco2e + end_of_life
    )

    with pytest.raises(ValueError, match="end_of_life"):
        AssessmentSettings.from_building(renovated, end_of_life="CO2data", **choices)


def test_a_declaration_with_whole_a5_counts_where_a51_is_asked():
    from epsm_core import Building, Footprint
    from epsm_core.measures import apply_candidates
    from epsm_core.specs import GeometrySpec, RoofSpec
    from epsm_data import RenovationCatalogue

    catalogue = Catalogue.load()
    renovations = RenovationCatalogue.load(catalogue)

    # Attic insulation needs a cold attic; the shared test building has a flat roof.
    with_attic = Building(
        preset="illustrative-reference",
        geometry=GeometrySpec.from_footprint(
            Footprint.rectangle(20, 12),
            storeys=3,
            storey_height_m=2.8,
            roof=RoofSpec(shape="gable", pitch_deg=27, topology="cold_attic"),
        ),
    )
    insulated = apply_candidates(
        with_attic,
        renovations.get("insulate_roof.attic_loose_glass_wool_200"),
    )
    wool = next(
        row.material
        for row in insulated.stages[0].after.quantities()
        if getattr(row.material, "carbon_reference", None) is not None
    )
    declared = dict(wool.carbon_reference.modules)
    assert "A5.1" not in declared and declared["A5"] is not None
    settings = AssessmentSettings.from_building(
        insulated,
        period_years=30,
        catalogue=catalogue,
        renovations=renovations,
        include_energy=False,
        end_of_life=False,
    )
    material_id = next(
        key
        for key, found in settings.material_factors.items()
        if "whole A5 counted as A5.1" in getattr(found.get("A5.1"), "source", "")
    )
    counted = settings.material_factors[material_id]
    assert counted["A5.1"].value == declared["A5"]
    assert not {"C1", "C2", "C3", "C4"} & set(counted)

    lifecycle = pytest.importorskip("epsm_data.lifecycle")
    if not hasattr(lifecycle, "load_end_of_life_factors"):
        pytest.skip("this Data release has no end-of-life factors")
    entry = lifecycle.load_end_of_life_factors().get(wool.carbon_reference.identifier)
    if entry is None:
        pytest.skip("this Data release has no end-of-life entry for the declaration")
    settings = AssessmentSettings.from_building(
        insulated,
        period_years=30,
        catalogue=catalogue,
        renovations=renovations,
        include_energy=False,
    )
    found = settings.material_factors[material_id]
    assert found["C4"].value == entry.modules["C4"].value_kgco2e_per_kg
    assert assess_renovation(insulated, settings).complete
