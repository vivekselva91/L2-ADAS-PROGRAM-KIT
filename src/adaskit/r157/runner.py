"""Plays one official scenario against one system and records what happened."""

from __future__ import annotations

import itertools
import math
import shutil
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..features.safety_monitor import SystemMode
from ..sim.vehicle import VehicleState
from .criteria import (
    CUT_IN_REFERENCE_M,
    LANE_WIDTH_M,
    Box,
    Crossing,
    CutIn,
    Run,
    Sample,
    Status,
    Verdict,
    keeps_control,
    overall,
    overlap,
)
from .esmini import Actor, Esmini
from .scenarios import CUT_IN, SCENARIOS, AlksScenario
from .systems import BASELINE, KIT, KIT_NO_FLOOR, REFERENCE, KitDriver, System

DT = 0.02
ACTIVATION_S = 3.0           # the templates switch the ALKS on at 3 s
MOVING_M = 0.001             # sideways travel that counts as visible movement
MIN_INTRUSION_M = 0.05       # an object this far over the marking counts as in the lane

_CATALOG = """<?xml version="1.0" encoding="utf-8"?>
<OpenSCENARIO>
  <FileHeader revMajor="1" revMinor="3" date="2027-01-01T00:00:00"
              description="System under test" author="adaskit"/>
  <Catalog name="controller_catalog">
    <Controller name="ALKSController">
      <Properties>{properties}</Properties>
    </Controller>
  </Catalog>
</OpenSCENARIO>
"""


@dataclass
class Result:
    scenario: AlksScenario
    system: System
    run: Run
    verdicts: list[Verdict]

    @property
    def status(self) -> Status:
        return overall(self.verdicts)


@contextmanager
def workspace(package: Path, system: System) -> Iterator[Path]:
    """A temporary copy of the scenarios with only the ego controller swapped."""
    properties = {"esminiController": system.controller}
    if system is not REFERENCE:
        properties["useGhost"] = "false"
    else:
        properties |= {"model": "ReferenceDriver", "cruise": "true", "logLevel": "0"}
    xml = "".join(f'<Property name="{k}" value="{v}"/>' for k, v in properties.items())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "scenarios"
        shutil.copytree(package, root)
        catalog = root / "catalogs" / "controllers" / "controller_catalog.xosc"
        catalog.write_text(_CATALOG.format(properties=xml), encoding="utf-8")
        yield root


def run_scenario(library: Path, root: Path, scenario: AlksScenario, system: System,
                 facts: Run | None = None, parameters: dict[str, str] | None = None) -> Result:
    """Run one scenario. `facts` is the baseline run that says what the regulation demands."""
    path = root / scenario.filename
    if parameters:
        path = _with_parameters(path, parameters)
    run = Run(scenario.id, system.key, steers=system.uses_kit)
    with Esmini(library, path) as sim:
        _simulate(sim, run, system)
    if facts:
        run.cut_in, run.crossing = facts.cut_in, facts.crossing
    return Result(scenario, system, run, _judge(scenario, run))


def _judge(scenario: AlksScenario, run: Run) -> list[Verdict]:
    verdicts = [check(run) for check in scenario.checks]
    if run.first_disengage_s is not None:
        verdicts.append(keeps_control(run))
    return verdicts


def run_all(library: Path, package: Path) -> list[Result]:
    with workspace(package, BASELINE) as root:
        baseline = [run_scenario(library, root, s, BASELINE) for s in SCENARIOS]
    facts = {r.scenario.id: r.run for r in baseline}
    results = list(baseline)
    for system in (KIT, KIT_NO_FLOOR, REFERENCE):
        with workspace(package, system) as root:
            results += [run_scenario(library, root, s, system, facts[s.id]) for s in SCENARIOS
                        if system is not REFERENCE or s.reference_applies]
    return results


