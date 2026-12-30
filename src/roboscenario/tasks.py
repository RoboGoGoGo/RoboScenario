"""Manipulate objects and fixtures in shuffled kitchens."""

from dataclasses import dataclass

from roboassets.kitchen_design import SIZES, VARIATIONS

from .kitchen import DT
from .kitchen.activities import ACTIVITIES
from .kitchen.appliance_jobs import HANDLING, MUG_STEPS, OPERATIONS, RETRIEVAL_STEPS, ROUTES
from .kitchen.jobs import JOBS
from .shuffle import COUNTERS, FRONTS, KITCHENS, LEGACY_KITCHENS, choose

RECIPES = JOBS | ACTIVITIES
LIFT_M = 0.08
HOLD_TICKS = 25
MAX_SHIFT_M = 0.005


@dataclass(frozen=True)
class Target:
    key: str
    label: str
    asset: str
    companions: tuple[str, ...] = ()
    destination: str | None = None


CUPS = ("cortado_mug", "porcelain_demitasse")
SINK_MUGS = (*CUPS, "stoneware_diner_mug")
# These full-width bays have an existing worktop to the left of the hinge bay.
LEFT_COUNTERS = (
    "peninsula",
    "craftsman",
    "suburban_horseshoe",
    "townhouse_bar",
    "family_peninsula",
)
PRODUCE = (("salad_tomato", "egg"), ("lime", "plum"))
TARGETS = (
    Target("mug", "Cortado mug", CUPS[0], CUPS),
    Target("cup", "Porcelain cup", CUPS[1], CUPS),
    Target("tomato", "Tomato", "salad_tomato", PRODUCE[0]),
    Target("egg", "Egg", "egg", PRODUCE[0]),
    Target("lime", "Lime", "lime", PRODUCE[1]),
    Target("plum", "Plum", "plum", PRODUCE[1]),
)


@dataclass(frozen=True)
class Task:
    action: str
    label: str
    targets: tuple[Target, ...]
    criteria: str
    sequence: tuple[str, ...] = ()

    @property
    def task_steps(self):
        """Ordered goals. A simulation tick or a finger command is not a goal."""
        return self.sequence or (self.label,)

    @property
    def collection(self):
        return "kitchen_activities" if self.action in ACTIVITIES else None

    def describe(self):
        return dict(
            action=self.action,
            label=self.label,
            **({"collection": self.collection} if self.collection else {}),
            task_steps=list(self.task_steps),
            step_count=len(self.task_steps),
            criteria=self.criteria
            + (
                ""
                if self.action not in ("lift", "put")
                else f" Leave other objects within {MAX_SHIFT_M * 1000:g} mm of their starts."
            ),
            targets=[
                dict(
                    key=t.key,
                    label=t.label,
                    asset=t.asset,
                    **({"destination": t.destination} if t.destination else {}),
                )
                for t in self.targets
            ],
        )


