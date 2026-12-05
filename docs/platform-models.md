# Component platform and provider contracts

RoboScenario describes worlds, tasks and executable generation jobs with versioned
JSON. Installed providers implement the native execution. The registry resolves
references and rejects unsupported combinations before starting a simulator.

## Models and responsibilities

| Model       | Describes                                                                         | Execution boundary                                                          |
| ----------- | --------------------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| Environment | Frames, gravity, workspace, room and native scene identity                        | Binding must construct that scene                                           |
| Robot       | Native model, arms, joints and control capabilities                               | Binding must implement its controller and mounting                          |
| Sensor rig  | Named streams, modality, rate, encoding, pose and calibration                     | Native camera names must match; unknown calibration is `null`               |
| Asset       | Physical object kind, geometry/source identity and capabilities                   | Binding must construct the geometry; instances provide placement/properties |
| Task        | Instruction, roles and physical success evaluator                                 | Defines what succeeds                                                       |
| Skill       | Reusable operation, required capabilities and argument schema                     | Binding supplies the controller implementation                              |
| Program     | Task reference and ordered actor/skill/argument steps, or native teacher identity | Defines how the robot attempts the task                                     |
| Binding     | Explicit supported components, formats, evaluators and runtime limits             | Installed Python driver executes the pairing                                |
| Scenario    | Reusable composition and generation defaults                                      | Catalog template; contains no recordings                                    |

The SDK owns `roboscenario-component-v1`, `roboscenario-composition-v1` and
`roboscenario-generation-v1` schemas. A reference has `kind`, `id`, `version` and
`sha256`. IDs are namespaced strings; the hash covers canonical JSON. Changed
content cannot be substituted under an old reference.

A composition selects an environment, named robot actors, a sensor rig, asset
instances, a task, a program and a binding. Instance poses name a coordinate
frame, use meters and XYZW quaternions. Inline Task and Program definitions allow
browser-authored work without installing a Python package; they cannot override
installed definitions. Executable code always comes from installed providers.

A generation job adds disjoint training/validation seeds, camera size and a
bounded control-step budget. Its `roboscenario-resolution-v1` lock records the
composition, transitive component references, schema identity and provider source
hashes. Changing provider code requires an application restart and a new lock.
Hashes establish identity and detect changes; they are not publisher signatures.

## Use and storage

```sh
./roboscenario components --kind robot
./roboscenario resolve examples/components/panda-workcell.json
./roboscenario generate --config examples/components/panda-workcell.json \
  --output runs/component-workcell --report
```

In the browser, **Scenario components** shows provider-derived environment,
robot, rig and program choices. **Save scenario JSON** saves the resolved job,
including seeds and lock. **Load scenario JSON** restores a composition or job;
install its provider first. Editing a program produces new hashed definitions.

Keep reusable JSON in your project, for example `scenarios/`. Commit definitions
and provider code that you want to reproduce. Keep generated data under ignored
`runs/` or a chosen external workspace. The default browser workspace is
`runs/workspace/` in a checkout, or `~/.local/share/roboscenario/` when installed.
It contains `jobs/<id>/data/`, logs and separate managed runtime environments.
Existing recordings and experiments are not rewritten during resolution.

Each generated dataset retains `scenario.json`, `provenance.json`, summary,
episode archives and `dataset.json` after export. Provenance includes the exact
component/provider resolution. Export the dataset ZIP for RoboGoGoGo; RoboPolicy
loads the same dataset/episode contracts. Reading data and checking portable
provenance do not require installing the original authoring provider. Recreating
the environment requires its native environment plugin and dependencies.

## Add a provider

See the complete [independent provider example](../examples/component-provider/README.md).
A package declares this entry point:

```toml
[project.entry-points."roboscenario.providers"]
my-workcell = "my_provider:provide"
```

