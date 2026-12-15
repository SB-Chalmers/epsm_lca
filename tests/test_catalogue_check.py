# SPDX-License-Identifier: MIT
# Copyright (c) 2026 EPSM Development contributors
# License: See LICENSE at the project root.
"""The catalogue check lists what each measure lacks, with the measure it belongs to."""

import pytest
from epsm_data import Catalogue, RenovationCatalogue
from test_renovation import needs_installing_measures
from test_renovation_cost import building, overlay

from epsm_lca import CatalogueCheck, check_catalogue

pytestmark = needs_installing_measures


@pytest.fixture(scope="module")
def check():
    library = Catalogue.load()
    # The overlay prices wall insulation completely and ventilation in part;
    # the bundled prices of other measures are whatever this Data release has.
    renovations = RenovationCatalogue.load(library, costs=overlay())
    from inspect import signature

    from epsm_core.measures import apply_candidates

    sizing = (
        {"design_outdoor_temperature_c": -16.0}
        if "design_outdoor_temperature_c" in signature(apply_candidates).parameters
        else {}
    )
    return renovations, check_catalogue(
        building(library),
        renovations,
        catalogue=library,
        select={"roof_topology": "cold_attic", "ventilation": "S"},
        **sizing,
    )


def test_every_candidate_and_package_has_one_row(check):
    renovations, result = check
    assert isinstance(result, CatalogueCheck)
    rows = {row["id"]: row for row in result.table()}
    expected = {c.candidate_id for c in renovations} | {
        p.package_id for p in getattr(renovations, "packages", ())
    }
    assert set(rows) == expected and len(result.table()) == len(expected)
    for row in rows.values():
        if row["applies"]:
            assert row["carbon"] in {"complete", "incomplete"}
            assert (row["carbon"] == "complete") == (not row["carbon_missing"])
            assert (row["cost"] == "complete") == (not row["cost_missing"])
        else:
            assert row["reason"] and row["carbon"] is None and row["cost"] is None
    assert rows["insulate_wall.stone_wool_200"]["cost"] == "complete"
    assert not rows["seal_envelope.renovated_joints"]["applies"]


def test_gaps_name_the_measure_and_the_kind(check):
    _, result = check
    partial = [g for g in result.gaps("unpriced scope")]
    assert {g["id"] for g in partial} >= {"upgrade_ventilation.ftx_080"}
    assert all(
        "air handling units" in g["missing"]
        for g in partial
        if g["id"].startswith("upgrade_ventilation")
    )
    summary = result.summary()
    assert summary["checked"] == len(result.table())
    assert summary["gaps_by_kind"]["unpriced scope"] == len(partial)
    assert sum(summary["gaps_by_kind"].values()) == len(result.gaps())
    assert not result.complete and "try .table()" in repr(result)
    assert all(g["kind"] != "other" for g in result.gaps()), result.gaps("other")


def test_table_exports_and_bad_input_is_refused(check, tmp_path):
    renovations, result = check
    path = result.export(tmp_path / "gaps.csv")
    text = path.read_text(encoding="utf-8")
    assert "carbon_missing" in text.splitlines()[0]
    assert "insulate_wall.stone_wool_200" in text
    with pytest.raises(ValueError, match="without renovation steps"):
        check_catalogue("building", renovations)


def test_cost_model_prices_what_the_catalogue_does_not():
    renovation = pytest.importorskip("epsm_data.renovation")
    lifecycle = pytest.importorskip("epsm_data.lifecycle")
    if not hasattr(renovation, "load_cost_model") or not hasattr(
        lifecycle, "load_cost_indices"
    ):
        pytest.skip("this Data release has no cost model or price indices")
    from epsm_lca import CostSettings

    library = Catalogue.load()
    renovations = RenovationCatalogue.load(library)
    model = renovation.load_cost_model()
    plain = CostSettings.from_catalogue(renovations, price_year=2026)
    filled = CostSettings.from_catalogue(renovations, price_year=2026, cost_model=model)
    unpriced = [c for c in renovations if c.cost is None]
    assert unpriced, "the catalogue prices everything; pick another case"
    for candidate in renovations:
        key = candidate.candidate_id
        if candidate.cost is not None and candidate.cost.coverage == "complete":
            assert filled.estimates[key] == plain.estimates[key]
        elif key in model.priced():
            expected = model.estimate(candidate).at_price_year(
                2026, lifecycle.load_cost_indices()
            )
            assert filled.estimates[key] == expected
            assert filled.estimates[key].coverage == "complete"
        else:
            assert filled.estimates.get(key) == plain.estimates.get(key)
    result = check_catalogue(
        building(library),
        renovations,
        catalogue=library,
        price_year=2026,
        cost_model=model,
    )
    assert not result.gaps("price") and not result.gaps("unpriced scope")


def test_cost_settings_print_as_one_short_line_with_a_next_step():
    from epsm_lca import CostSettings

    renovations = RenovationCatalogue.load(Catalogue.load())
    catalogue = CostSettings.from_catalogue(
        renovations, period_years=50, discount_rate=0.03
    )
    for settings in (CostSettings({}), catalogue):
        text = repr(settings)
        assert "\n" not in text and len(text) <= 160, text
        assert text.endswith("; try assess_renovation_cost(...))"), text
    assert (
        f"estimates={len(catalogue.estimates)}" in text and "discount_rate=0.03" in text
    )


def test_package_help_names_things_that_exist():
    import epsm_lca

    text = epsm_lca.__doc__
    assert "First steps" in text and "docs/guide.md" in text
    for name in (
        "assess_renovation",
        "assess_renovation_cost",
        "assess_pathway",
        "assess_end_of_life",
        "check_catalogue",
        "AssessmentSettings",
    ):
        assert name in text and hasattr(epsm_lca, name)
