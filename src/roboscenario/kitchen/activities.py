"""Multi-object kitchen activities. Each goal corresponds to a scored motion."""

from dataclasses import dataclass

from .jobs import (
    BAKES,
    BOTTLES,
    BRUSHES,
    CITRUS,
    CUPS,
    DESSERT,
    EGGS,
    FRUIT,
    SPONGES,
    SPOONS,
    SWEET,
    TONGS,
)

FORKS = ("salad_fork", "dinner_fork", "dessert_fork")
KNIVES = ("butter_knife", "jam_spreader", "cheese_knife")
NAPKINS = ("linen_napkin", "cotton_napkin", "striped_napkin")
CREAM = ("milk_jug", "cream_jug", "oat_jug")
SUGAR = ("sugar_pot", "sugar_bowl", "sugar_jar")
ROLLS = ("brioche_roll", "sesame_roll", "wheat_roll")
SALT = ("salt_cellar", "salt_shaker", "sea_salt")
PEPPER = ("pepper_mill", "pepper_pot", "pepper_shaker")
DISHES = ("dip_bowl", "salsa_cup", "sauce_dish")


@dataclass(frozen=True)
class Activity:
    name: str
    label: str
    site: str
    goal: str
    moves: tuple[tuple[tuple[str, str, str], str, str], ...]

    between: tuple[str, ...] = ()

    @property
    def objects(self):
        return self.moves[0][0]

    @property
    def steps(self):
        return tuple(step for _, pick, place in self.moves for step in (pick, *self.between, place))


def dining(name, label, goal, *moves):
    return Activity(name, label, "table", goal, moves)


