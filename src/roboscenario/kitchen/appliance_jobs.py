"""Task names and ordered goals for the furnished appliance stations."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Operation:
    fixture: str
    target: str
    label: str
    steps: tuple[str, ...]


OPERATIONS = {
    "turn_on_faucet": Operation(
        "sink",
        "cold",
        "Turn on the cold faucet",
        ("Grasp the cold lever", "Turn on the water", "Release with the water flowing"),
    ),
    "turn_off_faucet": Operation(
        "sink",
        "cold",
        "Turn off the running faucet",
        ("Grasp the open cold lever", "Shut the valve", "Release with the water off"),
    ),
    "fill_cup": Operation(
        "sink",
        "cup",
        "Dispense cold water into the cup",
        ("Open the cold faucet", "Fill the cup to the measured serving", "Shut the faucet"),
    ),
    "rinse_plate": Operation(
        "sink",
        "plate",
        "Rinse the plate under running water",
        ("Open the cold faucet", "Run water over the plate", "Shut the faucet"),
    ),
    "start_microwave": Operation(
        "microwave",
        "ramekin",
        "Heat the ramekin for 30 seconds",
        ("Press +30", "Press GO", "Verify heating has started"),
    ),
    "start_dishwasher": Operation(
        "dishwasher",
        "plate",
        "Start a quick wash with the plate loaded",
        ("Select Quick", "Press Start", "Verify the spray arm is running"),
    ),
    "start_oven": Operation(
        "oven",
        "mini_loaf_pan",
        "Start the oven with the pan inside",
        ("Turn the temperature dial", "Set the timer", "Verify the oven heats"),
    ),
    "brew_espresso": Operation(
        "espresso_machine",
        "cup",
        "Brew a single espresso into the waiting cup",
        ("Press the espresso switch", "Check the pump starts", "Collect the metered shot"),
    ),
}

DISHWASHER_STEPS = (
    "Open the dishwasher",
    "Pull out the lower rack",
    "Lift the plate from the counter",
    "Carry it over the empty slot",
    "Set the plate between the tines",
    "Slide the loaded rack back in",
    "Close the dishwasher",
    *OPERATIONS["start_dishwasher"].steps,
)

HANDLING = {
    "heat_breakfast": Operation(
        "microwave",
        "ramekin",
        "Microwave breakfast for 30 seconds and serve the ramekin",
        (
            "Open the microwave",
            "Lift the ramekin from the counter",
            "Carry it through the opening",
            "Set it on the turntable",
            "Close the microwave",
            "Press +30",
            "Press GO",
            "Wait for the heating cycle to finish",
            "Reopen the microwave",
            "Lift the same ramekin",
            "Carry it to the counter",
            "Set the ramekin down",
            "Close the door",
        ),
    ),
    "load_and_start_dishwasher": Operation(
        "dishwasher",
        "side_plate",
        "Load the dinner plate and start a quick wash",
        DISHWASHER_STEPS,
    ),
    "wash_dinner_plate": Operation(
        "dishwasher",
        "side_plate",
        "Load the plate and complete a quick wash, rinse and dry cycle",
        (
            *DISHWASHER_STEPS,
            "Finish washing the plate",
            "Finish rinsing the plate",
            "Wait until the plate is dry and the cycle stops",
        ),
    ),
    "make_coffee": Operation(
        "espresso_machine",
        "porcelain_demitasse",
        "Place the cup, brew an espresso and serve it on the counter",
        (
            "Lift the empty cup",
            "Carry it to the machine",
            "Set it on the drip tray",
            "Press the espresso switch",
            "Check the pump starts",
            "Collect the metered shot",
            "Lift the filled cup",
            "Withdraw it from the machine",
            "Set it on the counter",
        ),
    ),
    "load_oven": Operation(
        "oven",
        "mini_loaf_pan",
        "Load a loaf pan into the oven",
        (
            "Open the oven",
            "Lift the pan",
            "Insert the pan",
            "Set it on the upper rack",
            "Close the door",
        ),
    ),
    "position_espresso_cup": Operation(
        "espresso_machine",
        "porcelain_demitasse",
        "Place a cup under both coffee outlets",
        ("Lift the cup", "Carry it to the machine", "Set it on the drip tray"),
    ),
    "retrieve_espresso": Operation(
        "espresso_machine",
        "porcelain_demitasse",
        "Serve the espresso on the counter",
        ("Lift the filled cup", "Withdraw it from the machine", "Set it on the counter"),
    ),
    "organize_refrigerator": Operation(
        "refrigerator",
        "bottle",
        "Organize the refrigerator shelf",
        ("Grasp the bottle", "Move it along the shelf", "Set it beside the other bottle"),
    ),
}


MUG_STEPS = (
    "Lift the demitasse",
    "Set it in the sink",
    "Lift the cortado mug",
    "Set it beside the demitasse",
)

RETRIEVAL_STEPS = (
    "Open the refrigerator door",
    "Pick up the bottle from the shelf",
    "Back away with the bottle and approach the counter",
    "Place the bottle on the counter",
    "Close the refrigerator door",
)

ROUTES = {
    "prepare_breakfast": Operation(
        "kitchen",
        "bottle",
        "Retrieve the bottle, fill the cup and serve a hot breakfast",
        (
            *RETRIEVAL_STEPS,
            "Drive from the refrigerator to the sink",
            *OPERATIONS["fill_cup"].steps,
            "Drive to the microwave",
            *HANDLING["heat_breakfast"].steps,
        ),
    ),
    "clean_after_dinner": Operation(
        "kitchen",
        "side_plate",
        "Rinse the plate, clear both mugs and wash the same plate",
        (
            *OPERATIONS["rinse_plate"].steps,
            "Swing the faucet spout clear of the plate",
            "Park beside the basin and drying stand",
            "Lift the rinsed plate out of the basin",
            "Set it upright in the counter stand",
            "Return to the sink ledges",
            *MUG_STEPS,
            "Drive to the dishwasher",
            *HANDLING["wash_dinner_plate"].steps,
        ),
    ),
}
