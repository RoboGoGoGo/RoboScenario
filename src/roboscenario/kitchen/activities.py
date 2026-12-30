"""Multi-object kitchen activities. Each goal corresponds to a scored motion."""

from dataclasses import dataclass

from .jobs import BAKES, BOTTLES, BRUSHES, CITRUS, CUPS, EGGS, FRUIT, SPONGES, SPOONS, SWEET, TONGS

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
ACTIVITIES = {item.name: item for item in (*DINING, *WASHING)}
