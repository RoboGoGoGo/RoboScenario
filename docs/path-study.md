# Can a controller learn from the sampled paths?

A small controller trained on Python-generated Panda demonstrations
completed **71 of 72 movement requests** and **36 of 36 hold requests**
on held-out simulated layouts. The missed transfer lifted, released and
settled the mug but placed it 21.2 mm from its destination. Success
requires less than 20 mm. Both sampled demonstrations for that layout
succeeded. The failure is in the learned controller.

This is a check of the data and camera setup. RoboPolicy predicted one
92-step plan from the initial camera images, the initial tool position
and a short instruction. It used colour features, linear regression and
a fixed instruction vocabulary. It could combine familiar words in a
reserved pairing. It could not make visual corrections once it started
moving. The experiment covers one arm, three scripted tasks and one
simulator. It gives no estimate of performance with arbitrary language,
other robots or real cameras.

## What was generated

For each layout, the [Python script](../examples/generate_paths.py)
ran each movement twice and a hold once. It varied approach, lift,
grip and route for transfers, and push timing and lateral offset for
drawers. The scripted teacher knew the geometry. The model could
access only the selected observations and training commands.

| Task | Layouts for train / development / test | Episodes | Eligible for training | Pairs compared | Median peak separation |
| --- | ---: | ---: | ---: | ---: | ---: |
| Two packages and two destinations | 64 / 8 / 12 | 756 | 448 | 192 | 17.1 mm |
| Three mug meshes | 72 / 0 / 12 | 252 | 216 | 72 | 17.2 mm |
| Close and release a drawer | 36 / 0 / 12 | 144 | 108 | 36 | 2.3 mm |