LIFT = Task(
    "lift",
    "Lift and hold an object",
    (*TARGETS, Target("pot_lid", "Pot lid", "lift_lid")),
    f"Keep the object at least {LIFT_M * 1000:g} mm above its start, held by both fingers "
    f"without counter support for the final {HOLD_TICKS * DT * 1000:g} ms.",
)
PUT = Task(
    "put",
    "Pick up and place an object",
    (
        Target("mug", "Cortado mug", CUPS[0], destination="saucer"),
        Target("cup", "Porcelain cup", CUPS[1], destination="saucer"),
        Target("tomato", "Tomato", "salad_tomato", destination="cutting_board"),
        Target("egg", "Egg", "egg", destination="plate"),
        Target("lime", "Lime", "lime", destination="bowl"),
        Target("plum", "Plum", "plum", destination="bowl"),
        Target("kiwi", "Kiwi", "kiwi", destination="plate"),
        Target("apricot", "Apricot", "apricot", destination="bowl"),
        Target("shallot", "Shallot", "shallot", destination="cutting_board"),
        Target("garlic", "Garlic bulb", "garlic", destination="cutting_board"),
    ),
    "Lift, carry, release and leave the object settled at its destination.",
    ("Pick up the object", "Place it at the destination"),
)
OPEN = Task(
    "open",
    "Open a drawer",
    (
        Target("top_drawer", "Top drawer", "drawers"),
        Target("middle_drawer", "Middle drawer", "drawers"),
    ),
    "Grasp the selected pull with both fingers, open at least 170 mm, release and leave it open.",
)
CLOSE = Task(
    "close",
    "Close a drawer",
    OPEN.targets,
    "Grasp the open drawer, guide it shut to within 5 mm, release and withdraw.",
)
OPEN_CABINET = Task(
    "open_cabinet",
    "Open cabinet",
    (
        Target("left_hinged_cabinet", "Left-hinged base cabinet", "cabinet"),
        Target("right_hinged_cabinet", "Right-hinged base cabinet", "cabinet"),
    ),
    "Hold the vertical pull with both fingers, swing the door at least 30 degrees, release and withdraw.",
)
CLOSE_CABINET = Task(
    "close_cabinet",
    "Close cabinet",
    OPEN_CABINET.targets,
    "Guide the door shut to within one degree, release the pull and withdraw.",
)
OPEN_MICROWAVE = Task(
    "open_microwave",
    "Open microwave",
    (Target("microwave", "Microwave door", "microwave"),),
    "Open the microwave at least 80 degrees, then release the pull and withdraw.",
)
CLOSE_MICROWAVE = Task(
    "close_microwave",
    "Close microwave",
    OPEN_MICROWAVE.targets,
    CLOSE_CABINET.criteria,
)


def _drop_door_tasks(appliance):
    targets = (Target(appliance, appliance.capitalize() + " door", appliance),)
    return (
        Task(
            "open_" + appliance,
            "Open " + appliance,
            targets,
            "Pull the door at least 15 degrees, withdraw and let the damped hinge settle at least 80 degrees open.",
        ),
        Task("close_" + appliance, "Close " + appliance, targets, CLOSE_CABINET.criteria),
    )


COLD_STORAGE = "refrigerator_side_by_side"


def _cold_door_tasks(compartment):
    targets = (Target(compartment, compartment.capitalize() + " door", COLD_STORAGE),)
    return (
        Task(
            "open_" + compartment,
            "Open " + compartment,
            targets,
            "Swing the selected door at least 75 degrees, release and withdraw. Keep the other door shut.",
        ),
        Task("close_" + compartment, "Close " + compartment, targets, CLOSE_CABINET.criteria),
    )


def _rack_tasks(appliance, noun):
    name = appliance + "_" + noun
    label = appliance + " " + noun
    targets = (Target(name, label, appliance + "_rack"),)
    return (
        Task(
            "extend_" + name,
            "Pull out " + label,
            targets,
            "Pinch the front edge, extend at least 170 mm and release.",
        ),
        Task(
            "retract_" + name,
            "Push in " + label,
            targets,
            "Guide the " + noun + " to within 5 mm of the rear stop and withdraw.",
        ),
    )


UNCOVER_POT = Task(
    "uncover_pot",
    "Lift the lid off the pot",
    (Target("pot_lid", "Pot lid", "uncover_pot"),),
    "Lift by the knob at least 80 mm, move clear of the rim and hold steady. "
    "Keep the pot upright and within 5 mm of its start.",
)

PLACE_LID = Task(
    "place_lid",
    "Lift the lid and set it on a trivet",
    (Target("pot_lid", "Pot lid", "place_lid", destination="heat_trivet"),),
    "Grasp the lid by the knob, lift at least 80 mm, carry it clear of the pot, "
    "lower it onto the indicated trivet, release and withdraw. Leave the pot upright.",
    ("Lift the lid off the pot", "Set the lid on the trivet"),
)


PLACE_LID_ON_COUNTER = Task(
    "place_lid_on_counter",
    "Lift the lid and set it on an empty counter spot",
    (Target("pot_lid", "Pot lid", "place_lid_on_counter", destination="counter"),),
    "With the base and torso fixed, lift the lid by its knob at least 80 mm. "
    "Set it flat on a clear part of the adjacent counter, release and withdraw.",
    ("Lift the lid off the pot", "Set the lid on an empty counter spot"),
)


