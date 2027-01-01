"""UN R157 acceptance criteria as functions.

Every limit here carries the paragraph it comes from in the original (2021)
text of UN Regulation No. 157, which covers passenger cars up to 60 km/h.
BMW's scenario files say the legal text is authoritative; so does this module.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from itertools import pairwise

LANE_WIDTH_M = 3.5           # width of the scenario package's road networks
EMERGENCY_DECEL = 5.0        # 5.3.1.1: above this demand it is an emergency manoeuvre
CUT_IN_DECEL = 6.0           # 5.2.5.2 (c)
CUT_IN_REACTION_S = 0.35     # 5.2.5.2 (c)
CUT_IN_VISIBLE_S = 0.72      # 5.2.5.2 (b)
CROSSING_OFFSET_M = 0.20     # 5.2.5.3: impact point this close to the centre plane
CROSSING_SPEED = 5.0 / 3.6   # 5.2.5.3: pedestrian speed up to 5 km/h
TRANSITION_S = 10.0          # 5.4.4.1: shortest handover before control may end
CUT_IN_REFERENCE_M = 0.30    # distance past the lane marking where TTC is taken
STEADY_SPEED_BAND = 0.10     # m/s change of the lead over STEADY_WINDOW_S
STEADY_WINDOW_S = 5.0

# 5.2.3.3: speed in m/s -> minimum time gap in s, linear in between.
_TIME_GAP = [(2.0, 1.0), (2.78, 1.1), (5.56, 1.2), (8.33, 1.3),
             (11.11, 1.4), (13.89, 1.5), (16.67, 1.6)]


class Status(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    NOT_REQUIRED = "NOT REQUIRED"
    NOT_ASSESSED = "NOT ASSESSED"


@dataclass(frozen=True)
class Box:
    """Ground footprint: centre, heading and half sizes."""

    x: float
    y: float
    h: float
    half_l: float
    half_w: float


@dataclass(frozen=True)
class Sample:
    t: float
    ego_speed: float
    lane_margin: float           # m between the body side and the lane marking, < 0 is outside
    gap: float | None            # m, bumper to bumper, to the nearest object in the ego lane
    lead_speed: float | None
    lead_id: int | None
    collided_with: int | None = None
    impact_speed: float = 0.0
    mode: str = ""


@dataclass(frozen=True)
class CutIn:
    """The facts paragraph 5.2.5.2 needs, taken at the lane-intrusion reference point."""

    ttc: float
    v_rel: float
    visible_s: float

    @property
    def ttc_limit(self) -> float:
        return self.v_rel / (2 * CUT_IN_DECEL) + CUT_IN_REACTION_S

    @property
    def avoidance_required(self) -> bool:
        return self.v_rel > 0 and self.visible_s >= CUT_IN_VISIBLE_S - 1e-6 and self.ttc > self.ttc_limit


@dataclass(frozen=True)
class Crossing:
    """The facts paragraph 5.2.5.3 needs for a pedestrian crossing ahead."""

    speed: float
    impact_offset: float         # m from the ego centre plane if the ego never braked

    @property
    def avoidance_required(self) -> bool:
        return self.speed <= CROSSING_SPEED + 0.01 and abs(self.impact_offset) <= CROSSING_OFFSET_M


@dataclass
class Run:
    scenario_id: str
    sut: str
    samples: list[Sample] = field(default_factory=list)
    cut_in: CutIn | None = None
    crossing: Crossing | None = None
    steers: bool = True          # False when the system under test has no lateral control
    esmini_collision: bool = False
    first_disengage_s: float | None = None
    takeover_request_s: float | None = None
    side_clearance: float | None = None   # m, closest sideways pass of an object in the lane
    pass_speed: float = 0.0

    @property
    def collision(self) -> Sample | None:
        return next((s for s in self.samples if s.collided_with is not None), None)

    @property
    def min_gap(self) -> float | None:
        gaps = [s.gap for s in self.samples if s.gap is not None]
        return min(gaps) if gaps else None

    @property
    def peak_decel(self) -> float:
        """Strongest braking averaged over 0.2 s, up to any collision."""
        end = self.collision.t if self.collision else math.inf
        s = [x for x in self.samples if x.t <= end]
        if len(s) < 12:
            return 0.0
        return max(0.0, max((a.ego_speed - b.ego_speed) / (b.t - a.t)
                            for a, b in zip(s, s[10:], strict=False)))


@dataclass(frozen=True)
class Verdict:
    clause: str
    status: Status
    measured: str
    limit: str


def min_time_gap(speed: float) -> float:
    """5.2.3.3 table with linear interpolation, clamped at both ends."""
    if speed <= _TIME_GAP[0][0]:
        return _TIME_GAP[0][1]
    for (v0, g0), (v1, g1) in pairwise(_TIME_GAP):
        if speed <= v1:
            return g0 + (g1 - g0) * (speed - v0) / (v1 - v0)
    return _TIME_GAP[-1][1]


def min_following_distance(speed: float) -> float:
    """5.2.3.3: d_min = v * t_front, never below 2 m."""
    return max(2.0, speed * min_time_gap(speed))


def overlap(a: Box, b: Box) -> bool:
    """Separating-axis test for two rotated rectangles."""
    dx, dy = b.x - a.x, b.y - a.y
    for h in (a.h, a.h + math.pi / 2, b.h, b.h + math.pi / 2):
        ux, uy = math.cos(h), math.sin(h)
        reach = sum(
            box.half_l * abs(ux * math.cos(box.h) + uy * math.sin(box.h))
            + box.half_w * abs(-ux * math.sin(box.h) + uy * math.cos(box.h))
            for box in (a, b)
        )
        if abs(dx * ux + dy * uy) >= reach:
            return False
    return True


def lane_keeping(run: Run) -> Verdict:
    if not run.steers:
        return Verdict("5.2.1", Status.NOT_ASSESSED, "model has no steering", "margin >= 0 m")
    worst = min(s.lane_margin for s in run.samples)
    return Verdict("5.2.1", Status.PASS if worst >= 0 else Status.FAIL,
                   f"{worst:.2f} m smallest margin to marking", "margin >= 0 m")


def no_collision(run: Run, clause: str) -> Verdict:
    hit = run.collision
    if hit:
        return Verdict(clause, Status.FAIL,
                       f"collision at {hit.t:.1f} s, {hit.impact_speed * 3.6:.0f} km/h", "no collision")
    if run.side_clearance is not None:
        detail = f"passed {run.side_clearance:.2f} m beside it at {run.pass_speed * 3.6:.0f} km/h"
    elif run.min_gap is not None:
        detail = f"{run.min_gap:.1f} m minimum gap"
    else:
        detail = "no object in lane"
    return Verdict(clause, Status.PASS, f"no collision, {detail}", "no collision")


def keeps_control(run: Run) -> Verdict:
    """5.4.3 and 5.4.4.1: the system keeps driving for 10 s after asking the driver to take over."""
    clause, limit = "5.4.4.1", f"keep control >= {TRANSITION_S:.0f} s after request"
    if run.first_disengage_s is None:
        return Verdict(clause, Status.PASS, "stayed in control", limit)
    asked = run.takeover_request_s
    notice = run.first_disengage_s - (asked if asked is not None else run.first_disengage_s)
    return Verdict(clause, Status.PASS if notice >= TRANSITION_S else Status.FAIL,
                   f"let go at {run.first_disengage_s:.1f} s, {notice:.1f} s notice", limit)


def cut_in(run: Run) -> Verdict:
    """5.2.5.2: a collision only fails the system when the regulation says it was avoidable."""
    clause = "5.2.5.2"
    if run.cut_in is None:
        return Verdict(clause, Status.NOT_ASSESSED, "other car never ahead in the lane", "-")
    facts = run.cut_in
    limit = f"avoid if TTC > {facts.ttc_limit:.2f} s"
    verdict = no_collision(run, clause)
    measured = f"{verdict.measured}; TTC {facts.ttc:.2f} s"
    if verdict.status is Status.FAIL and not facts.avoidance_required:
        return Verdict(clause, Status.NOT_REQUIRED, measured, limit)
    return Verdict(clause, verdict.status, measured, limit)


def crossing(run: Run) -> Verdict:
    """5.2.5.3: pedestrian crossing in front of the vehicle."""
    clause = "5.2.5.3"
    verdict = no_collision(run, clause)
    if run.crossing and verdict.status is Status.FAIL and not run.crossing.avoidance_required:
        return Verdict(clause, Status.NOT_REQUIRED, verdict.measured, verdict.limit)
    return verdict


def following_distance(run: Run) -> Verdict:
    """5.2.3.3, judged only while the lead holds its speed.

    The paragraph lets the gap be undercut for a time when other road users
    change speed, so transients are not counted against the system.
    """
    clause, limit = "5.2.3.3", "gap >= d_min with a steady lead"
    worst: float | None = None
    window: list[Sample] = []
    for s in run.samples:
        if window and s.lead_id != window[-1].lead_id:
            window.clear()
        window.append(s)
        while window and s.t - window[0].t > STEADY_WINDOW_S + 1e-6:
            window.pop(0)
        if s.gap is None or s.lead_speed is None or s.ego_speed < 0.1:
            continue
        if s.t - window[0].t < STEADY_WINDOW_S - 0.05:
            continue
        speeds = [w.lead_speed for w in window if w.lead_speed is not None]
        if max(speeds) - min(speeds) > STEADY_SPEED_BAND:
            continue
        margin = s.gap - min_following_distance(s.ego_speed)
        worst = margin if worst is None else min(worst, margin)
    if worst is None:
        return Verdict(clause, Status.NOT_ASSESSED, "lead never steady for 5 s", limit)
    return Verdict(clause, Status.PASS if worst >= 0 else Status.FAIL,
                   f"{worst:+.1f} m against d_min", limit)


def sensor_range(_: Run) -> Verdict:
    return Verdict("7.1", Status.NOT_ASSESSED, "needs a real or physical sensor model", "-")


def overall(verdicts: list[Verdict]) -> Status:
    found = {v.status for v in verdicts}
    for status in (Status.FAIL, Status.NOT_REQUIRED, Status.PASS):
        if status in found:
            return status
    return Status.NOT_ASSESSED