`provide()` returns `roboscenario.platform.Provider` with a unique ID/version,
component definitions, binding-ID-to-driver map and named implementation source
files. A driver implements `validate(resolved)`, `task_config(resolved, request)`,
`make_binding(resolved, request)` and `behavior_parameters(resolved, seed)`.
A binding that enables the current program editor also implements
`editor_program(resolved)` to return the existing composer format. Other bindings
leave `presentation.program_editor` false.
The binding returns the existing native adapter/behavior/observation interfaces;
no second recorder or learner is needed. Simulator imports belong in execution,
not provider discovery. A new native geometry, robot, sensor or simulator needs
an implementation, not just a JSON card.

Install into the app interpreter and restart. The registry discovers entry points
without editing the catalog. Only providers used by a job are forwarded from
already-installed package origins into its owned managed simulator profile.
Scenario JSON cannot request arbitrary package installation. Providers are trusted
Python code: review packages before installing them.

## Implemented pairings and compatibility

The built-in provider publishes **65 components and seven scenario templates**:
Panda composer, pick/place, lift, coordinated two-Panda pot lift, and three
ManiSkill Panda teachers. The independently installed example adds five components
and one template. It supplies a warehouse environment, task, four-step program
and native binding using the existing Panda driver. It is an extension test,
not a new simulator integration.

Task and Program can vary independently when the native evaluator supports it.
The example task checks final red-block placement and green-block pushing from
physical state/history, independently of teacher step completion. A program may
include or omit an initial reach while retaining that task identity. Legacy
composer tasks retain their ordered physical evaluator. Other outcome predicates
require a driver implementation.

The single-Panda composer still supports six active object kinds, eight objects,
six destinations and eight ordered skills. The two-Panda pot teacher is registered
and executable; a general dual-arm composer remains future work. Custom robot
mounts, gravity, calibrated rigs, unsupported geometry or controller combinations
are rejected by the current binding. Registration does not make arbitrary robot,
scene and sensor combinations executable.

Old scenario/program/world JSON remains readable with unchanged native task
configuration. `resolve old-job.json` prints an explicit component conversion;
it does not modify the source or existing data. Unsupported conversions fail
rather than dropping scene properties.

## Qualification

Local checks on the implementation:

- 98 RoboScenario unit tests passed; 25 native tests were skipped in that unit
  environment. All seven built-in component jobs compiled to the exact legacy
  native task configuration.
- 18 SDK/Core checks and 13 RoboPolicy learning/data/evaluation checks plus two provenance regression
  checks passed.
- Component Panda generation: seeds 4 and 100004, 2/2 successes, one independent
  Core action replay. Component two-Panda pot generation: seeds 2 and 100002,
  2/2 successes, one independent Core action replay.
- Installed example provider: managed-runtime preview at 512 pixels and three
  cameras; generation seeds 8 and 100008, 2/2 task successes, zero runtime errors.
  Both data splits loaded in RoboPolicy without that provider installed. The
  18-token task instruction loaded with an adaptive token budget. Core imported
  the dataset ZIP and replayed the training episode successfully.

These are bounded integration checks, not generalization or learned-policy
performance results. Local evidence is retained under `runs/platform-*-qualification*`.
Early browser attempts hit a host `/tmp` write-quota error. Running the test with
`TMPDIR` in an owned workspace avoids that storage limitation; native jobs and
recordings survived those browser failures.

Browser acceptance also passed component selection, scenario JSON save/load,
native preview/generation, completed-run status, dataset ZIP download, scenario
reuse and a 390-pixel phone layout. The installed provider was forwarded into a
fresh owned simulator profile without changing unrelated runtimes.

Independent wheel qualification also passed outside the checkout: SDK schema
resources and the component editor shipped correctly; discovery resolved all 70
components without importing native runtimes. Installed wheels then generated
4/4 successful episodes across the external-provider Panda task (8, 100008) and
two-Panda pot task (2, 100002), with one independent Core replay per task. These
runs are retained in `runs/platform-wheel-native-qualification/`.