TRANSFERS = {
    "put_tomato_in_bowl": ("tomato", "salad_tomato", "bowl", "Put the tomato in the bowl"),
    "put_mug_in_sink": ("mug", "cortado_mug", "sink", "Put the mug in the sink"),
    "put_utensil_in_drawer": (
        "peeler",
        "pbr_swivel_peeler",
        "drawer",
        "Put the peeler in the open drawer",
    ),
    "put_plate_in_dishwasher": (
        "plate",
        "side_plate",
        "dishwasher_rack",
        "Put the side plate in the open dishwasher rack",
    ),
    "put_bottle_in_fridge": (
        "bottle",
        "bottle",
        "refrigerator_shelf",
        "Put the bottle on the refrigerator shelf",
    ),
}


TABLETOP = {
    "slide_board": ("cutting_board", "Slide the cutting board to the red line"),
    "center_pan": ("pan", "Center the pan on the cold burner"),
    "separate_cups": ("cups", "Separate the two touching cups"),
    "cover_pot": ("pot_lid", "Cover the pot with the lid"),
    "nest_bowl": ("small_bowl", "Nest the small bowl in the larger bowl"),
    "rack_plate": ("plate", "Slot the plate into the drying rack"),
    "hang_ladle": ("ladle", "Hang the ladle on the peg"),
}