DINING = (
    dining(
        "set_cutlery",
        "Lay the fork to the left and the spreader to the right of the dinner plate",
        "dinner_place",
        (FORKS, "Pick up the fork", "Lay it on the left"),
        (KNIVES, "Pick up the spreader", "Lay it on the right"),
    ),
    dining(
        "serve_bread",
        "Serve a roll on the bread plate with a spreader beside it",
        "bread_plate",
        (ROLLS, "Lift the bread roll", "Center it on the bread plate"),
        (KNIVES, "Lift the spreader", "Lay it to the right"),
    ),
    dining(
        "set_breakfast",
        "Stand an egg in its cup and set out a breakfast spoon",
        "egg_setting",
        (EGGS, "Lift the egg", "Set it upright in the egg cup"),
        (SPOONS, "Lift the spoon", "Set it on the right"),
    ),
    dining(
        "pouring_set",
        "Bring the creamer and covered sugar bowl to the coffee tray",
        "coffee_service",
        (CREAM, "Lift the creamer", "Set it at the far end"),
        (SUGAR, "Lift the sugar bowl", "Set it at the near end"),
    ),
    dining(
        "share_preserves",
        "Put the preserves on the bread board and lay the spreader beside them",
        "bread_board",
        (SWEET, "Pick up the preserves", "Put the jar on the board"),
        (KNIVES, "Lift the spreader", "Put it beside the jar"),
    ),
    dining(
        "set_lunch_place",
        "Set a napkin and a dipping dish on opposite sides of a lunch plate",
        "lunch_place",
        (NAPKINS, "Lift the folded napkin", "Lay it to the left"),
        (DISHES, "Lift the dipping dish", "Set it to the right"),
    ),
    dining(
        "clear_flatware",
        "Clear a fork and spreader into separate slots of a cutlery tray",
        "cutlery_tray",
        (FORKS, "Collect the fork", "Set it in the left slot"),
        (KNIVES, "Collect the spreader", "Set it in the right slot"),
    ),
    dining(
        "clear_coffee",
        "Clear the cup from its saucer and the spoon into the return tray",
        "return_tray",
        (CUPS, "Lift the cup off the saucer", "Put the cup in the tray"),
        (SPOONS, "Pick up the used spoon", "Lay the spoon beside the cup"),
    ),
    dining(
        "lay_soup_place",
        "Set a folded napkin and soup spoon around the soup bowl",
        "soup_place",
        (NAPKINS, "Lift the folded napkin", "Set it to the left of the bowl"),
        (SPOONS, "Pick up the spoon", "Lay it to the right of the bowl"),
    ),
    dining(
        "set_salt_pepper",
        "Put salt and pepper on opposite ends of the condiment stand",
        "condiment_stand",
        (SALT, "Lift the salt", "Set it on the far end"),
        (PEPPER, "Lift the pepper", "Set it on the near end"),
    ),
    dining(
        "serve_fruit_course",
        "Serve fruit in the compote bowl and provide a dessert fork",
        "compote",
        (FRUIT, "Pick up the fruit", "Set it in the bowl"),
        (FORKS, "Pick up the dessert fork", "Place it on the right"),
    ),
    dining(
        "serve_muffin",
        "Serve a muffin with a small dish of preserves",
        "pastry_service",
        (BAKES, "Lift a muffin", "Center it on the plate"),
        (SWEET, "Lift the preserves", "Stand the jar to the right"),
    ),
    dining(
        "set_brunch",
        "Set a brunch place with a roll, a napkin and a fork",
        "brunch",
        (ROLLS, "Pick up the roll", "Serve it on the plate"),
        (NAPKINS, "Lift the napkin", "Put it on the right"),
        (FORKS, "Pick up the fork", "Place it on the left"),
    ),
    dining(
        "dress_espresso",
        "Arrange a demitasse, sugar bowl and creamer for espresso",
        "espresso_service",
        (CUPS, "Lift the cup", "Put it on the saucer"),
        (SUGAR, "Lift the sugar bowl", "Serve it to the right"),
        (CREAM, "Lift the creamer", "Serve it to the left"),
    ),
    dining(
        "assemble_condiments",
        "Stand a cruet between salt and pepper on a shared tray",
        "condiment_tray",
        (BOTTLES, "Lift the cruet", "Center it on the tray"),
        (PEPPER, "Lift the pepper", "Place it to the right"),
        (SALT, "Lift the salt", "Place it to the left"),
    ),
    dining(
        "serve_pastry_selection",
        "Plate a muffin and a roll, then set down the serving tongs",
        "pastry_selection",
        (BAKES, "Lift the muffin", "Serve it on the center plate"),
        (ROLLS, "Lift the roll", "Place it on the right plate"),
        (TONGS, "Pick up the tongs", "Set them on the left"),
    ),
)
PEARS = ("pear", "apple", "kiwi")
TOMATOES = ("roma_tomato", "salad_tomato", "vine_tomato")


def rinse(name, label, goal, *moves):
    return Activity(
        name,
        label,
        "sink",
        goal,
        moves,
        ("Dip into the water", "Swish back and forth", "Lift clear and drain"),
    )


