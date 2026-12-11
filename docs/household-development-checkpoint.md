# Household environment development checkpoint

11 December 2026. This source checkpoint preserves the household development
that followed the component-platform release: kitchen authoring, furnished
living room and bedroom, CAD furniture and laundry appliances, articulated
storage, mobile-robot controls, native material experiments and browser PBR
presentation. Experimental implementations retain their scope and failure
evidence in the corresponding guides; inclusion in Git is not a qualification
of every control, material model or proposed research capability.

Source geometry and maps under `src/roboscenario/assets` retain their manifests
and the attribution in `NOTICE`. Generated scene packs, native runtime installs,
qualification artifacts, datasets and experiments remain in ignored `runs/`.
They are preserved locally, not included in this source push. Several current
room gates require those exact prepared artifacts; this checkpoint does not
establish fresh-install standalone household-room availability. The existing
workcell installation and generation path remains documented separately.

The new [geometry-bound daylight mode](room-lighting.md) is opt-in and leaves
the locked interactive renderers intact. All three current rooms rendered
successfully at 640 × 480 with 64 samples and denoising:

| Room | Native backend | Retained local image and identity receipt |
| --- | --- | --- |
| Living room | MuJoCo 3.3.1 | `runs/room-lighting-living-v2/{view.png,render.json}` |
| Bedroom | MuJoCo 4.1.0 | `runs/room-lighting-bedroom-v2/{view.png,render.json}` |
| Laundry | MuJoCo 4.1.0 | `runs/room-lighting-laundry-v2/{view.png,render.json}` |

Each render verifies exact native integration-state preservation and retains
scene, source and image hashes. The focused lighting check passed four tests,
including an actual CPU render; the launcher regression passed seven tests with
temporary local socket access. Python compilation, changed lighting-source lint,
shell syntax and whitespace checks passed. Twelve current room HTTP/scene
contract tests and three isolated laundry-latch routing tests passed after
updating stale worker, inventory and installed-renderer assumptions. Source
mesh bytes remain unchanged; Git attributes retain exact resource line endings
and keep large OBJ mesh diffs out of source reviews. These checks do not replace the
existing native contact, manipulation or material qualification receipts.

The broader source regression was checked in two batches: the first reached
163 passes and 50 explicit skips before three stale contract failures; the
remaining batch completed with 291 passes, 30 skips and four failures. All seven
observed failures were resolved and checked individually. These were current
worker/inventory/launcher assumptions, an obsolete clock visual identifier,
optional geometry dependencies and a kitchen fixture contaminated by installed
household PBR releases. The optional signed-distance geometry check passed both
tests in the prepared runtime with `rtree`; it skips explicitly when that optional
dependency is absent. Final focused clock/geometry/latch checks passed five tests
with two skips in the general workbench runtime, and the kitchen render-failure
HTTP regression passed separately. No uninterrupted full-suite rerun is claimed.
The browser GPU-queue unit check also passed; the three new rendered previews
were inspected visually. Existing live-room browser receipts remain separate
from this opt-in render-mode check.
