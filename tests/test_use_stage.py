"""B1, B2, B3, B5 and B7 per renovation measure and state, checked by hand."""

import json
from dataclasses import replace

import pytest
from epsm_core.measures import apply_candidates
from epsm_data import Catalogue, RenovationCatalogue
from test_renovation_cost import building

from epsm_lca import AssessmentSettings
from epsm_lca.use_stage import (
    UseStageActivity,
    UseStageResult,
    WaterFactor,
    assess_use_stage,
)

WINDOWS = "replace_window.u_0_90"
BETTER_WINDOWS = "replace_window.u_0_76"
WALL = "insulate_wall.stone_wool_200"
SEAL = "seal_envelope.renovated_joints"


@pytest.fixture(scope="module")
def steps():
    library = Catalogue.load()
    renovations = RenovationCatalogue.load(library)
    one = apply_candidates(building(library), renovations.get(WINDOWS))
    two = apply_candidates(one, renovations.get(WALL))
    three = apply_candidates(two, renovations.get(BETTER_WINDOWS))
    return one, two, three


def drivers(building, step, measure):
    stage = building.stages[step - 1]
    return dict(next(q for q in stage.quantities if q.measure_id == measure).drivers)


def declarations(**extra):
    window_care = UseStageActivity(
        "B2", "window_area_m2", 0.5, 20.0, source="Test value", description="Paint"
    )
    return {
        WINDOWS: (window_care,),
        BETTER_WINDOWS: (window_care,),
        WALL: (
            UseStageActivity(
                "B5", "element_area_m2", 2.0, 100.0, interval_years=15, source="Test"
            ),
        ),
        SEAL: (),
        **extra,
    }


def test_yearly_maintenance_and_periodic_refurbishment(steps):
    _, two, _ = steps
    result = assess_use_stage(two, AssessmentSettings(50), declarations())
    window = drivers(two, 1, WINDOWS)["window_area_m2"]
    wall = drivers(two, 2, WALL)["element_area_m2"]
    baseline, first, second = result.table()
    assert baseline["total_kgco2e"] == 0.0 and baseline["status"] == "complete"
    assert first["B2_kgco2e"] == pytest.approx(window * 0.5 * 50)
    assert first["cost"] == pytest.approx(window * 20.0 * 50)
    # Refurbished at years 15, 30 and 45 of 50.
    assert second["B5_kgco2e"] == pytest.approx(wall * 2.0 * 3)
    assert second["total_kgco2e"] == pytest.approx(window * 25 + wall * 6)
    assert second["B7_kgco2e"] == 0.0 and result.complete
    years = [r["year"] for r in result.contributions(2) if r["module"] == "B5"]
    assert years == [15.0, 30.0, 45.0]


def test_dated_steps_count_from_their_year_and_stop_when_removed(steps):
    *_, three = steps
    settings = AssessmentSettings(50, start_year=2027, stage_years=(2027, 2035, 2040))
    result = assess_use_stage(three, settings, declarations())
    old = drivers(three, 1, WINDOWS)["window_area_m2"]
    new = drivers(three, 3, BETTER_WINDOWS)["window_area_m2"]
    last = result.table()[-1]
    # The first windows are in place for 13 years, the new ones for 37.
    assert last["B2_kgco2e"] == pytest.approx(0.5 * (old * 13 + new * 37))
    wall = drivers(three, 2, WALL)["element_area_m2"]
    assert last["B5_kgco2e"] == pytest.approx(wall * 2.0 * 2)  # 2050 and 2065
    calendar = sorted(
        r["calendar_year"] for r in result.contributions(3) if r["module"] == "B5"
    )
    assert calendar == [2050, 2065]
    first_window_years = [
        r["calendar_year"]
        for r in result.contributions(3)
        if r["measure_id"] == WINDOWS
    ]
    assert min(first_window_years) == 2027 and max(first_window_years) == 2039


def test_undeclared_measures_are_missing_and_empty_means_none(steps):
    one, *_ = steps
    activities = declarations()
    del activities[SEAL]
    result = assess_use_stage(one, AssessmentSettings(50), activities, defaults=False)
    row = result.table()[1]
    assert row["status"] == "incomplete" and row["total_kgco2e"] is None
    assert any("no use-stage declaration" in r for r in row["requirements"])
    assert row["B2_kgco2e"] is not None  # what is known is still shown


def test_unknown_cost_keeps_carbon(steps):
    one, *_ = steps
    leak = UseStageActivity("B1", "window_area_m2", 0.1, None, source="Test")
    result = assess_use_stage(
        one, AssessmentSettings(10), declarations(**{WINDOWS: (leak,)})
    )
    row = result.table()[1]
    window = drivers(one, 1, WINDOWS)["window_area_m2"]
    assert row["total_kgco2e"] == pytest.approx(window * 0.1 * 10)
    assert row["cost"] is None and row["status"] == "incomplete"
    assert "Some declared activities have no cost" in row["requirements"]


