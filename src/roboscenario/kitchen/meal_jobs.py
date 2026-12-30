"""Compositional meals built from separately grasped ingredients."""

from .jobs import CANS, CITRUS, EGGS, FRUIT
from .service_jobs import (
    BUNS,
    DISHES,
    DUMPLINGS,
    HASH,
    KNIVES,
    MUSHROOMS,
    PEARS,
    PEPPERS,
    TOMATOES,
    Activity,
)

BASES = ("brioche_base", "sesame_base", "wheat_base")
PATTIES = ("beef_slider", "bean_slider", "turkey_slider")
CROWNS = ("brioche_crown", "sesame_crown", "wheat_crown")
BISCUITS = ("vanilla_cookie", "cocoa_cookie", "oat_cookie")
FILLINGS = ("marshmallow", "vanilla_cream", "chocolate_cream")
TOAST = ("rye_toast", "sourdough_toast", "country_toast")
AVOCADO = ("avocado_rose", "avocado_slice", "avocado_mound")
RICE = ("sesame_onigiri", "rice_ball", "nori_onigiri")
CHEESE = ("buffalo_mozzarella", "fresh_mozzarella", "burrata_slice")
SLICES = ("roma_slice", "plum_tomato_slice", "vine_tomato_slice")
COVERS = ("bamboo_lid", "bento_lid", "lunch_lid")


def meal(name, label, goal, *moves):
    return Activity(name, label, "meal", goal, moves)


MEALS = (
    meal(
        "build_slider",
        "Make a slider by sandwiching the patty between the bun halves",
        "slider_plate",
        (BASES, "Lift the bottom bun", "Center it on the plate"),
        (PATTIES, "Pick up the patty", "Layer it on the bun"),
        (CROWNS, "Take the bun crown", "Cap the slider"),
    ),
    meal(
        "sandwich_cookie",
        "Assemble a filled sandwich cookie on the dessert plate",
        "cookie_plate",
        (BISCUITS, "Pick up the base biscuit", "Lay it on the plate"),
        (FILLINGS, "Lift the filling", "Center it on the biscuit"),
        (BISCUITS, "Lift the other biscuit", "Close the sandwich"),
    ),
    meal(
        "caprese_stack",
        "Make a tomato and mozzarella stack with the cheese in the middle",
        "caprese_plate",
        (SLICES, "Pick up a tomato slice", "Start the stack"),
        (CHEESE, "Lift the mozzarella", "Center the cheese on the tomato"),
        (SLICES, "Take the second slice", "Top the mozzarella"),
    ),
    meal(
        "top_avocado_toast",
        "Top toast with avocado and serve it beside a spreader",
        "toast_plate",
        (TOAST, "Pick up the toast", "Set it on the plate"),
        (AVOCADO, "Take the avocado", "Top the toast"),
        (KNIVES, "Collect the spreader", "Place to the right of the toast"),
    ),
    meal(
        "serve_open_rolls",
        "Make two open-faced rolls with different toppings",
        "open_roll_plates",
        (BASES, "Pick up the first roll base", "Set it on the far plate"),
        (CHEESE, "Pick up the cheese", "Top the far roll"),
        (BASES, "Collect the other base", "Lay it on the near plate"),
        (SLICES, "Pick up the tomato", "Top the near roll"),
    ),
    meal(
        "plate_two_hash_cakes",
        "Serve two potato cakes, one topped with a mushroom and one with a patty",
        "hash_plates",
        (HASH, "Lift the first cake", "Set it on the far plate"),
        (MUSHROOMS, "Take the mushroom", "Top the first cake"),
        (HASH, "Lift the other cake", "Put it on the near plate"),
        (PATTIES, "Pick up the patty", "Top the second cake"),
    ),
    meal(
        "pack_bento",
        "Pack a rice ball, egg and fruit into three separate bento compartments",
        "bento_tray",
        (RICE, "Lift the rice ball", "Pack the far compartment"),
        (EGGS, "Lift the egg", "Pack the middle compartment"),
        (FRUIT, "Take the fruit", "Pack the near compartment"),
    ),
    meal(
        "stock_taco_bar",
        "Arrange a dipping dish between citrus and pepper on a taco serving tray",
        "taco_tray",
        (DISHES, "Collect the dipping dish", "Center it in the serving tray"),
        (CITRUS, "Take the citrus fruit", "Put it in the far section"),
        (PEPPERS, "Lift the pepper", "Put it in the near section"),
    ),
    meal(
        "stage_grill_vegetables",
        "Line up the mushroom, pepper and tomato on the grill prep board",
        "grill_board",
        (MUSHROOMS, "Lift the mushroom", "Set it at the far edge"),
        (PEPPERS, "Lift the pepper", "Put it in the middle"),
        (TOMATOES, "Pick up the tomato", "Set it at the near edge"),
    ),
    meal(
        "chill_drink_trio",
        "Stand three drink cans in a row in the ice tub",
        "ice_tub",
        (CANS, "Pick up a can", "Set it at the back of the tub"),
        (CANS[1:] + CANS[:1], "Pick up another can", "Put it in the center"),
        (CANS[2:] + CANS[:2], "Collect the last can", "Set it in the front"),
    ),
    meal(
        "fill_fruit_bowl",
        "Fill the serving bowl with three kinds of fruit",
        "shared_fruit_bowl",
        (PEARS, "Pick up the orchard fruit", "Put it in the bowl"),
        (CITRUS, "Pick up the citrus fruit", "Add it to the bowl"),
        (("plum", "apricot", "apple"), "Pick up the last fruit", "Nestle it at the front"),
    ),
    meal(
        "serve_dim_sum_flight",
        "Arrange three tasting plates with a steamed bun between two dumplings",
        "tasting_plates",
        (BUNS, "Lift the bun", "Serve on the center plate"),
        (DUMPLINGS, "Pick up a dumpling", "Serve on the far plate"),
        (DUMPLINGS, "Pick up the remaining dumpling", "Serve on the near plate"),
    ),
    meal(
        "close_lunch_box",
        "Pack a rice ball and dumpling, then cover the lunch box",
        "covered_lunch",
        (RICE, "Pick up the rice ball", "Set in the far half"),
        (DUMPLINGS, "Lift the dumpling", "Place in the near half"),
        (COVERS, "Grasp the lid by its knob", "Seat the lid on the rim"),
    ),
    meal(
        "unpack_lunch_box",
        "Lift off the lunch box lid and plate the rice ball and dumpling separately",
        "unpacked_lunch",
        (COVERS, "Grasp the lid", "Set it aside on the counter"),
        (RICE, "Lift the rice ball", "Serve on the first plate"),
        (DUMPLINGS, "Lift the dumpling", "Serve on the second plate"),
    ),
)
