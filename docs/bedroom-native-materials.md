# Current bedroom: native linen and charging lead

The live `/bedroom` workspace now uses the full-detail native-geometry bridge
for preview, manual interaction and the rover display. Its 3,159,025 imported
triangles retain source geometry and map resolution. Eight architectural
surfaces use authored 4K wood/plaster materials; these are appearance choices,
not measured material calibration. The original native JPEG cameras remain
available to the worker. Detailed camera frusta use their native mounts and
projection parameters.

The complete detailed-view sweep passed all 18 movable assets, 12 storage
joints and two lamp controls. Both lamps additionally passed native button
checks and same-pose/camera framebuffer comparisons. Lamp mounts, switch state,
material opacity and emission come from the native model; PBR light intensity
and penumbra remain authored. Evidence is retained in
`runs/bedroom-pbr-assets-browser-v1`, `runs/bedroom-native-switches-browser-v2`
and the native/manual browser receipts referenced by
`assets/room_detail/bedroom-pbr-current.json`.

The former native JPEG presentation is tagged
`archive/rooms/2026-12-11/bedroom-native-renderer`; its locked full-resource
scene pack remains in `runs/archives/bedroom-native-renderer-20261211`.

The current `/bedroom` room, normal `scripts/open-bedroom.sh` launcher and
`python -m roboscenario scene bedroom` command now resolve the same CAD bedroom
with native MuJoCo 4.1.0 material dynamics. There is one public room, with no
version selector. The release is `assets/room_detail/bedroom-material-current.json`;
missing or changed qualification fails explicitly.

The existing CAD bed frame, desk, two bedside tables, dresser and wardrobe are
preserved. Their twelve storage joints use incremental, bounded native forces.
The blue wardrobe cotton linen (`wardrobe-linen`) is now an unpinned 25 × 25
shell, 0.32 × 0.34 m and 43.52 g. It bends, drapes and contacts the shelf, room
and itself. Manual pickup applies at most 1.5 N across seven hem nodes; it does
not pin, weld or directly edit the cloth pose. Poly Haven's CC0 blue terry
surface retains its original color, normal and roughness maps and physical UV
scale. Mechanical properties remain authored, not calibrated cotton measurements.

The phone keeps its detailed handset and USB connector. Its 0.5 m charging lead
uses an 80-element native elastic rod instead of the retired cable plugin. The
first edge is clamped to the handset. Two native point constraints attach the
USB connector; axial connector rotation remains free. Pinned wire mass is merged
into the handset's explicit mass, center of mass and parallel-axis inertia.
Native rod helper bodies contribute about 79 micrograms to the model's body-mass
arrays; independent component checks preserve those native values as well.

Other fabrics, including the jumper, pillows, duvet and folded throw, remain
rigid. Manual object forces do not establish robot grasping. The current rover
view uses the same room model and physically mounted front/wrist cameras.
Arm and finger controls are checked; robot material grasping is not qualified.
This release does not complete room-wide deformable materials or real-time CPU
performance qualification.

## Acceptance evidence

| Check | Retained result |
| --- | --- |
| Linen extraction, unsupported hold and placement; handset/rod handling across three seeds | `runs/bedroom-native-materials-v4/qualification.json` |
| Every other loose asset: 17 independent native pickup/place checks | `runs/bedroom-native-inventory-v2/qualification.json` |
| Twelve individual storage cycles and 36 concurrent cycles across three seeds | `runs/bedroom-native-fixtures-v1/qualification-single-seed.json`, `runs/bedroom-native-fixtures-concurrent-v1/qualification.json` |
| Furniture evidence after the placement correction | `runs/bedroom-native-fixtures-v3/qualification.json` |
| Both light switches and native clock-hand motion | `runs/bedroom-native-switches-v1/qualification.json` |
| Native cloth pixel selection, cameras and detailed snapshots | `runs/bedroom-native-view-v3/qualification.json` |
| Full browser linen, phone and drawer controls | `runs/bedroom-native-browser-v3/evidence.json` |
| Standard published launcher and high-shelf placement through the UI | `runs/bedroom-native-release-v1/browser-standard-launcher/evidence.json` |
| Portable whole model and independently loadable linen/phone components | `runs/bedroom-native-portable-v1/qualification.json` |
| Live publication and read-only main frontend checks | `runs/bedroom-native-release-v1/` |

The rigid placement correction addresses the old controller's 75-step descents,
which were authored at 4 ms and could leave an upper-shelf object held above the
floor at 1 ms. The current worker uses bounded native descent segments with
enough physical time to find support. A failed jumper run and its native-state
probe remain under `runs/bedroom-native-inventory-v1` and
`runs/bedroom-jumper-placement-probe-v1`.

Furniture evidence transfers only after an AST check confines the change to
the rigid placement branch, native XML remains byte-identical, and resets plus
250 native steps are bit-exact across all three seeds. The updated material,
inventory and browser checks run afresh. The transferred receipt describes this
lineage rather than claiming new full furniture cycles.

The room keeps a 1 ms timestep. The retained 2 ms pilot produced 31.6% peak
cloth strain and 3.8 mm overlap despite no native warnings; it was rejected.
See `runs/bedroom-material-timestep-v1`. Engine warnings alone are not acceptance.

The portable current pack has 580 resources, including editable CAD and the
complete terry surface, under `runs/scene-packs/current-bedroom-material-v2`.
The previous rigid-linen/legacy-cable bedroom is retained under
`archive/rooms/2026-12-11/bedroom-rigid-linen`, commit
`f129de28f9e4c856c7ecda4ebf3c160755ca5031`, with complete local resource bytes in
`runs/archives/bedroom-furniture-before-materials-20261211`. The branch, unrelated
changes, saved jobs and earlier experiments were preserved. These checks create
no recorded episodes, datasets or training runs.
