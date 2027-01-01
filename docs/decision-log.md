# Decision log

Decisions that changed scope, design or acceptance criteria. Each entry records
what was decided, why, and what it cost, so a later reviewer does not have to
reconstruct the reasoning from commit history.

---

## DEC-001 — Safety authority lives in the monitor, not the features

**Date:** 2026-02-10 · **Status:** Accepted · **Owner:** Program

**Context.** ACC and LKA both need bounded output. The bounds could live inside
each controller or in a separate element.

**Decision.** The safety monitor owns every limit derived from a safety goal.
ACC and LKA apply their own bounds for comfort, but the monitor re-applies them
on every path including degraded modes.

**Consequence.** The comfort functions can be argued at QM while the monitor
carries ASIL-B. The bounds are duplicated, which is intentional: a test that
removes the controller bound must still pass.

---

## DEC-002 — Lane-signal timeout budgeted at 250 ms, not 300 ms

**Date:** 2026-02-18 · **Status:** Accepted · **Owner:** Systems

**Context.** SYS-REQ-005 requires lateral disengagement within 300 ms of lane
signal loss. The first implementation used a 300 ms monitor timeout and measured
360 ms end to end, failing SCN-005.

**Decision.** Budget the monitor timeout at 250 ms so camera transport latency
(~45 ms) fits inside the requirement rather than on top of it.

**Consequence.** Measured disengage is now 300 ms. The requirement is met
end to end rather than at the monitor boundary. Nuisance disengagement risk
rises slightly on marginal lane markings; accepted pending fleet data.

---

## DEC-003 — ODD floor interaction during hard braking, left open

**Date:** 2026-02-20 · **Status:** Open · **Owner:** Systems / Safety

**Context.** During validation, a lead vehicle braking from 28 m/s to 4 m/s drove
the ego below the 8 m/s ODD floor. The monitor latched DISENGAGED per
SYS-REQ-009, zeroed the acceleration command, and the simulated ego closed on
the lead with no driver intervention modelled.

**Root cause.** Two requirements are individually correct and jointly wrong.
SYS-REQ-009 disengages outside the ODD; SYS-REQ-003 requires the system to keep
a safe distance. Neither says what happens when the ODD exit is *caused by* the
braking event the system is responding to.

**Decision.** Scope the current release to an ODD floor of 8 m/s and document the
limitation. SCN-003 was retargeted to a 28 -> 16 m/s brake so it measures braking
authority; SCN-007 covers the ODD handover separately.

**Follow-up.** A stop-and-go extension needs a new requirement covering handover
during active deceleration, with a hold-brake behaviour until the driver responds.
Tracked for the next vehicle line. This is exactly the kind of finding that should
feed back into the product rather than be patched per OEM.

---

## DEC-004 — Lateral gains tuned by sweep, not by feel

**Date:** 2026-02-22 · **Status:** Accepted · **Owner:** Development

**Context.** The initial gains held 0.69 m of lateral deviation on a 300 m curve
against a 0.30 m requirement. Raising the cross-track gain to 2.6 made it worse:
the loop went unstable and diverged to 885 m.

**Decision.** Sweep the three gains against SCN-004 and select on measured
deviation with steering-rate margin as the tie-breaker. Selected 0.20 / 1.20 /
3.00, giving 0.11 m deviation at a 0.19 rad/s peak rate.

**Consequence.** Lateral accuracy passes with margin, and peak steering rate sits
well under the 0.35 rad/s driver-override limit from SG-002.

---

## DEC-005 — ASIL mismatch between safety goals and requirements

**Date:** 2026-02-24 · **Status:** Accepted · **Owner:** Safety

**Context.** The requirements were hand-labelled ASIL-B during drafting. Once the
HARA derived its ratings from the S/E/C table, three safety goals came out higher
than the requirements carrying them: SG-001 and SG-002 at ASIL-C, SG-004 and
SG-005 at ASIL-D.

**Root cause.** The ratings were typed in before the hazard analysis was complete
and never revisited. Nothing in the process compared the two, which is exactly the
kind of gap that survives to an assessment because both documents look finished.

**Decision.** Raise SYS-REQ-003 and SYS-REQ-006 to ASIL-D, and SYS-REQ-007 and
SYS-REQ-008 to ASIL-C, matching their goals. Add GATE-06 so the gate fails
whenever a requirement sits below the goal it carries.

**Consequence.** The inconsistency cannot reappear silently. If a future change
lowers a requirement or a HARA revision raises a goal, CI blocks the release.
ASIL decomposition remains available later, but it needs written rationale rather
than a quiet downgrade.

---

## DEC-006 — UN R157 scenarios show what the ODD floor costs

**Date:** 2027-01-01 · **Status:** Open · **Owner:** Systems / Safety

**Context.** DEC-003 left the 8 m/s ODD floor open. The kit was run against the 15
official UN R157 (ALKS) scenario templates to see how much it matters.

**Finding 1: one check causes seven of eight failures.** The kit as released passes 5,
fails 8, and 2 need a sensor model. With only the speed floor disabled it passes 12 and
fails 1. In all seven cases the monitor releases braking and steering at 8 m/s in the
middle of braking for an obstacle, with no notice to the driver. R157 asks for at least 10 s.

**Finding 2: steering is frozen, not centred.** On disengagement the steering rate goes to
zero, so the last steering angle stays. In scenario 4.4_2 the car misses the cut-in
vehicle, then drifts out of its lane.

**Finding 3: the crossing pedestrian is a different problem.** Scenario 4.2_3 fails with and
without the floor, at 41 km/h. The ACC only reacts to an object already in the lane.
That leaves about 22 m; stopping from 60 km/h at 3.5 m/s² takes about 40 m.

**Decision.** Keep the release scope and the gate unchanged. R157 is an L3 regulation and is
not a release criterion for this L2 feature. Record the results as a regression baseline.

**Follow-up.** (a) Hold braking through an ODD exit caused by braking, as DEC-003 proposed.
(b) Define steering behaviour at disengagement. (c) Any L3 step needs pedestrian prediction
and more braking authority, with a new HARA.