All 1,152 sampled trials passed their physical checks and replayed
exactly. They contain 107,136 observations per camera at 96 × 96 pixels.
The 772 eligible episodes supply 71,024 action labels. Each control
covers 40 ms with 20 physics steps. No eligible movement repeated the
same command sequence within its layout and goal. The
[separation statistic](vla.md#check-whether-the-sampled-routes-differ)
compares measured tool motion. Some drawer routes were nearly identical,
with as little as 0.02 mm peak separation.

The split and **green package → orange target** exclusion were set before
fitting. The training reader omitted that pairing on every layout. All
test commands started from restored simulator states. We checked the
initial robot and object states against the original recordings on all
216 layouts. Matching included camera observations when geometry was
unchanged. Each controller ran once per held-out instruction and layout
regardless of how many teacher paths were available.

## Does camera placement matter?

We first collected reference paths with one teacher motion per goal.
That collection also included physical controls such as weak grasps and
drawer overtravel. Of 984 attempts, 300 failed and 472 were eligible for
training after all exclusions. Each row below is a separate fit on the
same eligible examples. The drawer here has a moving front without a
stationary cabinet.

| Input images | Familiar package goals | Reserved goal | Mug | Drawer | Hold |
| --- | ---: | ---: | ---: | ---: | ---: |
| None | 0/36 | 0/12 | 4/12 | 4/12 | 36/36 |
| Front | 36/36 | 12/12 | 12/12 | 8/12 | 36/36 |
| Wrist | 36/36 | 11/12 | 12/12 | 8/12 | 36/36 |
| Both | 36/36 | 12/12 | 12/12 | 8/12 | 36/36 |

For the drawer, two different opening distances can put the front
in the same place. The hand then needs a different push even if
the visible front looks identical. Adding the fixed cabinet gives
the front camera a reference. All 96 reference close and hold paths
retained identical commands, joint positions, velocities and tool
positions with the cabinet present.

| Drawer inputs | No cabinet | With cabinet | Add cabinet on replay | Remove cabinet on replay |
| --- | ---: | ---: | ---: | ---: |
| None | 4/12 | 3/12 | 3/12 | 4/12 |
| Front | 8/12 | 12/12 | 7/12 | 12/12 |
| Wrist | 8/12 | 7/12 | 7/12 | 8/12 |
| Both | 8/12 | 12/12 | 7/12 | 12/12 |

Adding a collider can change physical outcomes. The last two columns
are a follow-up check using 96 unchanged saved command sequences with
the other geometry. For example, the same push on layout 34038 raised
peak mean load from 11.1 N to 31.7 N, above the 25 N scoring cutoff.
These columns involve no refitting. All 12 drawer holds passed in
each regular evaluation.

For this setup, keep the cabinet in view and record both cameras.
Front alone performed as well as the pair on the reference paths.
The sampled-path model with both cameras and the cabinet passed
48/48 package transfers, 11/12 mug moves and 12/12 drawer pushes.
There is no demonstrated gain from collecting more paths here.
The teacher, number of movements and weighting of holds all changed.
There were only 12 test layouts per task.

## Reproduce the sampled-path run

Start in the RoboScenario checkout inside the parent repository.
Set `LIBERO_ASSETS` to the local LIBERO assets directory containing
`turbosquid_objects` and `articulated_objects`. The
[package-only example](vla.md#generate-paths-in-python) needs no
external meshes. These commands use fresh output directories.

```sh
data=runs/workspace/vla
objects="$LIBERO_ASSETS/turbosquid_objects"
xml="$LIBERO_ASSETS/articulated_objects/white_cabinet.xml"
./roboscenario python examples/generate_paths.py "$data/sampled-transfer-32000" \
  --seed 32000 --train 64 --development 8 --test 12 --paths 2 --workers 5
./roboscenario python examples/generate_paths.py "$data/sampled-mug-32000" \
  --task mug --seed 33000 --train 72 --test 12 --paths 2 --asset "$objects" --workers 5
./roboscenario python examples/generate_paths.py "$data/sampled-drawer-32000" \
  --task drawer --seed 34000 --train 36 --test 12 --paths 2 --asset "$xml" --workers 5
./roboscenario vla diversity "$data/sampled-transfer-32000"
```

Fitting is optional. These commands use the sibling
[RoboPolicy example](https://github.com/RoboGoGoGo/RoboPolicy/blob/15b5de1c72192488e3541312736f688b780d5e7a/docs/path-bc.md).
The verification step predicts the controls again and checks physics,
observations and outcomes on replay.

```sh
export PYTHONPATH="$PWD/../robopolicy/src"
export OPENBLAS_NUM_THREADS=1
model=runs/models/sampled-paired-32000.json
./roboscenario python -m robopolicy.path_bc fit "$model" \
  "$data/sampled-transfer-32000" "$data/sampled-mug-32000" "$data/sampled-drawer-32000" \
  --views front wrist

check_sampled_policy() {
  dataset="$data/sampled-$1-32000"
  run="runs/workspace/policies/$2-sampled-paired-32000"
  shift 2
  ./roboscenario python -m robopolicy.path_bc evaluate "$model" "$dataset" "$run" --workers 5 "$@" &&
    ./roboscenario python -m robopolicy.path_bc verify "$model" "$dataset" "$run" --workers 5 "$@"
}
check_sampled_policy transfer package
check_sampled_policy mug mug --asset "$objects"
check_sampled_policy drawer drawer --asset "$xml"
```

In the workspace, open `sampled-mug-32000`. Select the learned
controller and layout 33082. Switch back to **Recorded paths** to
compare. Use **Path → Download Python** to try a different continuation.
Treat this layout as an inspected example for future development.
Choose new unseen layouts before evaluating changes.

### Reference comparisons

To recreate the first table of camera results, collect the original
single-path teachers with the same layouts. The mug collector counts
layouts per mesh. Use the asset variables and `data` directory above.

```sh
source_dir=runs/vla-source
./roboscenario panda collect "$source_dir/learn-package-32000" \
  --seed 32000 --train 64 --development 8 --test 12 --size 96 --workers 5 \
  --two-packages --compliant-pads --reserve-goal green-orange
./roboscenario panda-mug "$objects" "$source_dir/learn-mug-32000" \
  --seed 33000 --train 24 --test 4 --workers 5
./roboscenario panda-drawer "$xml" "$source_dir/learn-drawer-32000" \
  --seed 34000 --train 36 --test 12 --workers 5

export_reference_recording() {
  input="$source_dir/learn-$1-32000"
  output="$data/learn-$1-32000"
  shift
  ./roboscenario vla export "$input" "$output" --workers 5 "$@" &&
    ./roboscenario vla audit "$input" "$output" --workers 5 "$@"
}
export_reference_recording package
export_reference_recording mug --asset "$objects"
export_reference_recording drawer --asset "$xml"
```

Fit on the three `learn-` exports in package, mug, drawer order. Use
fresh checkpoint names and select `--blind`, `--views front`,
`--views wrist` or `--views front wrist`. Supply the corresponding
`--source` directory to RoboPolicy's `evaluate` and `verify` commands.
For the cabinet condition substitute this dataset for the drawer,
fit each camera choice again and evaluate only the drawer. A Python
path dataset does not need `--source`.

```python
import os
from pathlib import Path
from roboscenario import audit_paths, generate_paths

def reference(scene, seed):
    scene.follow(scene.reference_path())

xml = Path(os.environ["LIBERO_ASSETS"]) / "articulated_objects/white_cabinet.xml"
folder = "runs/workspace/vla/learn-cabinet-32000"
summary = generate_paths(folder, task="drawer", asset=xml, seed=34000,
                         train=36, test=12, paths=1, program=reference)
assert audit_paths(folder, asset=xml) == summary
```

To check the effect of collision geometry on a saved closure, use
`PandaScene(task="drawer", asset=xml, seed=layout_seed, cabinet=include_base)`
and call `scene.follow(actions)` with the exact downloaded controls.
Compare `scene.score()` for the two values of `include_base`. The
reported follow-up did this for every closure from all eight fits.

## Evidence

The [run summary](path-study.json) lists split sizes, source revisions,
dataset and checkpoint digests, per-instruction counts, failed layout IDs
and the follow-up drawer checks. The arrays under `passed_and_total`
give successes followed by attempts. All 636 policy trials across the
nine fits were verified, including 92 physical failures and zero
execution errors. The geometry follow-up is separate. The raw data,
checkpoints and LIBERO assets remain local. Digests identify these
particular files and can change across environments.
