"""Cleaning and preparation on a work surface, measured during contact."""

from .jobs import SPONGES
from .service_jobs import Activity

CLOTHS = ("terry_pad", "linen_wipe", "microfiber_pad")
SCRUBS = ("round_scrub", "palm_brush", "dish_scourer")
POLISH = ("felt_buff", "cotton_buff", "wool_buff")


def work(name, label, surface, tools, pick, stroke, place, *, site="surface"):
    return Activity(
        name,
        label,
        site,
        surface,
        ((tools, pick, place),),
        ("Make contact with the surface", stroke, "Lift clear of the surface"),
    )


CLEANING = (
    work(
        "scrub_board",
        "Scrub the cutting board across the grain and drain the sponge",
        "cutting_board",
        SPONGES,
        "Lift the sponge",
        "Scrub three overlapping lanes",
        "Set the sponge in the draining tray",
    ),
    work(
        "wipe_dining_table",
        "Wipe the place at the dining table from back to front",
        "dining_place",
        CLOTHS,
        "Lift the folded cloth",
        "Wipe to the edge and return along the next lane",
        "Put the cloth on its rest",
        site="table",
    ),
    work(
        "scour_baking_sheet",
        "Scrub the bottom of the baking sheet along its four edges",
        "baking_sheet",
        SCRUBS,
        "Pick up the scrub brush",
        "Trace all four edges inside the rim",
        "Put the brush in its tray",
    ),
    work(
        "polish_platter",
        "Polish the serving platter in a circle and buff the center",
        "round_platter",
        POLISH,
        "Take the buffing pad",
        "Circle the flat well then buff the center",
        "Park the buffing pad",
        site="table",
    ),
    work(
        "dry_serving_tray",
        "Dry the serving tray with a crosshatch of cloth strokes",
        "serving_tray",
        CLOTHS,
        "Pick up a dry cloth",
        "Wipe the tray lengthwise and across",
        "Return the cloth to its rest",
    ),
    work(
        "clean_coffee_mat",
        "Scrub the two cup rings on the silicone coffee mat",
        "coffee_mat",
        SCRUBS,
        "Grab the dish brush",
        "Scrub both circular cup recesses",
        "Put the brush in the drying tray",
    ),
    work(
        "wipe_counter",
        "Wipe the counter along the clear strip in front of the backsplash",
        "work_strip",
        SPONGES,
        "Lift the sponge",
        "Sweep the clear strip in both directions",
        "Leave the sponge in its caddy",
    ),
    work(
        "buff_butcher_block",
        "Work the polishing pad along the grain of a butcher block",
        "butcher_block",
        POLISH,
        "Collect the pad",
        "Buff along three strips of grain",
        "Set the pad aside",
    ),
)