TASKS = (
    *(
        Task(
            action,
            job.label,
            (Target(job.target, job.target.replace("_", " ").capitalize(), job.target),),
            "Complete the ordered steps with measured pad contact and release.",
            job.steps,
        )
        for action, job in (OPERATIONS | HANDLING | ROUTES).items()
    ),
    *(
        Task(
            job.name,
            job.label,
            tuple(
                Target(
                    key,
                    key.replace("_", " ").capitalize(),
                    key,
                    destination=None if job.goal == "hold" else job.goal,
                )
                for key in job.objects
            ),
            job.label + ".",
            job.steps,
        )
        for job in RECIPES.values()
    ),
    LIFT,
    PUT,
    OPEN,
    CLOSE,
    OPEN_CABINET,
    CLOSE_CABINET,
    OPEN_MICROWAVE,
    CLOSE_MICROWAVE,
    *_drop_door_tasks("dishwasher"),
    *_drop_door_tasks("oven"),
    *(
        Task(
            "close_" + name + "_wide",
            "Close a wide-open " + name + " door",
            (Target(name, name.capitalize() + " door", "wide_" + name),),
            "Push the edge from at least 80 degrees open, withdraw and leave the door within one degree of closed.",
        )
        for name in ("oven", "dishwasher")
    ),
    *_cold_door_tasks("refrigerator"),
    *_cold_door_tasks("freezer"),
    *_rack_tasks("oven", "shelf"),
    *_rack_tasks("dishwasher", "rack"),
    UNCOVER_POT,
    PLACE_LID,
    PLACE_LID_ON_COUNTER,
    Task(
        "clear_two_mugs",
        "Clear two mugs into the sink",
        (Target("mugs", "Two mugs", "porcelain_demitasse", destination="sink"),),
        "Clear both mugs from the sink ledges. Set them upright in separate parts of the basin.",
        MUG_STEPS,
    ),
    Task(
        "uncover_to_trivet",
        "Move a saucepan lid from the stove to a counter trivet",
        (Target("pot_lid", "Pot lid", "uncover_to_trivet", destination="heat_trivet"),),
        "Lift the lid at least 80 mm, carry it clear of the stove and center it over "
        "the trivet on the adjacent counter. Release it on the cork and withdraw.",
        (
            "Lift the lid off the saucepan",
            "Carry the lid over the counter trivet",
            "Set the lid down and release it",
        ),
    ),
    *(
        Task(
            action,
            label,
            (Target(key, key.capitalize(), asset, destination=dest),),
            label + ", release it on its support and withdraw the gripper.",
            (f"Pick up the {key}" + (" from the counter" if key == "bottle" else ""), label),
        )
        for action, (key, asset, dest, label) in TRANSFERS.items()
    ),
    Task(
        "replace_lid",
        "Put the lid back on the saucepan",
        (Target("pot_lid", "Pot lid", "replace_lid", destination="saucepan"),),
        "Lift the loose lid from the counter, center it on the rim, release and withdraw.",
        ("Pick up the lid from the counter", "Place the lid on the saucepan"),
    ),
    *(
        Task(
            action,
            label,
            (Target(key, key.replace("_", " ").capitalize(), action),),
            label + " and maintain the goal for the last 100 ms.",
        )
        for action, (key, label) in TABLETOP.items()
    ),
    Task(
        "remove_oven_pan",
        "Take a loaf pan out of the oven",
        (Target("pan", "Mini loaf pan", "mini_loaf_pan", destination="counter"),),
        "Move the empty pan from a cool oven to the adjacent counter and shut the oven.",
        (
            "Open the oven",
            "Lift the pan off the upper rack",
            "Pull the pan clear of the oven",
            "Set it down on the counter",
            "Close the oven",
        ),
    ),
    Task(
        "load_microwave",
        "Put a ramekin in the microwave",
        (Target("ramekin", "Ceramic ramekin", "ramekin", destination="microwave"),),
        "Move the ramekin from the adjacent counter into the microwave and close the door.",
        (
            "Open the microwave",
            "Lift the ramekin from the counter",
            "Carry it through the opening",
            "Set it down inside and release it",
            "Close the microwave",
        ),
    ),
    Task(
        "unstack_plates",
        "Take the top plate off a stack",
        (Target("plate", "Top dipping plate", "blue_plate", destination="counter"),),
        "Separate the top plate from the white one and set it on the counter.",
        ("Lift the top plate", "Move it clear of the stack", "Set it on the counter"),
    ),
    Task(
        "separate_bowls",
        "Take the ramekin out of a mixing bowl",
        (Target("ramekin", "Nested ramekin", "small_bowl", destination="counter"),),
        "Lift the ramekin clear of the rim and leave it upright on the counter.",
        ("Lift the ramekin out", "Carry it past the rim", "Set it upright on the counter"),
    ),
    Task(
        "rest_spoon",
        "Put a soup spoon on its rest",
        (Target("spoon", "Ceramic soup spoon", "soup_spoon", destination="spoon_rest"),),
        "Center the spoon lengthwise on the rest without disturbing the cup.",
        ("Lift the spoon", "Align it over the rest", "Release it on the rest"),
    ),
    Task(
        "sort_produce",
        "Sort a tomato and lime onto separate dishes",
        (Target("produce", "Tomato and lime", "tomato", destination="dishes"),),
        "Put the tomato on the blue dish and the lime on the white dish.",
        ("Lift the tomato", "Place it on blue", "Lift the lime", "Place it on white"),
    ),
    Task(
        "serve_coffee",
        "Serve two espresso cups on coasters",
        (Target("cups", "Two demitasses", "cup_one", destination="coasters"),),
        "Center a cup on each cork coaster and leave both cups upright.",
        (
            "Lift the first cup",
            "Set it on the far coaster",
            "Lift the second cup",
            "Set it on the near coaster",
        ),
    ),
    Task(
        "basket_tomatoes",
        "Move three tomatoes from a basket into a bowl",
        (Target("tomatoes", "Three tomatoes", "tomato_1", destination="large_bowl"),),
        "Transfer the three tomatoes in order and leave them inside the bowl.",
        tuple(
            step
            for n in ("first", "second", "third")
            for step in (f"Lift the {n} tomato", f"Set the {n} tomato in the bowl")
        ),
    ),
    Task(
        "set_place",
        "Set a place at the counter",
        (Target("place_setting", "Plate, cup and spoon", "blue_plate", destination="counter"),),
        "Set out a plate, cup and spoon together on the counter.",
        tuple(
            step
            for name, where in (
                ("plate", "the center"),
                ("cup", "the far corner"),
                ("spoon", "the right side of the plate"),
            )
            for step in (f"Lift the {name}", f"Move the {name} to {where}", f"Set down the {name}")
        ),
    ),
    Task(
        "stack_plates",
        "Stack two dipping plates",
        (Target("plate", "Blue dipping plate", "blue_plate", destination="white_plate"),),
        "Stack the blue plate stably on the white one.",
        ("Lift the blue plate", "Align it over the white plate", "Lower and release the plate"),
    ),
    Task(
        "nest_bowls",
        "Nest two bowls",
        (Target("bowl", "Small bowl", "small_bowl", destination="large_bowl"),),
        "Seat the small bowl inside the larger one.",
        ("Lift the small bowl", "Center it over the large bowl", "Lower and release it inside"),
    ),
    Task(
        "select_apple",
        "Pick the red apple from mixed fruit",
        (Target("apple", "Red apple", "apple"),),
        "Hold up the apple while leaving the other fruits in place.",
        ("Grasp the red apple", "Lift and hold it up"),
    ),
    Task(
        "unload_dishwasher",
        "Unload a plate from the dishwasher",
        (Target("plate", "Side plate", "side_plate", destination="counter"),),
        "Unload the plate into the countertop drying stand, retract the rack and shut the door.",
        (
            "Open the dishwasher",
            "Pull out the loaded lower rack",
            "Lift the plate clear of the tines",
            "Carry it over the drying stand",
            "Seat the plate in the stand",
            "Slide the empty rack back in",
            "Close the dishwasher",
        ),
    ),
    Task(
        "load_dishwasher",
        "Load a plate and close the dishwasher",
        (Target("plate", "Side plate", "side_plate", destination="dishwasher_rack"),),
        "Move the plate from the counter into the lower rack and close the dishwasher.",
        (
            "Open the dishwasher",
            "Pull out the lower rack",
            "Lift the plate from the counter",
            "Carry it over the empty slot",
            "Set the plate between the tines",
            "Slide the loaded rack back in",
            "Close the dishwasher",
        ),
    ),
    Task(
        "retrieve_cup",
        "Take a cup out of an upper cabinet",
        (Target("cup", "Porcelain cup", "porcelain_demitasse", destination="counter"),),
        "Retrieve the cup from the bottom shelf and shut the cabinet.",
        (
            "Open the upper cabinet",
            "Lift the cup off the shelf",
            "Carry it over the counter",
            "Set down the cup",
            "Close the upper cabinet",
        ),
    ),
    Task(
        "unload_microwave",
        "Take a ramekin out of the microwave",
        (Target("ramekin", "Ceramic ramekin", "ramekin", destination="counter"),),
        "Take the ramekin from the microwave to the adjacent counter and shut the door.",
        (
            "Open the microwave",
            "Lift the ramekin",
            "Carry it over the counter",
            "Set down the ramekin",
            "Close the microwave",
        ),
    ),
    Task(
        "store_cup",
        "Store a cup in an upper cabinet",
        (Target("cup", "Porcelain cup", "porcelain_demitasse", destination="upper_cabinet"),),
        "Carry the cup from the counter onto the bottom shelf and close the cabinet.",
        (
            "Open the upper cabinet",
            "Pick up the cup on the counter",
            "Lift the cup to the bottom shelf",
            "Set it inside and release it",
            "Close the upper cabinet",
        ),
    ),
    Task(
        "retrieve_peeler",
        "Take a peeler out of a drawer",
        (Target("peeler", "Peeler", "pbr_swivel_peeler", destination="counter"),),
        "Open the top drawer, lift the peeler out and leave it on the counter.",
        (
            "Open the top drawer",
            "Lift the peeler from the drawer",
            "Carry it over the counter",
            "Set the peeler down and release it",
        ),
    ),
    Task(
        "stock_freezer",
        "Put a sealed food container in the freezer",
        (Target("container", "Sealed food container", "freezer_pot", destination="freezer_shelf"),),
        "Store the food container upright on the middle shelf, then close the freezer.",
        (
            "Open the freezer",
            "Pick up the container",
            "Approach the freezer shelf",
            "Set the container inside",
            "Close the freezer",
        ),
    ),
    Task(
        "retrieve_frozen_food",
        "Take sorbet out of the freezer",
        (Target("sorbet", "Sorbet tub", "sorbet_tub", destination="counter"),),
        "Take the sorbet tub from the freezer to the adjacent counter and shut the door.",
        (
            "Open the freezer",
            "Lift the sorbet tub",
            "Carry it to the counter",
            "Set the tub down",
            "Close the freezer",
        ),
    ),
    Task(
        "retrieve_bottle",
        "Take a bottle out and close the refrigerator",
        (Target("bottle", "Bottle", "bottle", destination="counter"),),
        "Start with the bottle on a shelf behind the closed door. "
        "Leave it upright on the adjacent counter and close the refrigerator.",
        RETRIEVAL_STEPS,
    ),
    Task(
        "stock_refrigerator",
        "Store a bottle and close the refrigerator",
        (Target("bottle", "Bottle", "bottle", destination="refrigerator_shelf"),),
        "Start with a closed refrigerator and a bottle on the kitchen counter. "
        "Finish with the same bottle upright on the shelf and the door closed.",
        (
            "Open the refrigerator door",
            "Pick up the bottle from the counter",
            "Approach the refrigerator with the bottle",
            "Place the bottle on the refrigerator shelf",
            "Close the refrigerator door",
        ),
    ),
)


