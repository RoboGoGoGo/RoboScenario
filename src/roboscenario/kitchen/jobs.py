"""Counter tasks defined by physical start fixtures, goals and eligible objects."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Job:
    name: str
    label: str
    objects: tuple[str, ...]
    source: str
    goal: str
    cue: str = ""

    @property
    def steps(self):
        if self.cue in PAIR_STEPS:
            return PAIR_STEPS[self.cue]
        if self.goal == "hold":
            return ("Grasp the requested item", "Lift and hold it clear")
        return (
            "Lift from the " + self.source.replace("_", " "),
            "Align over the " + self.goal.replace("_", " "),
            "Set down and release",
        )


FRUIT = ("plum", "lime", "apricot")
VEG = ("garlic", "salad_tomato", "lime")
BAKES = ("berry_muffin", "chocolate_muffin", "oat_muffin")
EGGS = ("white_egg", "brown_egg", "speckled_egg")
CITRUS = ("lemon", "lime", "key_lime")
DESSERT = ("custard", "pudding", "souffle")
PREP = (
    Job(
        "select_citrus",
        "Pick the citrus fruit from the mixed fruit",
        CITRUS,
        "counter",
        "hold",
        "citrus",
    ),
    Job(
        "select_smallest",
        "Pick the smallest of the three fruits",
        ("apricot", "plum", "kiwi"),
        "counter",
        "hold",
        "smallest",
    ),
    Job(
        "select_middle",
        "Pick the middle fruit between two matching fruits",
        FRUIT,
        "counter",
        "hold",
        "between",
    ),
    Job(
        "select_odd_one",
        "Pick the fruit that does not have a matching partner",
        ("apple", "kiwi", "plum"),
        "counter",
        "hold",
        "odd",
    ),
    Job(
        "empty_fruit_bowl",
        "Take the last fruit out of the bowl and put it on the cutting board",
        FRUIT,
        "fruit_bowl",
        "cutting_board",
    ),
    Job(
        "add_ingredient",
        "Move the ingredient from the cutting board into the mixing bowl",
        VEG,
        "cutting_board",
        "mixing_bowl",
    ),
    Job(
        "remove_bruised_fruit",
        "Move the bruised fruit to the compost tray",
        ("plum", "pear", "apple"),
        "counter",
        "compost_tray",
        "bruise",
    ),
    Job(
        "fill_fruit_basket",
        "Fill the gap between the fruits in the basket",
        FRUIT,
        "counter",
        "produce_basket",
        "gap",
    ),
    Job(
        "weigh_produce",
        "Center the produce on the kitchen scale",
        ("lemon", "apple", "pear"),
        "produce_basket",
        "scale",
    ),
    Job(
        "unload_scale",
        "Take the weighed produce off the scale and put it on the serving plate",
        ("kiwi", "plum", "salad_tomato"),
        "scale",
        "serving_plate",
    ),
    Job("stand_egg", "Stand the egg upright in the egg cup", EGGS, "counter", "egg_cup"),
    Job(
        "take_egg",
        "Lift the egg from its cup and set it in the prep bowl",
        EGGS,
        "egg_cup",
        "prep_bowl",
    ),
    Job(
        "cool_dessert",
        "Move the dessert ramekin from the baking sheet to a trivet",
        DESSERT,
        "baking_sheet",
        "trivet",
    ),
    Job(
        "load_ramekin",
        "Put the ramekin in the free spot on the baking sheet",
        ("flan_dish", "ceramic_pot", "fluted_dish"),
        "counter",
        "baking_sheet",
        "pair",
    ),
    Job(
        "plate_muffin",
        "Take a muffin from the cooling rack and put it on a plate",
        BAKES,
        "cooling_rack",
        "serving_plate",
    ),
)

CUPS = ("espresso_cup", "tea_cup", "coffee_tumbler")
CANS = ("citrus_soda", "seltzer", "ginger_ale")
TINS = ("chamomile_tin", "green_tea_tin", "earl_grey_tin")
SPICES = ("cinnamon", "paprika", "turmeric")
BOTTLES = ("olive_oil", "vinegar", "sesame_oil")
SAUCES = ("hot_sauce", "soy_sauce", "mustard")
SWEET = ("honey", "marmalade", "berry_jam")
PANTRY = (
    Job("cup_on_saucer", "Center a cup on its empty saucer", CUPS, "counter", "saucer"),
    Job(
        "clear_teacup",
        "Clear a used cup from its saucer into the wash tray",
        CUPS,
        "saucer",
        "wash_tray",
    ),
    Job("return_tea_tin", "Put the loose tea tin in the tea chest", TINS, "tea_board", "tea_chest"),
    Job(
        "serve_cream",
        "Set the creamer beside the sugar bowl",
        ("milk_jug", "cream_jug", "oat_jug"),
        "counter",
        "tea_board",
        "sugar",
    ),
    Job(
        "sugar_for_coffee",
        "Add a sugar bowl to the coffee tray",
        ("sugar_pot", "sugar_bowl", "sugar_jar"),
        "counter",
        "coffee_tray",
        "coffee",
    ),
    Job(
        "pair_shakers",
        "Put the pepper shaker beside the salt shaker",
        ("pepper_mill", "pepper_pot", "pepper_shaker"),
        "counter",
        "condiment_stand",
        "salt",
    ),
    Job(
        "fetch_spice",
        "Move the spice jar out of the organizer to the prep board",
        SPICES,
        "spice_rack",
        "cutting_board",
        "from_row",
    ),
    Job(
        "refill_spice_rack",
        "Return the missing spice jar to the gap in the rack",
        SPICES,
        "counter",
        "spice_rack",
        "to_row",
    ),
    Job(
        "stow_cruet",
        "Store the oil or vinegar bottle upright in the cruet caddy",
        BOTTLES,
        "counter",
        "cruet_caddy",
        "pair_cruets",
    ),
    Job(
        "serve_sauce",
        "Take a sauce bottle from the caddy to the serving tray",
        SAUCES,
        "sauce_caddy",
        "serving_tray",
        "sauce",
    ),
    Job(
        "remove_spread",
        "Take the spread off the breakfast tray and set it on a cork mat",
        SWEET,
        "breakfast_tray",
        "trivet",
        "breakfast",
    ),
    Job("chill_can", "Put a drink can in the open cooler", CANS, "counter", "cooler"),
    Job(
        "serve_cold_drink", "Transfer a can from the cooler to a coaster", CANS, "cooler", "coaster"
    ),
    Job(
        "select_short_tin",
        "Pick the shortest of the three pantry tins",
        TINS,
        "counter",
        "hold",
        "height",
    ),
    Job(
        "line_up_cans",
        "Complete the row of cans on the pantry tray",
        CANS,
        "counter",
        "pantry_tray",
        "row",
    ),
)

SPOONS = ("soup_spoon", "tasting_spoon", "dessert_spoon")
SPONGES = ("scrubber", "cellulose_sponge", "foam_sponge")
TONGS = ("salad_tongs", "toast_tongs", "sugar_tongs")
BRUSHES = ("dish_brush", "bottle_brush", "vegetable_brush")
HOME = (
    Job(
        "lay_spoon",
        "Lay a spoon to the right of the soup bowl",
        SPOONS,
        "cutlery_tray",
        "counter",
        "bowl",
    ),
    Job(
        "clear_spoon",
        "Put the used spoon from beside the plate into the cutlery tray",
        SPOONS,
        "counter",
        "cutlery_tray",
        "plate",
    ),
    Job(
        "fetch_tongs",
        "Move tongs from the utensil bin to the serving board",
        TONGS,
        "utensil_bin",
        "serving_board",
    ),
    Job(
        "prepare_peeler",
        "Put a peeler beside the produce on the prep board",
        ("y_peeler", "swivel_peeler", "wide_peeler"),
        "counter",
        "prep_board",
    ),
    Job(
        "park_pastry_brush",
        "Move the pastry brush from the baking sheet to its drip tray",
        ("glaze_brush", "butter_brush", "basting_brush"),
        "baking_sheet",
        "drip_tray",
    ),
    Job(
        "dry_brush",
        "Put the dish brush from the wash tray on the drying rack",
        BRUSHES,
        "wash_tray",
        "drying_rack",
    ),
    Job(
        "store_sponge",
        "Put a sponge into the empty side of the sink caddy",
        SPONGES,
        "counter",
        "sink_caddy",
    ),
    Job(
        "drain_sponge",
        "Take the sponge from the caddy to the drain board",
        SPONGES,
        "sink_caddy",
        "drain_board",
    ),
    Job(
        "lay_napkin",
        "Lay a folded napkin to the left of the place setting",
        ("linen_napkin", "cotton_napkin", "striped_napkin"),
        "napkin_holder",
        "counter",
        "setting",
    ),
    Job(
        "return_soap",
        "Center the bar of soap on the ridged soap dish",
        ("lavender_soap", "citrus_soap", "mint_soap"),
        "counter",
        "soap_dish",
    ),
    Job(
        "tea_for_one",
        "Set a cup on a saucer and lay a spoon beside it",
        CUPS,
        "counter",
        "tea_setting",
        "tea",
    ),
    Job(
        "prepare_dip",
        "Put a dipping dish and seasoning jar on a serving tray",
        ("dip_dish", "dressing_dish", "salsa_dish"),
        "counter",
        "dip_tray",
        "dip",
    ),
    Job(
        "pack_lunch",
        "Pack fruit and a muffin in separate lunchbox compartments",
        FRUIT,
        "counter",
        "lunchbox",
        "lunch",
    ),
    Job(
        "clear_prep_board",
        "Clear the board by moving fruit to the bowl and garlic to the dish",
        FRUIT,
        "cutting_board",
        "bowl_and_dish",
        "clear",
    ),
    Job(
        "order_tins",
        "Arrange two pantry tins from short to tall on the shelf",
        TINS,
        "counter",
        "counter_shelf",
        "order",
    ),
)

PAIR_STEPS = {
    "tea": ("Lift the cup", "Set it on the saucer", "Lift the spoon", "Lay it to the right"),
    "dip": (
        "Lift the dish",
        "Set it on the tray",
        "Lift the seasoning jar",
        "Stand it beside the dish",
    ),
    "lunch": (
        "Lift the fruit",
        "Fill the far compartment",
        "Lift the muffin",
        "Fill the near compartment",
    ),
    "clear": ("Lift the fruit", "Set it in the bowl", "Lift the garlic", "Set it on the dish"),
    "order": (
        "Lift the shorter tin",
        "Place it on the left",
        "Lift the taller tin",
        "Place it on the right",
    ),
}

JOBS = {job.name: job for job in (*PREP, *PANTRY, *HOME)}