def sweep_cut_in(library: Path, package: Path) -> dict[str, dict[tuple[int, int], Result]]:
    """Cut-in grid at 60 km/h: how much slower the other car is, and how close it cuts in."""
    grid: dict[str, dict[tuple[int, int], Result]] = {}
    for system in (BASELINE, KIT, KIT_NO_FLOOR, REFERENCE):
        cells: dict[tuple[int, int], Result] = {}
        with workspace(package, system) as root:
            for cell in itertools.product(SWEEP_SLOWER_KPH, SWEEP_DISTANCE_M):
                slower, distance = cell
                facts = grid[BASELINE.key][cell].run if grid else None
                cells[cell] = run_scenario(library, root, CUT_IN, system, facts, {
                    "CutInVehicle_RelativeInitSpeed_Ve0_Vo0_kph": f"{-slower}",
                    "CutInVehicle_HeadwayDistanceTrigger_dx0_m": f"{distance}",
                    "CutInVehicle_Acceleration_Target_kph": f"{60 - slower}",
                })
        grid[system.key] = cells
    return grid


SWEEP_SLOWER_KPH = (10, 20, 30, 40, 50)
SWEEP_DISTANCE_M = (10, 20, 30, 40, 50, 60)


def _with_parameters(path: Path, parameters: dict[str, str]) -> Path:
    tree = ET.parse(path)
    wanted = dict(parameters)
    for node in tree.iter("ParameterDeclaration"):
        if node.get("name") in wanted:
            node.set("value", wanted.pop(node.get("name")))
    if wanted:
        raise KeyError(f"{path.name} has no parameter {sorted(wanted)}")
    out = path.with_name(path.stem + "_varied.xosc")
    tree.write(out, encoding="utf-8", xml_declaration=True)
    return out


def _simulate(sim: Esmini, run: Run, system: System) -> None:
    driver: KitDriver | None = None
    hold: VehicleState | None = None
    cut_in = _CutInWatch()
    lane_t = sim.actors()[0].t - sim.actors()[0].lane_offset
    start_t = {a.id: a.t for a in sim.actors()}
    while not sim.finished and run.collision is None:
        t = sim.time
        ego, *others = sim.actors()
        if t >= ACTIVATION_S - 1e-6:
            lead = _nearest_in_lane(ego, others, lane_t)
            gap = lead[1] if lead else None
            lead_speed = _speed_along_lane(lead[0]) if lead else None
            mode = ""
            if system.uses_kit:
                driver = driver or KitDriver(ego, ego.speed, DT, system.odd_floor)
                out = driver.step(t - ACTIVATION_S, ego, sim.road_at(ego.id), gap, lead_speed)
                mode = out.mode.value
                if run.first_disengage_s is None:
                    asked = run.takeover_request_s if run.takeover_request_s is not None else t
                    run.takeover_request_s = asked if out.takeover_request else None
                if out.mode is SystemMode.DISENGAGED and run.first_disengage_s is None:
                    run.first_disengage_s = t
                hold = driver.vehicle.state
            elif system is BASELINE:
                hold = _keep_lane(sim, ego)
            if hold:
                sim.place(ego.id, hold.x, hold.y, hold.heading, hold.speed)
            hit = next((o for o in others if overlap(_box(ego), _box(o))), None)
            impact = max(0.0, ego.speed - _speed_along_lane(hit)) if hit else 0.0
            run.samples.append(Sample(
                t, ego.speed, LANE_WIDTH_M / 2 - abs(ego.lane_offset) - ego.width / 2, gap,
                lead_speed, lead[0].id if lead else None, hit.id if hit else None, impact, mode))
            run.esmini_collision |= sim.collisions(ego.id) > 0
            _watch_side(run, ego, others, lane_t)
            cut_in.update(t, ego, others, lane_t)
            if run.crossing is None:
                run.crossing = _crossing(ego, others, start_t)
        sim.step(DT)
    run.esmini_collision |= sim.collisions(sim.actors()[0].id) > 0
    run.cut_in = cut_in.facts


def _keep_lane(sim: Esmini, ego: Actor) -> VehicleState:
    """Move the baseline ego along its lane at constant speed."""
    road = sim.road_at(ego.id)
    step = ego.speed * DT
    heading = road.heading + road.curvature * step / 2 - 0.5 * ego.lane_offset / max(ego.speed, 1.0)
    return VehicleState(ego.x + step * math.cos(heading), ego.y + step * math.sin(heading),
                        road.heading + road.curvature * step, ego.speed)


