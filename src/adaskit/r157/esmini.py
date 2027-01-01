"""Thin ctypes wrapper around the esmini shared library.

Only the calls this campaign needs are bound. esmini plays the official
OpenSCENARIO files; everything that decides pass or fail lives in criteria.py.
"""

from __future__ import annotations

import ctypes as ct
import math
import platform
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing_extensions import Self


class _State(ct.Structure):
    _fields_ = [
        ("id", ct.c_int), ("model_id", ct.c_int), ("ctrl_type", ct.c_int),
        ("timestamp", ct.c_double), ("x", ct.c_double), ("y", ct.c_double), ("z", ct.c_double),
        ("h", ct.c_double), ("p", ct.c_double), ("r", ct.c_double),
        ("roadId", ct.c_uint32), ("junctionId", ct.c_uint32), ("t", ct.c_double),
        ("laneId", ct.c_int), ("laneOffset", ct.c_double), ("s", ct.c_double),
        ("speed", ct.c_double), ("centerOffsetX", ct.c_double), ("centerOffsetY", ct.c_double),
        ("centerOffsetZ", ct.c_double), ("width", ct.c_double), ("length", ct.c_double),
        ("height", ct.c_double), ("objectType", ct.c_int), ("objectCategory", ct.c_int),
        ("wheel_angle", ct.c_double), ("wheel_rot", ct.c_double), ("visibilityMask", ct.c_int),
    ]


class _RoadInfo(ct.Structure):
    _fields_ = [
        ("global_pos", ct.c_double * 3), ("local_pos", ct.c_double * 3),
        ("angle", ct.c_double), ("road_heading", ct.c_double), ("road_pitch", ct.c_double),
        ("road_roll", ct.c_double), ("trail_heading", ct.c_double), ("curvature", ct.c_double),
        ("speed_limit", ct.c_double), ("roadId", ct.c_uint32), ("junctionId", ct.c_uint32),
        ("laneId", ct.c_int), ("laneOffset", ct.c_double), ("s", ct.c_double), ("t", ct.c_double),
        ("_reserve", ct.c_byte * 256),  # later fields are not read
    ]


@dataclass(frozen=True)
class Actor:
    """One object in world and lane coordinates. x, y is the rear-axle reference point."""

    id: int
    x: float
    y: float
    h: float
    h_road: float                # heading relative to the road at the object
    t: float
    s: float
    lane_id: int
    lane_offset: float
    speed: float
    center_x: float
    length: float
    width: float


@dataclass(frozen=True)
class Road:
    heading: float
    curvature: float


class Esmini:
    """One scenario run. Use as a context manager so the library is always closed."""

    def __init__(self, library: Path, scenario: Path) -> None:
        self._lib = ct.CDLL(str(library))
        self._bind()
        self._lib.SE_SetLogFilePath(b"")
        self._lib.SE_SetOption(b"disable_stdout")
        self._lib.SE_CollisionDetection(True)
        if self._lib.SE_Init(str(scenario).encode(), 0, 0, 0, 0) != 0:
            raise RuntimeError(f"esmini could not load {scenario.name}")

    def _bind(self) -> None:
        lib, d, i = self._lib, ct.c_double, ct.c_int
        lib.SE_SetLogFilePath.argtypes = [ct.c_char_p]
        lib.SE_SetLogFilePath.restype = None
        lib.SE_SetOption.argtypes = [ct.c_char_p]
        lib.SE_CollisionDetection.argtypes = [ct.c_bool]
        lib.SE_CollisionDetection.restype = None
        lib.SE_Init.argtypes = [ct.c_char_p, i, i, i, i]
        lib.SE_StepDT.argtypes = [d]
        lib.SE_GetSimulationTime.restype = d
        lib.SE_GetId.argtypes = [i]
        lib.SE_GetObjectState.argtypes = [i, ct.POINTER(_State)]
        lib.SE_GetObjectNumberOfCollisions.argtypes = [i]
        lib.SE_ReportObjectPosXYH.argtypes = [i, d, d, d]
        lib.SE_ReportObjectSpeed.argtypes = [i, d]
        lib.SE_GetRoadInfoAtDistance.argtypes = [i, d, ct.POINTER(_RoadInfo), i, ct.c_bool]
        lib.SE_Close.restype = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._lib.SE_Close()

    @property
    def time(self) -> float:
        return self._lib.SE_GetSimulationTime()

    @property
    def finished(self) -> bool:
        return self._lib.SE_GetQuitFlag() != 0

    def step(self, dt: float) -> None:
        self._lib.SE_StepDT(dt)

    def actors(self) -> list[Actor]:
        out = []
        for index in range(self._lib.SE_GetNumberOfObjects()):
            st = _State()
            self._lib.SE_GetObjectState(self._lib.SE_GetId(index), ct.byref(st))
            relative = math.remainder(st.h - self.road_at(st.id).heading, math.tau)
            out.append(Actor(st.id, st.x, st.y, st.h, relative, st.t, st.s, st.laneId, st.laneOffset,
                             st.speed, st.centerOffsetX, st.length, st.width))
        return out

    def road_at(self, actor_id: int) -> Road:
        info = _RoadInfo()
        self._lib.SE_GetRoadInfoAtDistance(actor_id, 0.1, ct.byref(info), 0, False)
        return Road(info.road_heading, info.curvature)

    def collisions(self, actor_id: int) -> int:
        """esmini's own count, used to cross-check the overlap test in criteria.py."""
        return self._lib.SE_GetObjectNumberOfCollisions(actor_id)

    def place(self, actor_id: int, x: float, y: float, h: float, speed: float) -> None:
        self._lib.SE_ReportObjectPosXYH(actor_id, x, y, h)
        self._lib.SE_ReportObjectSpeed(actor_id, speed)


def library_name() -> str:
    return {"Linux": "libesminiLib.so", "Windows": "esminiLib.dll",
            "Darwin": "libesminiLib.dylib"}.get(platform.system(), "libesminiLib.so")
