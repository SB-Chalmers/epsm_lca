"""Installations counted per kW of rated capacity, such as heat pumps."""

from types import SimpleNamespace as NS

import pytest

from epsm_lca.assessment import material_impact, quantity_record
from epsm_lca.renovation_result import aggregate_quantities


def heat_pump(capacity=26.0, occurrence="hp"):
    return NS(
        occurrence_id=occurrence,
        material_id="heat_pump.air_water_unit",
        material_name="Air-to-water heat pump",
        element_id="installation.hp",
        component_id=occurrence,
        layer_id="installation",
        role="installation",
        kind="installation",
        area_m2=None,
        volume_m3=None,
        mass_kg=None,
        count=None,
        capacity_kw=capacity,
        factor_refs={},
    )


def test_quantity_records_and_groups_keep_capacity():
    record = quantity_record(heat_pump())
    assert record["capacity_kw"] == 26.0
    groups = aggregate_quantities([record, quantity_record(heat_pump(4.0, "hp2"))])
    assert groups[0]["capacity_kw"] == 30.0
    assert (
        aggregate_quantities([record, quantity_record(heat_pump(None, "x"))])[0][
            "capacity_kw"
        ]
        is None
    )


def test_a_per_kw_factor_applies_to_capacity_and_missing_capacity_is_incomplete():
    factor = NS(value=150.0, unit="kW", source="test", module="A1-A3")
    settings = NS(
        material_modules=("A1-A3",),
        material_factors={"heat_pump.air_water_unit": {"A1-A3": factor}},
    )
    total, missing, contributions = material_impact([heat_pump()], [], settings)
    assert missing == ()
    assert total == pytest.approx(26.0 * 150.0)
    assert contributions[0]["unit"] == "kW"
    total, missing, _ = material_impact([heat_pump(None)], [], settings)
    assert total is None
    assert any("capacity_kw" in reason for reason in missing)