FREEZER_TASKS = ("stock_freezer", "retrieve_frozen_food")
COUNTER_SERVICE = (
    *RECIPES,
    "unstack_plates",
    "separate_bowls",
    "rest_spoon",
    "sort_produce",
    "serve_coffee",
    "set_place",
    "basket_tomatoes",
    "select_apple",
    "stack_plates",
    "nest_bowls",
)

PLANNED: tuple[Task, ...] = ()


def _task(action):
    for task in TASKS:
        if task.action == action:
            return task
    raise ValueError(f"Unknown action {action!r}")


def task_steps(action):
    """Return the ordered goals of a known kitchen task, including for legacy runs."""
    return next((task.task_steps for task in TASKS if task.action == action), ())


def catalog():
    return [task.describe() for task in TASKS]


def shuffled_targets(action):
    # Keep the original six-object seed mapping. Lids need a dedicated pot
    # setup and are selected explicitly for lift collections.
    return TARGETS if action == "lift" else _task(action).targets


def kitchen_sizes(action):
    # These plans provide a 960 mm bay for a full-width side-by-side unit.
    if _task(action).targets[0].asset == COLD_STORAGE or action in (
        *FREEZER_TASKS,
        "put_bottle_in_fridge",
        "organize_refrigerator",
        "prepare_breakfast",
        "retrieve_bottle",
        "stock_refrigerator",
    ):
        return ("generous", "grand")
    return SIZES


