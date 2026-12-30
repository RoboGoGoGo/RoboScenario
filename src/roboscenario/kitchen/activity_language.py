"""Object-specific instructions for reviewing and training on saved kitchen trios.

The original task text stays on the recording. Each placeholder selects the
object at that point in the ordered grasp sequence, including repeat grasps.
"""

import re

from .activities import ACTIVITIES

_NAMES = {
    "honey": "honey jar",
    "marmalade": "marmalade jar",
    "berry_jam": "berry jam jar",
    "olive_oil": "olive oil bottle",
    "vinegar": "vinegar bottle",
    "sesame_oil": "sesame oil bottle",
    "sea_salt": "sea salt container",
    "oat_jug": "oat milk jug",
    "tea_cup": "teacup",
    "key_lime": "Key lime",
    "roma_tomato": "Roma tomato",
    "scrubber": "scrub sponge",
    "flex_scraper": "flexible scraper",
    "cremini": "cremini mushroom",
    "rosti": "rösti",
    "custard": "custard ramekin",
    "souffle": "soufflé ramekin",
    "pudding": "pudding ramekin",
    "brioche_base": "brioche bun base",
    "sesame_base": "sesame bun base",
    "wheat_base": "wheat bun base",
    "brioche_crown": "brioche bun top",
    "sesame_crown": "sesame bun top",
    "wheat_crown": "wheat bun top",
    "beef_slider": "beef patty",
    "bean_slider": "bean patty",
    "turkey_slider": "turkey slider patty",
    "roma_slice": "Roma tomato slice",
    "buffalo_mozzarella": "buffalo mozzarella slice",
    "fresh_mozzarella": "fresh mozzarella slice",
    "citrus_soda": "can of citrus soda",
    "seltzer": "can of seltzer",
    "ginger_ale": "can of ginger ale",
    "felt_buff": "felt polishing pad",
    "cotton_buff": "cotton polishing pad",
    "wool_buff": "wool polishing pad",
    "round_scrub": "round scrub brush",
    "paper_liner": "paper liner",
    "pleated_liner": "pleated liner",
    "milk_truffle": "milk chocolate truffle",
    "dark_truffle": "dark chocolate truffle",
    "garden_berry": "garden strawberry",
    "wild_berry": "wild strawberry",
    "alpine_berry": "alpine strawberry",
    "green_kiwi": "green kiwi slice",
    "gold_kiwi": "golden kiwi slice",
    "sun_kiwi": "sun kiwi slice",
    "butter_pat": "pat of butter",
    "salted_butter": "pat of salted butter",
    "baking_butter": "pat of baking butter",
    "pastry_bristles": "pastry brush",
    "pastry_mop": "pastry mop",
    "citrus_pump": "citrus soap pump",
    "mint_pump": "mint soap pump",
    "unscented_pump": "unscented soap pump",
    "fruit_parer": "fruit paring knife",
    "bamboo_lid": "tan lid",
    "bento_lid": "green lid",
    "lunch_lid": "silver lid",
    "belgian_waffle": "Belgian waffle",
}