WASHING = (
    rinse(
        "wash_citrus",
        "Wash the citrus fruit and drain it onto the cutting board",
        "juice_board",
        (CITRUS, "Lift the citrus fruit", "Set it on the juice board"),
    ),
    rinse(
        "wash_tomato",
        "Rinse the tomato and transfer it to a colander",
        "colander",
        (TOMATOES, "Pick up the tomato", "Release inside the colander"),
    ),
    rinse(
        "rinse_sponge",
        "Rinse the scrub sponge in the sink and leave it on the ribbed holder",
        "sponge_rest",
        (SPONGES, "Lift the sponge", "Put it on the ribbed holder"),
    ),
    rinse(
        "wash_fork",
        "Wash the fork tines and return the fork to the cutlery drainer",
        "cutlery_drainer",
        (FORKS, "Lift by the fork handle", "Lay it in the drainer"),
    ),
    rinse(
        "rinse_brush",
        "Dip and rinse the brush bristles before resting the brush across the rack",
        "brush_rack",
        (BRUSHES, "Grasp the brush", "Rest it across the rack"),
    ),
    rinse(
        "wash_tongs",
        "Swish the serving tongs in the wash basin and park them on a drip mat",
        "drip_mat",
        (TONGS, "Lift the tongs", "Rest them on the mat"),
    ),
    rinse(
        "wash_snack_pair",
        "Wash two different fruits for a snack and arrange them on separate plates",
        "snack_plates",
        (PEARS, "Pick up the larger fruit", "Serve it on the far plate"),
        (FRUIT, "Take the smaller fruit", "Serve it on the near plate"),
    ),
    rinse(
        "rinse_salsa_produce",
        "Rinse the tomato and citrus in turn and move both onto the salsa board",
        "salsa_board",
        (TOMATOES, "Lift the tomato", "Set it at the far end"),
        (CITRUS, "Lift the citrus", "Set it at the near end"),
    ),
    rinse(
        "wash_coffee_service",
        "Wash the outside base of the espresso cup and its spoon, then leave them to drain",
        "coffee_drainer",
        (CUPS, "Lift the empty cup", "Stand on the draining board"),
        (SPOONS, "Pick up the spoon", "Lay beside the cup"),
    ),
    rinse(
        "rinse_dipping_set",
        "Rinse the dipping dish exterior and spreader and set them out to dry",
        "dip_drainer",
        (DISHES, "Take the dipping dish", "Set it on the drying mat"),
        (KNIVES, "Take the spreader", "Lay alongside the dish"),
    ),
    rinse(
        "rinse_cleanup_kit",
        "Rinse a sponge and brush and sort them onto separate drying rests",
        "tool_rests",
        (SPONGES, "Lift the sponge", "Put it in the sponge rest"),
        (BRUSHES, "Lift the brush", "Park it on the tool rest"),
    ),
    rinse(
        "wash_fruit_salad",
        "Rinse a citrus fruit and a sweet fruit and drain them together in a strainer",
        "salad_strainer",
        (CITRUS, "Pick the citrus fruit", "Lower it into the far end"),
        (PEARS, "Pick the second fruit", "Lower it into the near end"),
    ),
)
PADDLES = ("bamboo_paddle", "maple_paddle", "silicone_paddle")
WHISKS = ("balloon_whisk", "coil_whisk", "sauce_whisk")
MASHERS = ("potato_masher", "bean_masher", "pulp_masher")
BASTERS = ("oil_brush", "silicone_baster", "basting_mop")
SPATULAS = ("flex_scraper", "sauce_spatula", "silicone_scraper")
SPOON_STICKS = ("soup_stirrer", "wooden_stirrer", "stew_paddle")
MUSHROOMS = ("button_mushroom", "chestnut_mushroom", "cremini")
BUNS = ("bao", "steamed_bun", "milk_bun")
DUMPLINGS = ("chive_dumpling", "shrimp_dumpling", "cabbage_dumpling")
MEDALLIONS = ("sausage_round", "veggie_medallion", "turkey_patty")
HASH = ("potato_cake", "hash_brown", "rosti")
PEPPERS = ("yellow_pepper", "green_pepper", "red_pepper")
PANCAKES = ("oat_pancake", "buttermilk_pancake", "buckwheat_pancake")


def operate(name, label, tools, dish, verb):
    return Activity(
        name,
        label,
        "range",
        "tool_rest",
        ((tools, "Lift the tool from the stand", "Park it on the tool rest"),),
        (f"Lower the tip into the {dish}", verb, "Withdraw above the pan"),
    )


def hob(name, label, goal, *moves):
    return Activity(name, label, "range", goal, moves)