def sink_mug(seed):
    return SINK_MUGS[seed % len(SINK_MUGS)]


def shuffle(seed, action="lift", *, legacy=False):
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("Expected a uint32 seed")
    if not legacy:
        from roboassets import kitchen_recipe

        templates = KITCHENS
        if action in ACTIVITIES and ACTIVITIES[action].site == "table":
            from roboassets.kitchen_plans import PLANS

            templates = tuple(k for k in KITCHENS if PLANS[k].annex in {"dining", "nook"})
        template = choose(seed, "template", templates)
        if (
            action in ("stock_refrigerator", "retrieve_bottle", "prepare_breakfast", *FREEZER_TASKS)
            and seed % 3 == 0
        ):
            # Reserve one run in each trio for the opposite carry direction.
            template = choose(seed // 3, "counter_left", LEFT_COUNTERS)
        recipe = kitchen_recipe(
            seed * 751 % VARIATIONS,
            template=template,
            size=choose(seed, "size", kitchen_sizes(action)),
            robot="mobile_panda",
        )
        return dict(
            seed=seed,
            scene=recipe["template"],
            object=(
                RECIPES[action].objects[seed % len(RECIPES[action].objects)]
                if action in RECIPES
                else choose(seed, "object", shuffled_targets(action)).key
            ),
            design=dict(**recipe["finishes"], recipe=recipe),
        )
    return dict(
        seed=seed,
        scene=choose(seed, "kitchen", LEGACY_KITCHENS),
        object=choose(seed, "object", shuffled_targets(action)).key,
        design=dict(
            fronts=choose(seed, "fronts", FRONTS), counter=choose(seed, "counter", COUNTERS)
        ),
    )


def resolve(action, object_key, seed=100, *, legacy=False):
    recipe = shuffle(seed, action, legacy=legacy)
    for target in _task(action).targets:
        if target.key == object_key:
            options = dict(room=recipe["scene"], target=target, design=recipe["design"])
            if action in TRANSFERS or action in (
                *OPERATIONS,
                *HANDLING,
                *ROUTES,
                "stock_refrigerator",
                "retrieve_bottle",
                *COUNTER_SERVICE,
                *FREEZER_TASKS,
                "store_cup",
                "retrieve_cup",
                "unload_microwave",
                "load_dishwasher",
                "unload_dishwasher",
                "load_microwave",
                "remove_oven_pan",
                "retrieve_peeler",
                "clear_two_mugs",
            ):
                options["transfer"] = action
            if action.startswith(("close", "retract_")):
                options["closing"] = True
            return options
    raise ValueError("Unknown pickup object")


def setup(action, object_key, seed):
    """Build the requested start directly, including the arm's actual reset pose."""
    from . import workspace
    from .kitchen.station import build_station

    station = build_station(seed, **resolve(action, object_key, seed))
    arm = station.arm
    reset = dict(zip(station.model.joint_names, station.start, strict=True))
    motion = {
        arm.base.name + "." + key: [workspace._matrix(arm.base.root @ transform)]
        for key, transform in arm.rig.transforms(reset).items()
        if key != "base"
    }
    if station.component:
        bank, joint = station.component
        motion[station.item] = [workspace._matrix(bank.root @ joint.transform(station.opening))]
    return dict(
        action=action,
        object=object_key,
        seed=seed,
        scene=station.room,
        design=station.design,
        instruction=station.instruction,
        subject=arm.base.name,
        target=station.support if station.component else station.item,
        payload=[*station.bodies, station.support],
        instances=[
            workspace._instance(place, arm.rig if place == arm.base else None)
            for place in station.places
        ],
        start_motion=motion,
    )


def round_setup(seed):
    return setup(LIFT.action, shuffle(seed)["object"], seed)


def record(workspace, seed, demo=True, *, action="lift", object_key=None):
    """Save the policy capture and four HD views unless explicitly collecting data only."""
    from . import workspace_runs

    recipe = shuffle(seed, action)
    settings = dict(seed=seed, demo=demo, design=recipe["design"], object=recipe["object"])
    if object_key is not None:
        settings.update(object=object_key, fixed_object=True)
    return workspace_runs.run(
        workspace,
        recipe["scene"],
        action,
        "teacher",
        settings,
    )


def run(action, object_key, *, seed=100, control="teacher", preview=False):
    """Simulate and score one pickup without cameras."""
    from .kitchen import action_info
    from .kitchen.outcomes import score
    from .kitchen.station import build_station
    from .kitchen.trials import run_controller

    spec = resolve(action, object_key, seed)
    if control not in ("teacher", "weak", "stationary"):
        raise ValueError("Choose teacher, weak or stationary control")
    playback = {}
    station = build_station(seed, **spec)
    data = run_controller(station, control)
    outcome = score(station, data)
    instruction = station.instruction
    if preview:
        from .scene_trials import replay_motion
        from .sensor_sources import KitchenArm

        # Score all 250 Hz samples. Send a lighter 25 Hz preview including the last pose.
        stride = 10
        playback = dict(
            motion=replay_motion(KitchenArm(station, data), len(data["effort"]), stride=stride),
            times=[*data["time_s"][:-1:stride].tolist(), float(data["time_s"][-1])],
        )
    return dict(
        action=action,
        object=object_key,
        seed=seed,
        control=control,
        instruction=instruction,
        outcome=outcome,
        scene=spec["room"],
        design=spec["design"],
        **action_info(station, data["q"]),
        **playback,
    )


def main(argv=None):
    import argparse
    import json
    from secrets import randbits

    parser = argparse.ArgumentParser(prog="roboscenario task", description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    replay = actions.add_parser(
        "replay", help="Recheck a VLA episode using its saved motor commands"
    )
    replay.add_argument("pairs", help="Single native VLA episode ZIP")
    for task in TASKS:
        command = actions.add_parser(task.action, help=task.label, description=task.criteria)
        command.add_argument("object", nargs="?", choices=[t.key for t in task.targets])
        command.add_argument("--seed", type=int, default=randbits(32))
        command.add_argument(
            "--control", choices=("teacher", "weak", "stationary"), default="teacher"
        )
    args = parser.parse_args(argv)
    try:
        if args.action == "replay":
            from .kitchen.replay import verify_pairs

            result = verify_pairs(args.pairs)
        else:
            result = run(
                args.action,
                args.object or shuffle(args.seed, args.action)["object"],
                seed=args.seed,
                control=args.control,
            )
    except (ValueError, OSError) as exc:
        (replay if args.action == "replay" else parser).error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result["outcome"]["passed"] else 1
