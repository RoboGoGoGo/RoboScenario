# Independent RoboScenario provider example

This small installable package adds a warehouse scenario without changing
RoboScenario's central catalog. It contributes five versioned components:
environment, task, program, binding and scenario template. It reuses the existing
Panda robot, RGB rig, assets, skills and native driver.

Install it into the interpreter used to run the app, then restart that app:

```sh
python -m pip install -e ./examples/component-provider
python -m roboscenario components
python -m roboscenario --port 8766 --no-browser
```

For the checkout's managed launcher, use `.venv-launcher/bin/python` after
`make setup`. Choose **Example · Reach, sort and push**. Preview, generate and
export work through the standard UI. The first native job prepares the simulator
profile and copies this already-installed provider into that owned profile.

The task requires red-block placement and green-block pushing, checked from
native physical outcomes. Its program adds an initial reach before pick, place
and push. This demonstrates independent task/program definitions and installed
provider discovery, not a new simulator or a general-purpose robot controller.

The source is [roboscenario_example/**init**.py](src/roboscenario_example/__init__.py).
See the [platform contract](../../docs/platform-models.md) for provider interfaces,
source identities, supported combinations and storage. Review third-party Python
providers before installing them. Apache-2.0; see [LICENSE](LICENSE).