_INSTRUCTIONS = {
    "set_cutlery": "Put the {0} on the left of the dinner plate and the {1} on the right.",
    "serve_bread": "Center the {0} on the bread plate and lay the {1} to its right.",
    "set_breakfast": "Stand the {0} upright in the egg cup and set the {1} on the right.",
    "pouring_set": "Set the {0} at the far end of the coffee tray and the {1} at the near end.",
    "share_preserves": "Put the {0} on the bread board and lay the {1} beside it.",
    "set_lunch_place": "Set the {0} to the left of the lunch plate and the {1} to its right.",
    "clear_flatware": (
        "Clear the {0} into the left slot of the tray and the {1} into the right slot."
    ),
    "clear_coffee": "Move the {0} from the saucer to the return tray and lay the {1} next to it.",
    "lay_soup_place": "Put the folded {0} to the left of the soup bowl and the {1} to the right.",
    "set_salt_pepper": (
        "Place the {0} at the far end of the condiment stand and the {1} at the near end."
    ),
    "serve_fruit_course": "Put the {0} in the compote bowl and the {1} on the right.",
    "serve_muffin": "Center the {0} on the plate and stand the {1} to the right.",
    "set_brunch": "Plate the {0} and put the folded {1} on the right and the {2} on the left.",
    "dress_espresso": (
        "Set the {0} on its saucer, with the {1} on the right and the {2} on the left."
    ),
    "assemble_condiments": "Arrange the {0} between the {1} and the {2} on the shared tray.",
    "serve_pastry_selection": (
        "Set the {0} on the center plate, the {1} on the right plate and the {2} on the left."
    ),
    "wash_citrus": "Rinse the {0} in the sink, let it drain and set it on the cutting board.",
    "wash_tomato": "Swish the {0} in the water, lift it clear and put it in the colander.",
    "rinse_sponge": (
        "Rinse the {0}, hold it above the water to drain and put it on the ribbed holder."
    ),
    "wash_fork": (
        "Swish the tines of the {0} in the water and leave the fork in the cutlery drainer."
    ),
    "rinse_brush": "Rinse the bristles of the {0} and rest the brush across the rack.",
    "wash_tongs": "Rinse the {0} and lay them on the drip mat.",
    "wash_snack_pair": (
        "Wash the {0} and serve it on the far plate, then wash the {1} and put it on the near "
        "plate."
    ),
    "rinse_salsa_produce": (
        "Rinse the {0} and place it at the far end of the salsa board. Rinse the {1} and place "
        "it at the near end."
    ),
    "wash_coffee_service": (
        "Rinse the base of the {0}, then rinse the {1} and lay it beside the cup to drain."
    ),
    "rinse_dipping_set": (
        "Rinse the outside of the {0} and set it out to dry. Rinse the {1} and leave it alongside."
    ),
    "rinse_cleanup_kit": (
        "Rinse the {0} and the {1} one at a time and place them on separate drying rests."
    ),
    "wash_fruit_salad": "Rinse the {0} and then the {1}, draining both into the same strainer.",
    "stir_soup": (
        "Use the {0} to stir the soup in two complete circles, then return it to its rest."
    ),
    "whisk_custard": "Trace a figure eight in the custard with the {0}, then set the whisk aside.",
    "mash_potatoes": (
        "Press the {0} into the potatoes at three separate points and set it back down."
    ),
    "oil_griddle": (
        "Use the {0} to spread oil in three parallel strokes on the griddle, then set it aside."
    ),
    "scrape_sauce": (
        "Sweep the {0} around the inside edge of the saucepan and return it to the rest."
    ),
    "fold_polenta": "Use the {0} to fold the polenta in from both sides and set the tool down.",
    "load_steamer": "Place the {0} and the {1} in opposite halves of the steamer.",
    "start_egg_pot": "Lower the two {0}s into the egg pot one at a time.",
    "start_water_bath": (
        "Place the first {0} in the shallow water bath and lower the second one alongside it."
    ),
    "saute_peppers": "Set the {0} in the skillet, then add the {1} beside it.",
    "load_breakfast_griddle": "Put the {0} on one half of the griddle and the {1} on the other.",
    "unload_dim_sum": (
        "Take the {0} and the {1} out of the steamer and serve them on separate dishes."
    ),
    "plate_savory_breakfast": "Serve the {0} and the griddled {1} together on the platter.",
    "stack_pancakes": "Put one {0} on the plate and stack the other one on top.",
    "serve_soft_eggs": (
        "Take both {0}s from the pot and stand each one upright in its own egg cup."
    ),
    "serve_mushroom_hash": "Serve the {0} from the skillet and top it with the {1}.",
    "build_slider": "Put the {0} on the plate, add the {1}, then finish with the {2}.",
    "sandwich_cookie": "Put the {1} between the two {0}s on the dessert plate.",
    "caprese_stack": "Sandwich the {1} between two {0}s to make a Caprese stack.",
    "top_avocado_toast": "Serve the {0}, lay the {1} to its right and place the {2} on the toast.",
    "serve_open_rolls": (
        "Put a {0} on each plate. Top the far one with the {2} and the near one with the {3}."
    ),
    "plate_two_hash_cakes": (
        "Plate the first {0} with the {1} on top. Plate the second one with the {3} on top."
    ),
    "pack_bento": "Fill separate bento compartments with the {0}, the {1} and the {2}.",
    "stock_taco_bar": "Arrange the {0} between the {1} and the {2} on the taco tray.",
    "stage_grill_vegetables": (
        "Set the {0} at the far edge of the grill board, the {1} in the middle and the {2} at "
        "the near edge."
    ),
    "chill_drink_trio": "Stand the {0}, the {1} and the {2} in a row in the ice tub.",
    "fill_fruit_bowl": (
        "Put the {0} and the {1} in the serving bowl, then nestle the {2} at the back."
    ),
    "serve_dim_sum_flight": (
        "Set the {0} on the center tasting plate and put a {1} on each of the other plates."
    ),
    "close_lunch_box": "Pack the {0} and the {1} in the lunch box and fit the {2}.",
    "unpack_lunch_box": "Set the {0} aside and serve the {1} and the {2} on separate plates.",
    "scrub_board": (
        "Use the {0} to scrub across the grain of the cutting board, then let it drain."
    ),
    "wipe_dining_table": "Wipe the place at the dining table from back to front with the {0}.",
    "scour_baking_sheet": (
        "Use the {0} to scour the bottom of the baking sheet along all four edges."
    ),
    "polish_platter": "Move the {0} in a circle on the serving platter, then buff the center.",
    "dry_serving_tray": "Wipe the tray in a crosshatch pattern with the {0}.",
    "clean_coffee_mat": "Scrub both cup rings on the coffee mat with the {0}.",
    "wipe_counter": "Use the {0} to wipe the open strip of counter in front of the backsplash.",
    "buff_butcher_block": (
        "Move the {0} along the grain of the butcher block to polish the surface."
    ),
    "line_muffin_pan": (
        "Fill three wells in the muffin pan from back to front, placing one {0} in each well."
    ),
    "cool_muffin_pair": (
        "Transfer one {0} to the back left of the cooling rack and the other to the front right."
    ),
    "box_chocolates": (
        "Place the two {0}s on opposite corners of the box and the two {1}s on the other diagonal."
    ),
    "arrange_fruit_tart": (
        "Place one {0} at the far edge of the tart, a {1} at the near left and a second berry "
        "at the near right."
    ),
    "serve_cookie_pair": "Serve one {0} with each of the two drinks on the tray.",
    "butter_loaf_pan": (
        "Use the {0} to grease the base of the loaf pan in overlapping lengthwise strokes."
    ),
    "brush_strudel": "Make four parallel passes across the top of the strudel with the {0}.",
    "smooth_frosting": (
        "Use the {0} to smooth the frosting in a spiral from the center of the cake to the edge."
    ),
    "weigh_then_pack": (
        "Set the {0} on the scale, release it for a reading, then move it into the wire basket."
    ),
    "weigh_roll_pair": (
        "Weigh each {0} separately and pack the lunch tray from the far end to the near end."
    ),
    "rack_then_box": (
        "Rest the {0} on the cooling rack, pack the {1}, then transfer the muffin to the box."
    ),
    "rest_and_plate": (
        "Rest the {0} on the board while you plate the {1}, then serve them together."
    ),
    "swap_breakfast_plates": (
        "Set the {0} on the spare saucer, move the {1} to the egg's plate and transfer the egg "
        "to the vacated plate."
    ),
    "reorder_bento": (
        "Move the {0} to the side dish, the {1} to the far compartment and the {2} to the "
        "center. Return the rice to the front compartment."
    ),
    "refill_cookie_tin": (
        "Remove the {0} from the cookie tin, put the two {1}s inside and replace the lid."
    ),
    "exchange_lunch_side": (
        "Remove the {0}, move the {1} to the empty saucer, put the {2} in the lunch box and "
        "replace the lid."
    ),
    "serve_roll_and_jam": (
        "Set the {0} aside, serve the {1} from the bread keeper, replace the lid and bring "
        "over the {3}."
    ),
    "cover_steamer": (
        "Remove the {0} from the steamer, put the {1} at the back and the {2} at the front, "
        "then replace the lid."
    ),
    "pack_rinsed_vegetables": (
        "Wash and drain the {0} and the {1}, pack them in the vegetable tin and fit the {2}."
    ),
    "set_clean_cutlery": (
        "Set out the dry {0}, then rinse the {1} and the {2} and lay them behind it."
    ),
    "rinse_matching_cups": (
        "Rinse the base of each {0}, set the cups on their saucers and lay the {2} alongside them."
    ),
    "prep_juicing_board": (
        "Rinse the {0} and the {1}, drain them onto the prep board and set the {2} beside the "
        "fruit with its blade pointing away."
    ),
    "stock_sink_caddy": (
        "Rinse the {0} and the {1} and put them in the draining rack. Stand the {2} behind the "
        "sponge."
    ),
    "oil_and_load_griddle": (
        "Oil the griddle with three strokes of the {0}. Set the {1} at the back and the {2} at "
        "the front."
    ),
    "stir_and_cover_soup": (
        "Stir the soup twice with the {0}, return the tool to its rest and fit the {1} by its knob."
    ),
    "finish_custard": (
        "Whisk two figure eights in the custard with the {0}, then use the {1} to scrape once "
        "around the inside of the pan."
    ),
    "mash_and_fold": (
        "Press the {0} into the potatoes at three separate points, then use the {1} to fold "
        "them in from each side."
    ),
    "set_dinner_place": (
        "Place the {0} to the left of the plate and the {1} to the right. Lay the {2} farther "
        "to the right and the {3} farther to the left."
    ),
    "clear_dessert_place": (
        "Transfer the {0}, the {1}, the {2} and the {3} to the separate sections of the return "
        "tray."
    ),
    "serve_two_guests": "Set one {0} on each saucer and place one {2} outside each cup.",
    "present_dips": (
        "Put the {0} in the center, the {1} on the left and the {2} on the right. Serve the "
        "{3} alongside."
    ),
    "plate_waffle_pair": (
        "Set one {0} on each plate, then put the {2} on the left waffle and the {3} on the "
        "right waffle."
    ),
    "assemble_caprese_board": (
        "Center the {0} on the board. Add a {1} and a {2} on the left and repeat in reverse "
        "order on the right."
    ),
    "change_to_dessert": (
        "Clear the {0} and the {1} to the return tray, serve the {2} on the empty saucer and "
        "set out the {3} and the {4}."
    ),
}

