# Cedar & Sage versus RoboCasa365

These are separate comparisons. A native model that looks right and moves
correctly in the browser is a scene qualification result. It is not evidence
that a policy can complete kitchen chores.

| Dimension | What is verified here | What comparable evidence would need |
|---|---|---|
| Stocked interactive room | Cedar & Sage has 50 stocked objects and seven browser-controlled fixtures. Real joint motion and shelf retention were checked. | Qualify more independent room layouts, robot start poses, and loaded configurations with the same physics checks. |
| Scene generation | The authored matrix compiled 2,500 room/style pairs using 50 authored room recipes and imported styles and many native fixture assets. A subset received physics and scripted drawer checks. | Report distinct geometric layouts, verified layout/object conditions, and task outcomes separately. A compiled pair is not an independent task run. |
| Native tasks | The browser interaction suite exercises joints. The scripted PandaOmron controller opens the top prep drawer in the stocked room. | Independently score picking and placing, articulation, and an ordered task across held-out layouts and object placements. Log failures as well as successes. |
| Policy comparison | These Cedar & Sage results are not policy evaluation on the leaderboard. The scripted controller reads simulator state. | Compare a frozen baseline and our treatment on the official full-horizon Target50 evaluation under matched conditions and with separate reports. |

RoboCasa365 reports 365 tasks across 2,500 kitchen environments, with over
600 hours of human demonstrations and 1,600 hours of synthetic demonstrations.
Its multi-task leaderboard evaluates 50 target tasks and distinguishes atomic,
seen composite and unseen composite skills. Browser controls and privileged
scripted rollouts are not an observation-only policy entry.
[RoboCasa365 paper](https://arxiv.org/abs/2603.04356).
[Official benchmark and submission rules](https://robocasa.ai/leaderboard).

## Same-controller transfer within Cedar & Sage

The same measured-grip controller and drawer-relative base stance that opened
the top drawer on all three stock seeds (1181, 1187, 1193) were tested without
retuning on the middle and bottom drawers. Both scored 0/3. Neither drawer
reached meaningful travel or had fingertip contact with the intended handle.
On seed 1193 the measured initial torso height was already at its lower stop.
A separate 15 mm reset height for the middle drawer on seed 1181 did not
recover contact. This is a reach and approach failure under the tested
controller, not proof the drawers are unreachable with every controller.
The private run receipts are in `runs/cedar-drawer-transfer-v1`.

## Relocated fridge draft

These are historical robot comparisons of the former rear-fridge room and a
separate draft. The interactive flagship now places the refrigerator on the
left wall at `[0.415, -4.05]`, facing the aisle. Its native manual travel,
clearance and stored-object checks are recorded under
`runs/cedar-fridge-redesign`; robot performance in this revision is unqualified.
The original flagship recipe is preserved in
`examples/kitchen-cedar-and-sage-rear-fridge.json`.

The former flagship and a local draft with the fridge rotated toward the
west aisle both settled 50 of 50 objects and passed both sampled storage
door sweeps and the appliance visibility checks at seeds 1181, 1187 and 1193.
At seed 1181, both also passed all 50 isolated simulator pickup-and-release
checks, including withdrawal for all 13 stored items. This checks manual
simulator forces and shelf access. It does not establish better robot access,
so the draft did not replace the flagship. The draft and matched receipts
are under `runs/cedar-fridge-access`.

The new headless robot probe tested the same privileged PandaOmron controller
and fixture-relative stance in both layouts. The center stance was chosen
at seed 1181. Seeds 1187 and 1193 then ran without retuning. This is door
opening from a preset pose, not navigation, object retrieval or learned
policy evaluation.

| Seed | Flagship peak | Relocated draft peak |
|---|---:|---:|
| 1181, stance development | 74.8°, pass | 55.6°, fail |
| 1187, fresh reset | 74.9°, pass | 74.7°, pass |
| 1193, fresh reset | 49.3°, fail | 74.4°, pass |

The offset closer to the handle side failed in both layouts during
development despite verified pad contact. Centering the stance helped, but
the two layouts still fail on different resets. The two fresh resets are
not enough to prefer a layout. Both failures and successes are in
`runs/cedar-fridge-access/robot-v1-centered-comparison.json`.

## Next acceptance test

The fridge-to-shelf development recipe moves the milk away from the
side wall and adds a shallow receiving shelf. All 50 objects still settled
and both sampled storage-door sweeps passed at seeds 1181, 1187 and 1193.
With the door pre-opened, the direct controller retrieved and placed the
carton upright in one of three resets. The guarded approach, which slows the
insertion and withdraws a lifted carton if the arm stalls deep in the
shelf, passed all three without changing the success thresholds. Across those
passes, the full carton cleared the fridge by 47–55 mm at the retrieval
check, and the released carton remained upright and supported on the
receiving shelf for at least 20 control steps.
These are development resets with a privileged controller, not independent
generalization or policy evidence. The paired receipts and failed trials
are in `runs/cedar-fridge-access/fridge-to-shelf-comparison.json`.

Wider shelf variants could block the robot pedestal or the door sweep.
Even the physically clear shelf affects the robot's handle approach. The
closed-door trial did not reach the opening threshold with this shelf fitted,
so the opening and transfer results cannot be combined into an end-to-end
success.

After qualifying the complete open, retrieve and place sequence, repeat it
with a different fixture in another room. A laundry room with
a front-loading door and a basket would be a first test of transfer. Use a
rigid object before making any claim about cloth handling. Include closing
the loaded fixture and score those steps independently. Keep UI interaction,
scripted physical success, learned-policy success, and official evaluation
separate.
Existing attributed upstream assets are a starting point, not evidence of
independently authored asset parity.

[Native room qualification and run history](kitchen-suites.md)
