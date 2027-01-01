"""UN R157 criteria tests. Only the last two need esmini; they skip when it is absent."""

import json
import math
from pathlib import Path

import pytest

from adaskit.r157 import criteria as c
from adaskit.r157.criteria import Box, Crossing, CutIn, Run, Sample, Status
from adaskit.r157.runner import run_scenario, workspace
from adaskit.r157.scenarios import SCENARIOS
from adaskit.r157.systems import KIT, KIT_NO_FLOOR
from adaskit.r157.tools import ensure

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".r157"


def _run(samples=(), **kwargs) -> Run:
    return Run("x", "kit", list(samples), **kwargs)


def _sample(t=0.0, speed=10.0, margin=0.5, gap=50.0, lead=10.0, hit=None) -> Sample:
    return Sample(t, speed, margin, gap, lead, 1, hit, speed if hit else 0.0)


@pytest.mark.parametrize(("kph", "distance"), [
    (7.2, 2.0), (10, 3.1), (20, 6.7), (30, 10.8), (40, 15.6), (50, 20.8), (60, 26.7)])
def test_following_distance_matches_the_regulation_table(kph, distance):
    assert c.min_following_distance(kph / 3.6) == pytest.approx(distance, abs=0.06)


def test_following_distance_never_below_two_metres():
    assert c.min_following_distance(0.5) == 2.0


def test_cut_in_limit_and_duty_to_avoid():
    facts = CutIn(ttc=1.0, v_rel=6.0, visible_s=1.0)
    assert facts.ttc_limit == pytest.approx(0.85)
    assert facts.avoidance_required
    assert not CutIn(ttc=0.8, v_rel=6.0, visible_s=1.0).avoidance_required
    assert not CutIn(ttc=1.0, v_rel=6.0, visible_s=0.5).avoidance_required


def test_collision_only_fails_a_cut_in_when_avoidance_was_required():
    crash = [_sample(hit=1)]
    assert c.cut_in(_run(crash, cut_in=CutIn(5.0, 6.0, 1.0))).status is Status.FAIL
    assert c.cut_in(_run(crash, cut_in=CutIn(0.2, 6.0, 1.0))).status is Status.NOT_REQUIRED


def test_crossing_conditions():
    assert Crossing(5 / 3.6, 0.1).avoidance_required
    assert not Crossing(5 / 3.6, 0.5).avoidance_required
    assert not Crossing(7 / 3.6, 0.0).avoidance_required


def test_lane_keeping_fails_outside_the_marking_and_skips_models_without_steering():
    assert c.lane_keeping(_run([_sample(margin=-0.01)])).status is Status.FAIL
    assert c.lane_keeping(_run([_sample(margin=-0.01)], steers=False)).status is Status.NOT_ASSESSED


def test_letting_go_without_notice_fails():
    assert c.keeps_control(_run(first_disengage_s=8.0, takeover_request_s=8.0)).status is Status.FAIL
    assert c.keeps_control(_run(first_disengage_s=18.0, takeover_request_s=8.0)).status is Status.PASS
    assert c.keeps_control(_run()).status is Status.PASS


def test_following_distance_ignores_transients_but_not_a_steady_short_gap():
    steady = [_sample(t=i * 0.1, gap=5.0) for i in range(80)]
    changing = [_sample(t=i * 0.1, gap=5.0, lead=10.0 - i * 0.05) for i in range(80)]
    assert c.following_distance(_run(steady)).status is Status.FAIL
    assert c.following_distance(_run(changing)).status is Status.NOT_ASSESSED


def test_overlap_handles_rotation():
    car = Box(0, 0, 0, 2.5, 1.0)
    assert c.overlap(car, Box(3.0, 0, math.pi / 2, 2.5, 1.0))
    assert not c.overlap(car, Box(3.6, 0, math.pi / 2, 2.5, 1.0))


def test_any_failure_decides_the_scenario():
    passed = c.Verdict("a", Status.PASS, "", "")
    failed = c.Verdict("b", Status.FAIL, "", "")
    assert c.overall([passed, failed]) is Status.FAIL


def test_committed_summary_covers_every_scenario():
    summary = json.loads((ROOT / "docs" / "r157-summary.json").read_text(encoding="utf-8"))
    for system in (KIT, KIT_NO_FLOOR):
        assert {s.id for s in SCENARIOS} <= set(summary[system.key])


needs_esmini = pytest.mark.skipif(not CACHE.exists(), reason="run `adaskit r157` once first")
EMERGENCY_BRAKE = next(s for s in SCENARIOS if s.id == "4.3_2")


@needs_esmini
@pytest.mark.parametrize(("system", "status"), [(KIT, Status.FAIL), (KIT_NO_FLOOR, Status.PASS)])
def test_speed_floor_decides_the_emergency_brake_scenario(system, status):
    library, package = ensure(CACHE)
    with workspace(package, system) as root:
        result = run_scenario(library, root, EMERGENCY_BRAKE, system)
    assert result.status is status
    assert bool(result.run.collision) == result.run.esmini_collision
