# How the UN R157 testing works

UN Regulation No. 157 covers Automated Lane Keeping Systems: L3 highway features
up to 60 km/h in its original version. Annex 5 describes the tests in words. BMW
AG wrote 15 of them as OpenSCENARIO files. This kit plays those files in esmini
with its own controller driving the ego vehicle.

```bash
adaskit r157 --out out/      # first run downloads esmini and the scenarios, about 2 minutes
```

Linux is tested. Windows has a pinned download but has not been tried.

## What is tested

| System | What it is |
|---|---|
| Kit as released | ACC, lane keeping and safety monitor, unchanged |
| Kit, speed floor off | The same code, with only the 8 m/s minimum-speed check disabled. A diagnostic, not a release candidate |
| R157 reference driver | esmini's experimental version of the regulation's driver model, for lead braking and cut-ins only |

A fourth run holds speed and never brakes. It fixes what the regulation demands
in each cut-in and crossing, so all systems are judged against the same facts.

## Pass and fail

| Paragraph | Rule as coded |
|---|---|
| 5.2.1 | The body stays inside the lane markings |
| 5.2.3.3 | Gap is at least speed x time gap from the table, minimum 2 m, while the lead has been steady for 5 s |
| 5.2.4, 5.2.5.1 | No collision with a blocked lane or a braking lead |
| 5.2.5.2 | No collision if the cut-in was visible for 0.72 s and TTC > v_rel / (2 x 6 m/s²) + 0.35 s |
| 5.2.5.3 | No collision with a pedestrian crossing at up to 5 km/h, impact within 0.2 m of the centre plane |
| 5.4.4.1 | After a takeover request, control is kept for at least 10 s |

A scenario fails if any rule fails. Collisions are found by a rotated-box check
and compared with esmini's own count.

## Limits of this evidence

- Default parameters only, plus one 30-point cut-in grid. The full logical scenarios hold many more.
- Object detection is ideal out to 150 m: no missed or false objects. Real radar often struggles with
  stationary objects, so the "floor off" results are optimistic.
- Braking is instant up to the kit's 3.5 m/s² limit. There is no brake build-up, tyre or road model.
- No driver is modelled. After a disengagement nobody takes over, which is what the regulation assumes
  for the 10 s period but not what an L2 system assumes.
- Cut-in visibility counts from the first millimetre of sideways movement. That is the strictest reading.
- Scenarios 4.6_1 and 4.6_2 test sensor range. They are marked not assessed.
- Verdicts for the 11 assessed scenarios outside 4.1_1 and 4.1_3 were the same for 20 other sensor-noise seeds.

## Sources

- Regulation text: UN Regulation No. 157, ECE/TRANS/505/Rev.3/Add.156 (2021)
- Scenarios: [openMSL/sl-3-1-osc-alks-scenarios](https://github.com/openMSL/sl-3-1-osc-alks-scenarios), BMW AG, MPL-2.0. Downloaded, not copied into this repository
- Simulator: [esmini](https://github.com/esmini/esmini), MPL-2.0
