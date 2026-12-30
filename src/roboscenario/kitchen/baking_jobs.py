"""Pastry preparation and baking equipment on the clear part of a counter."""

from .jobs import BAKES
from .meal_jobs import BISCUITS
from .service_jobs import Activity
from .surface_jobs import work

LINERS = ("paper_liner", "pleated_liner", "silicone_liner")
TRUFFLES = ("hazelnut_truffle", "milk_truffle", "dark_truffle")
CREAMS = ("praline", "vanilla_praline", "almond_praline")
BERRIES = ("garden_berry", "wild_berry", "alpine_berry")
KIWI = ("green_kiwi", "gold_kiwi", "sun_kiwi")
BUTTER = ("butter_pat", "salted_butter", "baking_butter")
BRUSHES = ("pastry_bristles", "pastry_mop", "silicone_brush")
SMOOTHERS = ("icing_spreader", "frosting_spoon", "ganache_spatula")


def bake(name, label, goal, *moves):
    return Activity(name, label, "baking", goal, moves)


BAKING = (
    bake(
        "line_muffin_pan",
        "Fit three fluted liners in the muffin pan from back to front",
        "muffin_pan",
        (LINERS, "Lift the first liner", "Seat it in the far well"),
        (LINERS, "Take the center liner", "Fit it in the center well"),
        (LINERS, "Pick up the last liner", "Line the near well"),
    ),
    bake(
        "cool_muffin_pair",
        "Move the muffins from their baking cups to opposite corners of the cooling rack",
        "muffin_rack",
        (
            BAKES,
            "Lift the back muffin out of the pan",
            "Put it in the back left corner of the rack",
        ),
        (BAKES, "Lift the other muffin", "Set it at the front right"),
    ),
    bake(
        "box_chocolates",
        "Pack a four-piece box with matching chocolates on each diagonal",
        "bonbon_box",
        (TRUFFLES, "Lift the first truffle", "Place it at the back left"),
        (CREAMS, "Lift a praline", "Place it at the back right"),
        (CREAMS, "Take the other praline", "Set it at the front left"),
        (TRUFFLES, "Take the final truffle", "Fill the front right corner"),
    ),
    bake(
        "arrange_fruit_tart",
        "Garnish the tart with two strawberries and a kiwi slice in a triangle",
        "fruit_tart",
        (BERRIES, "Lift a strawberry", "Set it at the far edge of the tart"),
        (KIWI, "Lift a kiwi slice", "Set it at the near left"),
        (BERRIES, "Take the other berry", "Place it at the near right"),
    ),
    bake(
        "serve_cookie_pair",
        "Serve a cookie alongside each of two drinks on a shared tray",
        "drink_tray",
        (BISCUITS, "Take the first cookie from the rack", "Place it beside the far drink"),
        (BISCUITS, "Take the other cookie", "Serve beside the near drink"),
    ),
    work(
        "butter_loaf_pan",
        "Butter the base of the loaf pan with overlapping lengthwise strokes",
        "loaf_pan",
        BUTTER,
        "Pick up the wrapped butter",
        "Run the exposed end along three lanes",
        "Set the butter in its dish",
        site="baking",
    ),
    work(
        "brush_strudel",
        "Brush the top of the strudel in four parallel passes",
        "strudel",
        BRUSHES,
        "Pick up the pastry brush",
        "Cover the pastry with short crosswise strokes",
        "Place the brush in its rest",
        site="baking",
    ),
    work(
        "smooth_frosting",
        "Smooth frosting from the middle of the cake to the edge in a spiral",
        "frosted_cake",
        SMOOTHERS,
        "Lift the cake smoother",
        "Follow an expanding spiral across the frosting",
        "Set the tool aside",
        site="baking",
    ),
)