COOKING = (
    operate(
        "stir_soup",
        "Stir the soup in two complete circles and rest the spoon",
        SPOON_STICKS,
        "soup",
        "Stir twice around the pot",
    ),
    operate(
        "whisk_custard",
        "Whisk the custard in a figure eight and put the whisk aside",
        WHISKS,
        "custard",
        "Whisk through both lobes twice",
    ),
    operate(
        "mash_potatoes",
        "Mash the potatoes at three points in the saucepan and set the masher down",
        MASHERS,
        "potatoes",
        "Press at three separate points",
    ),
    operate(
        "oil_griddle",
        "Use the basting brush to spread oil along three lanes of the griddle",
        BASTERS,
        "oil",
        "Brush three parallel runs",
    ),
    operate(
        "scrape_sauce",
        "Sweep the edges of the sauce pan with a scraper and return it to the rest",
        SPATULAS,
        "sauce",
        "Trace the inside perimeter",
    ),
    operate(
        "fold_polenta",
        "Fold the polenta in from both sides with the paddle",
        PADDLES,
        "polenta",
        "Draw both edges into the center",
    ),
    hob(
        "load_steamer",
        "Arrange a dumpling and a bun in separate halves of the steamer",
        "steam_basket",
        (DUMPLINGS, "Lift the dumpling", "Place at the far side of the steamer"),
        (BUNS, "Lift the bun", "Place on the near side"),
    ),
    hob(
        "start_egg_pot",
        "Lower two eggs from their holders into the egg pot one at a time",
        "egg_pot",
        (EGGS, "Lift the first egg", "Place it at the far end"),
        (EGGS, "Lift the second egg", "Set it beside the first"),
    ),
    hob(
        "start_water_bath",
        "Set two dessert ramekins in the shallow water bath on the stove",
        "bain_marie",
        (DESSERT, "Pick up the first ramekin", "Set it into the bath"),
        (DESSERT, "Pick up the other ramekin", "Lower it beside the first"),
    ),
    hob(
        "saute_peppers",
        "Start a vegetable sauté with pepper and mushroom in the skillet",
        "saute_pan",
        (PEPPERS, "Lift the pepper piece", "Place it in the skillet"),
        (MUSHROOMS, "Pick up the mushroom", "Set it next to the pepper"),
    ),
    hob(
        "load_breakfast_griddle",
        "Put a potato cake and a breakfast patty on opposite halves of the griddle",
        "breakfast_griddle",
        (HASH, "Lift the potato cake", "Put it on the far side"),
        (MEDALLIONS, "Pick up the patty", "Set on the near side"),
    ),
    hob(
        "unload_dim_sum",
        "Move the steamed dumpling and bun to separate serving dishes",
        "dim_sum_plates",
        (DUMPLINGS, "Retrieve the steamed dumpling", "Plate the dumpling"),
        (BUNS, "Retrieve the bun", "Serve it on the second plate"),
    ),
    hob(
        "plate_savory_breakfast",
        "Serve the cooked patty with a griddled tomato on the same platter",
        "breakfast_platter",
        (MEDALLIONS, "Lift the breakfast patty from the griddle", "Set it on the platter"),
        (TOMATOES, "Take the tomato", "Plate beside the patty"),
    ),
    hob(
        "stack_pancakes",
        "Build a two-high stack of pancakes from the griddle on the breakfast plate",
        "pancake_stack",
        (PANCAKES, "Lift the first pancake", "Center on the plate"),
        (PANCAKES, "Lift the second pancake", "Stack on top of the first"),
    ),
    hob(
        "serve_soft_eggs",
        "Take two soft-boiled eggs from the pot and stand them upright in egg cups",
        "egg_cups",
        (EGGS, "Pick up the first egg", "Seat it in its cup"),
        (EGGS, "Take the remaining egg", "Stand it in the other cup"),
    ),
    hob(
        "serve_mushroom_hash",
        "Serve the potato cake from the skillet and top it with the mushroom",
        "mushroom_hash",
        (HASH, "Lift the potato cake from the pan", "Place it on the plate"),
        (MUSHROOMS, "Retrieve the mushroom", "Set it on the potato cake"),
    ),
)
ACTIVITIES = {item.name: item for item in (*DINING, *WASHING, *COOKING)}
