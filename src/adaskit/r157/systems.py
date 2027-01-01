"""Systems under test.

KitDriver closes the loop around this repository's own ACC, LKA and safety
monitor, unchanged, with the same sensor models the SIL campaign uses.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..features import safety_monitor
from ..features.acc import ACCController
from ..features.lka import LKAController
from ..features.safety_monitor import MonitorOutputs, SafetyMonitor
from ..sim.sensors import ModeledSensor
from ..sim.vehicle import Vehicle, VehicleState
from .esmini import Actor, Road

RADAR_RANGE_M = 150.0


@dataclass(frozen=True)
class System:
    key: str
    name: str
    controller: str              # esmini controller that holds the ego
    uses_kit: bool
    odd_floor: bool = True


BASELINE = System("baseline", "No control (holds speed)", "ExternalController", False)
REFERENCE = System("reference", "R157 reference driver (esmini)", "ALKS_R157SM_Controller", False)
KIT = System("kit", "Kit as released", "ExternalController", True)
KIT_NO_FLOOR = System("kit_no_floor", "Kit, speed floor off (diagnostic)", "ExternalController",
                      True, odd_floor=False)
SYSTEMS = [KIT, KIT_NO_FLOOR, REFERENCE]


class _NoFloorMonitor(SafetyMonitor):
    """Same monitor, but the minimum-speed ODD check never trips. Diagnostic use only."""

    def step(self, dt: float, ego_speed: float, *args, **kwargs) -> MonitorOutputs:
        return super().step(dt, max(ego_speed, safety_monitor.ODD_SPEED_MIN), *args, **kwargs)


class KitDriver:
    def __init__(self, ego: Actor, set_speed: float, dt: float, odd_floor: bool, seed: int = 11):
        self.dt = dt
        self.vehicle = Vehicle(VehicleState(ego.x, ego.y, ego.h, ego.speed), dt)
        self.acc = ACCController(set_speed=set_speed)
        self.lka = LKAController()
        self.monitor = SafetyMonitor() if odd_floor else _NoFloorMonitor()
        self._radar_d = ModeledSensor("radar_distance", 50, 60, 0.25, 200, seed=seed)
        self._radar_v = ModeledSensor("radar_rel_speed", 50, 60, 0.15, 200, seed=seed + 1)
        self._cam_off = ModeledSensor("lane_offset", 33, 45, 0.02, 300, seed=seed + 2)
        self._cam_head = ModeledSensor("lane_heading", 33, 45, 0.01, 300, seed=seed + 3)

    def step(self, t: float, ego: Actor, road: Road, gap: float | None,
             lead_speed: float | None) -> MonitorOutputs:
        state = self.vehicle.state
        offset = self._cam_off.sample(t, ego.lane_offset)
        heading = self._cam_head.sample(t, wrap(road.heading - state.heading))
        distance = rel_speed = None
        if gap is not None and lead_speed is not None and gap <= RADAR_RANGE_M:
            distance = self._radar_d.sample(t, gap).value
            rel_speed = self._radar_v.sample(t, lead_speed - state.speed).value
        accel = self.acc.step(state.speed, distance, rel_speed)
        steer = self.lka.step(state.speed, offset.value, heading.value, state.steer_angle,
                              road.curvature)
        out = self.monitor.step(self.dt, state.speed, offset.age_ms, offset.valid, True, accel, steer)
        self.vehicle.step(out.accel_cmd, out.steer_rate_cmd)
        return out


def wrap(angle: float) -> float:
    return (angle + 3.141592653589793) % 6.283185307179586 - 3.141592653589793