def test_water_use_per_state_and_discounting(steps):
    one, *_ = steps
    settings = AssessmentSettings(10, start_year=2027, stage_years=(2030,))
    factor = WaterFactor(0.2, 50.0, "Test utility")
    result = assess_use_stage(
        one,
        settings,
        declarations(**{WINDOWS: ()}),
        water={0: 1000.0, 1: 800.0},
        water_factor=factor,
        discount_rate=0.03,
        currency="SEK",
    )
    baseline, first = result.table()
    assert baseline["B7_kgco2e"] == pytest.approx(1000 * 0.2 * 10)
    # Baseline water for 3 years, then the renovated state for 7.
    assert first["B7_kgco2e"] == pytest.approx(0.2 * (1000 * 3 + 800 * 7))
    assert first["cost"] == pytest.approx(50 * (1000 * 3 + 800 * 7))
    expected = sum(50 * (1000 if t <= 3 else 800) / 1.03**t for t in range(1, 11))
    assert first["present_value"] == pytest.approx(expected)
    assert result.currency == "SEK"
    missing = assess_use_stage(
        one, settings, declarations(), water={0: 1000.0}, defaults=False
    )
    assert not missing.complete
    assert "Water factor is required for B7" in missing.table()[0]["requirements"]


def test_round_trip_and_repr(steps):
    one, *_ = steps
    result = assess_use_stage(one, AssessmentSettings(30), declarations())
    saved = json.loads(json.dumps(result.to_dict()))
    assert UseStageResult.from_dict(saved) == result
    assert repr(result).startswith("UseStageResult(steps=1, status='complete'")


def test_declarations_are_checked():
    with pytest.raises(ValueError, match="B4 is replacement"):
        UseStageActivity("B4", "window_area_m2", 1.0, 1.0, source="x")
    with pytest.raises(ValueError, match="Unknown quantity driver"):
        UseStageActivity("B2", "windows", 1.0, 1.0, source="x")
    with pytest.raises(ValueError, match="carbon, cost or both"):
        UseStageActivity("B2", "window_area_m2", None, None, source="x")
    with pytest.raises(ValueError, match="interval must be positive"):
        UseStageActivity(
            "B5", "window_area_m2", 1.0, None, source="x", interval_years=0
        )
    activity = UseStageActivity(
        "B3", "building", 1.0, 2.0, source="x", interval_years=5
    )
    assert UseStageActivity.from_dict(activity.to_dict()) == activity
    assert replace(activity, interval_years=None).times(7.5) == 7.5
    with pytest.raises(ValueError, match="must not be negative"):
        WaterFactor(-1.0, None, "x")


def test_data_defaults_fill_what_is_not_passed(steps):
    lifecycle = pytest.importorskip("epsm_data.lifecycle")
    if not hasattr(lifecycle, "load_use_stage"):
        pytest.skip("epsm_data has no use-stage values")
    one, *_ = steps
    # The seal is declared as needing no care in Data; the windows have no source.
    result = assess_use_stage(one, AssessmentSettings(50), water={0: 1000.0, 1: 1000.0})
    row = result.table()[1]
    assert any(f"{WINDOWS}: no use-stage declaration" in r for r in row["requirements"])
    assert not any(SEAL in r for r in row["requirements"])
    water = [r for r in result.contributions(1) if r["module"] == "B7"]
    assert water[0]["cost"] == pytest.approx(1000 * 46.41)
    assert water[0]["kgco2e"] is None and row["B7_kgco2e"] is None
    assert result.currency == "SEK"
    # A passed declaration replaces Data's.
    mine = assess_use_stage(one, AssessmentSettings(50), {WINDOWS: ()})
    assert not any(WINDOWS in r for r in mine.table()[1]["requirements"])


def test_result_has_the_shared_shape_and_is_exported(steps, tmp_path):
    import epsm_lca

    assert epsm_lca.assess_use_stage is assess_use_stage
    assert epsm_lca.UseStageResult is UseStageResult
    result = assess_use_stage(steps[1], AssessmentSettings(50), declarations())
    path = result.export(tmp_path / "use_stage.csv")
    assert path.read_text(encoding="utf-8").splitlines()[0].startswith("step,")
    with pytest.raises(FileExistsError):
        result.export(path)
    pandas = pytest.importorskip("pandas")
    frame = result.to_dataframe()
    assert isinstance(frame, pandas.DataFrame) and len(frame) == len(result.table())
