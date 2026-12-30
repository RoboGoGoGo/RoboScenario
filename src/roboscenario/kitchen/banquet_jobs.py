"""Table service on the dining surfaces already present in the kitchen."""

from .baking_jobs import BERRIES, KIWI
from .jobs import CUPS, DESSERT, SPOONS
from .meal_jobs import BISCUITS, CHEESE, SLICES
from .service_jobs import DISHES, FORKS, KNIVES, NAPKINS, ROLLS, dining

WAFFLES = ("buttermilk_waffle", "buckwheat_waffle", "belgian_waffle")
RED_DIP = ("roasted_pepper_dip", "tomato_relish", "red_salsa")
GREEN_DIP = ("basil_pesto", "green_salsa", "herb_chutney")
WHITE_DIP = ("garlic_dip", "yogurt_dip", "onion_dip")

BANQUET = (
    dining(
        "set_dinner_place",
        "Set a dinner place with a fork, spreader, spoon and folded napkin",
        "formal_place",
        (FORKS, "Take the fork", "Set it left of the plate"),
        (KNIVES, "Select the spreader", "Lay it on the right"),
        (SPOONS, "Pick up the spoon", "Put it outside the spreader"),
        (NAPKINS, "Take the folded napkin", "Set it outside the fork"),
    ),
    dining(
        "clear_dessert_place",
        "Clear the cup, spoon, small dish and napkin to a divided return tray",
        "return_tray",
        (CUPS, "Take the empty cup", "Stand it at the back of the tray"),
        (SPOONS, "Pick up the spoon", "Put it in the utensil lane"),
        (DISHES, "Lift the small dish", "Set it in front of the cup"),
        (NAPKINS, "Take the napkin", "Put it in the linen section"),
    ),
    dining(
        "serve_two_guests",
        "Set out two matching cups and serve a cookie beside each one",
        "paired_service",
        (CUPS, "Lift the first cup", "Stand it on the left saucer"),
        (CUPS, "Lift the matching cup", "Set it on the right saucer"),
        (BISCUITS, "Take a cookie", "Serve it outside the left cup"),
        (BISCUITS, "Take the remaining cookie", "Serve it outside the right cup"),
    ),
    dining(
        "present_dips",
        "Arrange the red, green and white dips in order and serve a bread roll alongside",
        "dip_flight",
        (GREEN_DIP, "Pick up the green dip", "Place it on the center coaster"),
        (RED_DIP, "Lift the red dip", "Set it to the left of the green dip"),
        (WHITE_DIP, "Collect the white dip", "Set it to the right"),
        (ROLLS, "Take the bread roll", "Put it on the bread plate"),
    ),
    dining(
        "plate_waffle_pair",
        "Plate two mini waffles, then top the left one with a berry and the right one with kiwi",
        "waffle_pair",
        (WAFFLES, "Collect the first waffle", "Set it on the left plate"),
        (WAFFLES, "Collect the second waffle", "Set it on the right plate"),
        (BERRIES, "Take the berry", "Center it on the left waffle"),
        (KIWI, "Pick up the kiwi slice", "Place it on the right waffle"),
    ),
    dining(
        "assemble_caprese_board",
        "Center the roll and alternate tomato and mozzarella on both sides of the board",
        "caprese_board",
        (ROLLS, "Select the roll", "Set it in the middle"),
        (SLICES, "Take a tomato slice", "Place it just left of the roll"),
        (CHEESE, "Lift the first cheese portion", "Put it beyond that tomato"),
        (CHEESE, "Take the remaining cheese", "Place it to the right of the roll"),
        (SLICES, "Lift the second tomato slice", "Finish the right end of the board"),
    ),
    dining(
        "change_to_dessert",
        "Clear the bread course, serve dessert in its place and lay out a clean spoon and napkin",
        "dessert_change",
        (DISHES, "Take the used dipping dish", "Set it on the return tray"),
        (KNIVES, "Remove the spreader", "Lay it in the tray beside the dish"),
        (DESSERT, "Take the dessert", "Serve it on the vacated saucer"),
        (SPOONS, "Take the fresh spoon", "Replace the spreader with the spoon"),
        (NAPKINS, "Lift the clean napkin", "Place it to the left of the dessert"),
    ),
)
