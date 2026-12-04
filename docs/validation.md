# Local qualification

Checked on 4 December 2026. Scope: scripted physics-backed generation, native
recording/reporting and RoboPolicy dataset consumption. The compact
[qualification record](qualification.json) retains seeds, final physical
predicates, source/episode/contract hashes and test counts. Bulk artifacts remain
in ignored `runs/` directories.

## Live environment and shared application design

Current [live qualification record](live-qualification.json), checked on
4 December 2026:

- **32 tests passed**, including native physics, live/episode alignment, source
  refresh, shared CSS/font delivery and RoboPolicy dataset loading. No native
  tests were skipped in the final run.
- **Preview environment** loaded the original scene and wrist cameras without
  generating dataset episodes. The next browser run recorded **3/3 successful
  lifts at 256×256** from both cameras, with 94/109/103 control transitions.
- Browser automation observed **113 different frame updates while generation
  was running**, covering approach, descend, grasp, lift and hold. Simulation
  time and step information came from the same native observations. This count
  demonstrates changing live observations; it is not a throughput benchmark.
- The final camera snapshot survived page refresh. A separate stopped native
  run preserved its last frame and partial archive; the view became **Last frame**
  and stayed unchanged after stopping.
- A direct browser comparison against RoboGoGoGo's rebuilt production studio
  confirmed equal palette tokens, loaded DM Sans/IBM Plex Mono fonts, header
  height/background and phone navigation, with no page overflow or JavaScript
  errors. Both consume the same packaged CSS/font resources, pinned to public
  RoboGoGoGo revision `25846b196d4823769b99b23c1ed199fa24a911d0`.
- RoboGoGoGo's studio build and type check passed, and its wheel contains the
  shared CSS plus all six original WOFF2 files and their OFL licenses/checksums.
  RoboScenario's wheel and source archive build successfully.

Run the opt-in `tests/live.browser.mjs` with a disposable RoboScenario workspace
and the built RoboGoGoGo static reference server, using `ROBOSCENARIO_TEST_URL`
and `ROBOGOGOGO_REFERENCE_URL`. It needs the maintainer's Playwright/browser tools;
users launch the app without Node. The native test command below remains valid.

Browser generation targets native 20 Hz control pacing for watchability; slower
hardware may lag. JPEG preview updates are throttled (up to roughly 8 Hz at the
publisher), while recording retains the original aligned observations. Direct
CLI generation remains unpaced unless `--realtime` is requested.

The normal launcher was tested with a new separate simulation environment. We
also fixed local dependency-copy freshness: source and shared-asset edits change
the setup signature and trigger a refreshed install instead of leaving older
fonts/styles in the environment. Existing robot experiments and unrelated
runtimes/servers were preserved.

## Initial one-command browser workspace (historical)

The [browser qualification record](browser-qualification.json) covers the simpler
startup and generation experience, checked on 4 December 2026:

- `./roboscenario --check` created and installed a fresh app environment. Launching
  the browser did not install a simulator. No manual activation was needed.
- A browser click created the separate native simulation environment automatically,
  then generated **three successful episodes at 128×128 from two cameras**, with
  94/109/103 transitions and no runtime errors. The existing 3 cm/s hold predicate
  was preserved. The recording inspector was served successfully.
- Desktop and 390-pixel phone checks passed without JavaScript errors or page
  overflow. A saved `?run=…` link survived refresh and retained its inspector.
- `make roboscenario/run` reused the matching server/workspace. Active status,
  immutable run directories, failure state/logs and restart interruption are covered.
- Stopping a second real native job preserved two recorded attempts; the completed
  archive remained downloadable. A direct CLI job also provisioned its simulator
  automatically and retained its two deliberate one-step timeouts without errors.
- **25 unit/service tests passed**, with three opt-in native pytest tests skipped in
  that run. The browser tests executed real native generation separately. The earlier
  generator/data-contract native qualification below remains applicable.
- Wheel and source archives build, and the wheel bundles the browser HTML. Maintainer
  browser automation uses Playwright; running the app does not need Node or a frontend
  build. The maintained opt-in check is `tests/browser.mjs`.

The fresh launcher selected FastAPI 0.165.1 and OpenTelemetry API 1.46.0, exposing
an incompatible native telemetry call before request handling. This local app now
explicitly disables optional telemetry and passes real HTTP/browser checks with
that dependency combination. Logs from failed checks and the recordings remain
local; the compact records contain the final passing scope.

App setup was tested in this workspace with public sibling source overrides.
These install dependency copies; RoboScenario itself is editable. The standalone branch retains pinned public dependency URLs
and is covered by source/provisioning tests; a separate clean remote clone install
was not repeated. Existing robot runtimes, experiments and servers were preserved.

## Initial generator qualification (historical)

- Linux x86_64, EGL, Python 3.12.16; robosuite 1.5.2, MuJoCo 3.3.7, NumPy 1.26.4.
- **15 tests passed**, including the three explicitly enabled native integration
  tests; Ruff checks and formatting passed.
- Three generated layouts: train seeds 0/1 and validation seed 100000, at 64×64
  RGB from `agentview` and `robot0_eye_in_hand`. All three met native success,
  grasp contact, ≥10 cm lift and speed <3 cm/s for five consecutive control steps.
- Respectively 94, 109 and 103 transitions; 306 actual actions total. Every
  archive reloads through RoboGoGoGo's `Episode` with T+1 aligned observations.
- The RoboGoGoGo report is generated by its existing report code. Native RGB
  frames were visually inspected for the block and gripper orientation.
- Both native RoboPolicy splits load RGB, 8-dimensional robot state,
  7-dimensional actions and instruction tokens through `load_frames`.
- Two additional one-step episodes time out, remain unsuccessful and are retained.
  An all-failure dataset cannot be exported as successful training demonstrations.
- Modified archive bytes are rejected before export; existing run/index destinations
  are refused. Default tests also reject overlapping seeds and out-of-budget jobs.
- Source and wheel distributions build. A wheel installed into a separate target
  directory runs `describe`/dry-run from outside the checkout. This used an existing
  dependency environment; a full clean internet installation was not qualified.

Reproduce after installing the package's simulation, policy and development extras:

```sh
MUJOCO_GL=egl ROBOSCENARIO_NATIVE_TESTS=1 python -m pytest -q
python -m ruff check src tests
python -m ruff format --check src tests
python -m build
```

The final local native report is at
`runs/native-tests-final/roboscenario0/job/report.html`. Its matching `dataset.json`
loads in RoboPolicy. The initial standalone 128×128 generation batch is retained
at `runs/native-qualification-02/`; it passed a looser, earlier 15 cm/s hold check.
Use the final integration evidence for the current 3 cm/s recipe. An earlier
metadata-serialization failure and an outdated test-stage expectation were fixed;
the original failed runs/logs were preserved locally rather than relabelled.

## Limits

These are three same-family scene/layout trials, not an estimate of general
performance. No policy was trained in this change, and there is no downstream
learning, cross-task/cross-robot or sim-to-real result. The script receives
privileged object state, while the learner inputs exclude it. Both task
supervision and code authoring are human knowledge. This is not unsupervised
learning or RSI.

Only the declared Panda/OSC/Lift pairing and Linux EGL runtime were tested. No
arbitrary-asset or motion-planner coverage is implied. Reports provide offline
RoboGoGoGo inspection; live RoboGoGoGo Runs/Train registration is not implemented. RoboScenario now has its own
small browser workspace for generation status and recording inspection. Automatic job resume
after a hard process kill, large distributed jobs, advanced sensor calibration
and bimanual programs remain subsequent work. No existing runtime dependencies,
user experiments or servers were changed.
