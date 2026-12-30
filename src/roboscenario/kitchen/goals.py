"""Align measured kitchen goals for coverage, VLA export and replay."""


def stage_targets(action, station):
    """Map a separate household stage to its actual camera instance names."""
    if action in ("retrieve_bottle", "load_microwave", "unload_microwave"):
        door, payload = station.items
        return [door, payload, payload, payload, door]
    if action == "load_dishwasher":
        door, plate, rack = station.items
        return [door, rack, plate, plate, plate, rack, door]
    if action in ("start_microwave", "start_dishwasher"):
        select, start = station.items
        return [select, start, start]
    if action in ("fill_cup", "rinse_plate"):
        return [station.item, station.load.name, station.item]
    if action == "brew_espresso":
        return [station.item, station.item, station.load.name]
    if action in ("position_espresso_cup", "retrieve_espresso"):
        return [station.item] * 3
    if action == "clear_two_mugs":
        return [mug for mug in station.bodies for _ in range(2)]
    return None


def step_metadata(outcome):
    """Read the measured labels, including targets omitted from older summaries."""
    result = {k: outcome[k] for k in ("step_ticks", "step_targets") if k in outcome}
    if "served_cup" in outcome:
        # The original nine-goal coffee recordings saved the cup, switch
        # and event times separately. Keep those captures replayable verbatim.
        cup, controls = outcome["served_cup"], outcome.get("controls")
        if not isinstance(controls, (list, tuple)) or len(controls) != 1:
            raise ValueError("Coffee service needs one recorded switch")
        switch = controls[0]
        if cup == switch or not all(isinstance(k, str) and k for k in (cup, switch)):
            raise ValueError("Coffee service needs a distinct cup and switch")
        targets = [cup] * 3 + [switch] * 2 + [cup] * 4
        if result.setdefault("step_targets", targets) != targets:
            raise ValueError("Coffee targets differ from the served cup and switch")
    if "step_targets" in result and len(result["step_targets"]) != len(
        result.get("step_ticks", [])
    ):
        raise ValueError("Each step target must have a measured tick")
    return result