def _watch_side(run: Run, ego: Actor, others: list[Actor], lane_t: float) -> None:
    """Closest sideways clearance to an object that stands partly in the ego lane."""
    for o in others:
        half_l, half_w = _half_extents(o)
        along = o.s + o.center_x * math.cos(o.h_road) - ego.s - ego.center_x
        if _intrusion(o, o.t - lane_t) <= 0 or abs(along) > half_l + ego.length / 2:
            continue
        clear = abs(o.t + o.center_x * math.sin(o.h_road) - ego.t) - half_w - ego.width / 2
        if clear > 0 and (run.side_clearance is None or clear < run.side_clearance):
            run.side_clearance, run.pass_speed = clear, ego.speed


def _crossing(ego: Actor, others: list[Actor], start_t: dict[int, float]) -> Crossing | None:
    for o in others:
        moved = abs(o.t - start_t[o.id])
        if moved < 0.05 or abs(math.sin(o.h_road)) < 0.9 or ego.speed < 1.0:
            continue
        lateral = o.speed * math.copysign(1.0, o.t - start_t[o.id])
        return Crossing(o.speed, o.t + lateral * _gap(ego, o) / ego.speed - ego.t)
    return None


class _CutInWatch:
    """Records the facts of paragraph 5.2.5.2 for the first vehicle that enters the lane."""

    def __init__(self) -> None:
        self.facts: CutIn | None = None
        self._start: dict[int, tuple[float, float | None]] = {}

    def update(self, t: float, ego: Actor, others: list[Actor], lane_t: float) -> None:
        for o in others:
            first_t, moving_since = self._start.setdefault(o.id, (o.t, None))
            if moving_since is None and abs(o.t - first_t) > MOVING_M:
                moving_since = t
                self._start[o.id] = (first_t, t)
            started_outside = _intrusion(o, first_t - lane_t) <= 0
            if self.facts or moving_since is None or not started_outside:
                continue
            gap = _gap(ego, o)
            if gap > 0 and _intrusion(o, o.t - lane_t) >= CUT_IN_REFERENCE_M:
                v_rel = ego.speed - _speed_along_lane(o)
                ttc = gap / v_rel if v_rel > 0 else math.inf
                self.facts = CutIn(ttc, v_rel, t - moving_since)


def _half_extents(actor: Actor) -> tuple[float, float]:
    """Half length along the road and half width across it."""
    c, s = abs(math.cos(actor.h_road)), abs(math.sin(actor.h_road))
    return (actor.length * c + actor.width * s) / 2, (actor.length * s + actor.width * c) / 2


def _gap(ego: Actor, other: Actor) -> float:
    """Bumper to bumper along the road."""
    rear = other.s + other.center_x * math.cos(other.h_road) - _half_extents(other)[0]
    return rear - (ego.s + ego.center_x + ego.length / 2)


def _intrusion(actor: Actor, offset: float) -> float:
    """How far the actor's side reaches past the ego lane's marking, in metres."""
    return LANE_WIDTH_M / 2 + _half_extents(actor)[1] - abs(offset)


def _nearest_in_lane(ego: Actor, others: list[Actor], lane_t: float) -> tuple[Actor, float] | None:
    """What a forward radar with lane assignment reports: the closest object ahead in the lane."""
    ahead = [(o, _gap(ego, o)) for o in others if _intrusion(o, o.t - lane_t) > MIN_INTRUSION_M]
    return min((p for p in ahead if p[1] > 0), key=lambda pair: pair[1], default=None)


def _speed_along_lane(actor: Actor) -> float:
    return actor.speed * math.cos(actor.h_road)


def _box(a: Actor) -> Box:
    return Box(a.x + a.center_x * math.cos(a.h), a.y + a.center_x * math.sin(a.h), a.h,
               a.length / 2, a.width / 2)