# Some generic recorded steps name one variant or describe a single item in the plural.
# Keep these as display labels so the original teacher instruction and ticks remain intact.
_STEPS = {
    "share_preserves": {"Pick up the preserves": "Pick up the {0}"},
    "serve_muffin": {"Lift the preserves": "Lift the {1}"},
    "serve_fruit_course": {"Pick up the dessert fork": "Pick up the {1}"},
    "oil_and_load_griddle": {
        "Collect the oil brush": "Collect the {0}",
        "Take the potato cake": "Take the {1}",
        "Pick up the mushrooms": "Pick up the {2}",
        "Add them at the front": "Set it at the front",
    },
    "stir_and_cover_soup": {
        "Pick up the stirring spoon": "Pick up the {0}",
        "Lower the spoon into the soup": "Lower it into the soup",
        "Return it to the spoon rest": "Return it to its rest",
    },
    "finish_custard": {
        "Collect the spatula": "Collect the {1}",
        "Lower the spatula": "Lower it into the pan",
    },
}


def describe(record):
    """Return optional display text for a summary, replay or LeRobot source.

    Only match the exact recorded activity and variant. Leave custom text,
    other versions of the same task and unknown activities as they are.
    """
    task = record.get("task")
    activity = ACTIVITIES.get(task)
    if (
        task not in _INSTRUCTIONS
        or activity is None
        or record.get("object") not in activity.objects
        or record.get("instruction") != activity.label + "."
        or record.get("task_steps") != list(activity.steps)
    ):
        return {}
    variant = activity.objects.index(record["object"])
    keys = [objects[variant] for objects, _, _ in activity.moves]
    if "outcome" in record:
        held = record["outcome"].get("workpieces", ())
        if [re.sub(r"^next_\d+_", "", name) for name in held] != keys:
            return {}
    names = [_NAMES.get(key, key.replace("_", " ")) for key in keys]
    prompts = _STEPS.get(task, {})
    return dict(
        instruction=_INSTRUCTIONS[task].format(*names),
        objects=dict(zip(keys, names, strict=True)),
        steps=[prompts[s].format(*names) if s in prompts else s for s in activity.steps],
    )
