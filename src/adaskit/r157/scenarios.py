"""The 15 scenario templates, and which paragraph each one is judged against."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from . import criteria as c
from .criteria import Run, Verdict


@dataclass(frozen=True)
class AlksScenario:
    id: str
    stem: str
    title: str
    checks: tuple[Callable[[Run], Verdict], ...]
    reference_applies: bool = False   # the regulation's driver model covers this situation

    @property
    def filename(self) -> str:
        return f"alks_scenario_{self.stem}_template.xosc"


_stop = partial(c.no_collision, clause="5.2.4")
_brake = partial(c.no_collision, clause="5.2.5.1")

SCENARIOS = [
    AlksScenario("4.1_1", "4_1_1_free_driving", "Free driving, 5 min on curves", (c.lane_keeping,)),
    AlksScenario("4.1_2", "4_1_2_swerving_lead_vehicle", "Lead vehicle swerving in lane",
                 (c.lane_keeping, c.following_distance)),
    AlksScenario("4.1_3", "4_1_3_side_vehicle", "Truck close beside", (c.lane_keeping,)),
    AlksScenario("4.2_1", "4_2_1_fully_blocking_target", "Pedestrian standing in lane", (_stop,)),
    AlksScenario("4.2_2", "4_2_2_partially_blocking_target", "Pedestrian at lane edge", (_stop,)),
    AlksScenario("4.2_3", "4_2_3_crossing_pedestrian", "Pedestrian crossing at 5 km/h", (c.crossing,)),
    AlksScenario("4.2_4", "4_2_4_multiple_blocking_targets", "Several blocking objects", (_stop,)),
    AlksScenario("4.3_1", "4_3_1_follow_lead_vehicle_comfortable", "Lead with changing speed",
                 (c.following_distance, _brake)),
    AlksScenario("4.3_2", "4_3_2_follow_lead_vehicle_emergency_brake",
                 "Lead emergency brake, 9.81 m/s²", (_brake,), reference_applies=True),
    AlksScenario("4.4_1", "4_4_1_cut_in_no_collision", "Cut-in at 30 m, 20 km/h slower",
                 (c.cut_in,), reference_applies=True),
    AlksScenario("4.4_2", "4_4_2_cut_in_unavoidable_collision", "Cut-in at 10 m, 20 km/h slower",
                 (c.cut_in,), reference_applies=True),
    AlksScenario("4.5_1", "4_5_1_cut_out_fully_blocking", "Lead swerves, reveals pedestrian",
                 (_stop,)),
    AlksScenario("4.5_2", "4_5_2_cut_out_multiple_blocking_targets",
                 "Lead swerves, reveals several objects", (_stop,)),
    AlksScenario("4.6_1", "4_6_1_forward_detection_range", "Forward detection range",
                 (c.sensor_range,)),
    AlksScenario("4.6_2", "4_6_2_lateral_detection_range", "Lateral detection range",
                 (c.sensor_range,)),
]
CUT_IN = next(s for s in SCENARIOS if s.id == "4.4_1")
