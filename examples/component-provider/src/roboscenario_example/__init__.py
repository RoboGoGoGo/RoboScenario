"""A separate installed distribution adds an environment, task, program and binding."""

import copy


def provide():
    from robogogogo_sdk.scenarios import component_reference

    from roboscenario.drivers import LegacyDriver
    from roboscenario.platform import Provider, Registry
    from roboscenario.providers import builtin_provider

    base = Registry([builtin_provider()])
    template = base.find("scenario", "workcell-program-v1")
    comp = template["data"]["composition"]
    environment = base.find("environment", "roboscenario/environments/warehouse")
    environment.update(
        id="example/environments/packing-bench", name="Example · Warehouse packing bench"
    )
    task = base.get(comp["task"])
    task.update(id="example/tasks/reach-sort-push", name="Example · Reach, sort and push")
    task["data"]["success"]["parameters"] = {
        "outcomes": [
            dict(skill="place", object="red_block", goal="blue_tray"),
            dict(skill="push", object="green_block", goal="green_zone"),
        ]
    }
    task["data"]["instruction"] = (
        "Place the red block inside the blue tray and push the green block into the marked green zone."
    )
    program = base.get(comp["program"])
    program.update(id="example/programs/reach-sort-push", name=task["name"])
    program["data"]["task"] = component_reference(task)
    program["data"]["steps"].insert(
        0,
        dict(
            skill=base.reference("skill", "roboscenario/skills/reach"),
            actor="robot0",
            arguments={"object": "red_block"},
        ),
    )
    binding = base.get(comp["binding"])
    binding.update(id="example/bindings/warehouse-panda", name="Example · Warehouse Panda binding")
    for kind, value in [("environment", environment), ("task", task), ("program", program)]:
        binding["data"]["supports"][kind] = [component_reference(value)]
    template = copy.deepcopy(template)
    template.update(id="example-reach-sort-push", name=task["name"])
    comp = template["data"]["composition"]
    comp.update(
        environment=component_reference(environment),
        task=component_reference(task),
        program=component_reference(program),
        binding=component_reference(binding),
    )
    template["data"]["presentation"]["description"] = (
        "External provider: reach, pick, place and push at a warehouse bench."
    )
    return Provider(
        "example.workcell",
        "0.1.0",
        [environment, task, program, binding, template],
        {binding["id"]: LegacyDriver("workcell-program-v1")},
        {"roboscenario_example/__init__.py": __file__},
    )
