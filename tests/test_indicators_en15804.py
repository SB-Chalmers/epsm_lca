"""EN 15804+A2 indicators beyond climate use saved EPD values and never guess."""

import json

import pytest
from epsm_data import Catalogue, EnvironmentalFactor

from epsm_lca import AssessmentSettings, assess_renovation
from epsm_lca.assessment import quantity_record
from epsm_lca.impacts import (
    IndicatorResult,
    assess_indicators,
    material_indicator_factors,
)

epd = pytest.importorskip("epsm_data.sources.epd")
if not hasattr(epd, "load_resolved_indicators"):
    pytest.skip("epsm_data keeps climate values only", allow_module_level=True)

from test_external_carbon import SAND_ID, TAGENE_ID, office_building  # noqa: E402


@pytest.fixture
def saved_epd(tmp_path, monkeypatch):
    # Values per tonne as printed in an EPD; the reference is per kg. The environment
    # names the folder, so this works whatever Data calls its folder argument.
    monkeypatch.setenv(epd.ENV_VAR, str(tmp_path))
    epd.save_resolved(
        TAGENE_ID,
        {"A1A3": 2.0},
        per_declared_unit=1000,
        indicators={"AP": {"A1A3": 4.0, "A5": 1.0}, "PENRT": {"A1A3": 30.0}},
    )
    return tmp_path


def test_saved_epd_values_become_indicator_factors(saved_epd):
    catalogue = Catalogue.load()
    building = office_building(catalogue)
    factors = material_indicator_factors(building, "AP", directory=saved_epd)
    assert set(factors) == {SAND_ID}
    sand = factors[SAND_ID]
    assert sand["A1A3"].value == pytest.approx(0.004)
    assert sand["A1A3"].unit == "kg"
    assert "EN 15804 AP (mol H+ eq)" in sand["A1A3"].source
    assert "proxy for" in sand["A1A3"].source
    assert sand["A5.1"].value == pytest.approx(0.001)  # whole A5, as for climate
    assert material_indicator_factors(building, "ODP", directory=saved_epd) == {}


def test_materials_without_the_indicator_are_missing_not_zero(saved_epd, tmp_path):
    catalogue = Catalogue.load()
    building = office_building(catalogue)
    settings = AssessmentSettings.from_building(
        building,
        period_years=50,
        catalogue=catalogue,
        baseline="include",
        include_energy=False,
        material_modules=("A1A3",),
    )
    climate = assess_renovation(building, settings)
    result = assess_indicators(building, settings, ["AP", "PENRT"], directory=saved_epd)
    assert result.indicators == ("AP", "PENRT")
    # The shared results shape, and the same top-level names as the other assessments.
    import epsm_lca

    assert epsm_lca.assess_indicators is assess_indicators
    assert epsm_lca.IndicatorResult is IndicatorResult
    written = result.export(tmp_path / "indicators.csv")
    assert (
        len(written.read_text(encoding="utf-8").splitlines()) == len(result.table()) + 1
    )
    assert not result.complete
    ap = result.result("AP")
    # Boverket materials have climate values only, so AP is missing for them.
    assert any("factor A1A3 is missing" in r for r in ap.baseline.requirements)
    assert f"{SAND_ID}: factor A1A3 is missing" not in ap.baseline.requirements
    sand = [c for c in ap.baseline.contributions if c["material_id"] == SAND_ID]
    mass = sum(
        c["quantity"]
        for c in climate.baseline.contributions
        if c["material_id"] == SAND_ID
    )
    assert sum(c["gwp_kgco2e"] for c in sand) == pytest.approx(mass * 0.004)
    row = result.table()[0]
    assert row["indicator"] == "AP" and row["unit"] == "mol H+ eq"
    assert row["material"] is None and row["missing"] > 0
    # The climate result is untouched by the indicator run.
    assert assess_renovation(building, settings).to_dict() == climate.to_dict()


def test_passed_factors_complete_an_indicator_and_round_trip():
    catalogue = Catalogue.load()
    building = office_building(catalogue)
    settings = AssessmentSettings.from_building(
        building,
        period_years=50,
        catalogue=catalogue,
        baseline="include",
        include_energy=False,
        material_modules=("A1A3",),
    )
    # One test value per material, in a quantity unit the inventory knows.
    given = {}
    for row in building.quantities():
        record = quantity_record(row)
        unit = next(
            unit
            for unit, field in (("kg", "mass_kg"), ("m2", "area_m2"), ("item", "count"))
            if record[field] is not None
        )
        given[record["material_id"]] = {
            "A1A3": EnvironmentalFactor(1e-9, unit, "A1A3", "test value")
        }
    result = assess_indicators(building, settings, "ODP", factors={"ODP": given})
    assert result.complete
    row = result.table()[0]
    assert row["unit"] == "kg CFC 11 eq" and row["total"] > 0 and row["missing"] == 0
    saved = json.loads(json.dumps(result.to_dict()))
    assert IndicatorResult.from_dict(saved) == result
    assert "1 indicators, 1 complete" in repr(result)


def test_energy_without_indicator_factors_is_missing():
    catalogue = Catalogue.load()
    building = office_building(catalogue)
    settings = AssessmentSettings.from_building(
        building, period_years=50, catalogue=catalogue, material_modules=("A1A3",)
    )
    result = assess_indicators(building, settings, ["AP"], factors={"AP": {}})
    assert not result.complete
    with pytest.raises(KeyError, match="was not assessed"):
        result.result("ODP")


def test_unknown_or_repeated_indicators_are_refused():
    settings = AssessmentSettings(50, include_energy=False)
    building = office_building(Catalogue.load())
    with pytest.raises(ValueError, match="Unknown EN 15804 indicator"):
        assess_indicators(building, settings, ["CO2"])
    with pytest.raises(ValueError, match="once"):
        assess_indicators(building, settings, ["AP", "AP"])
