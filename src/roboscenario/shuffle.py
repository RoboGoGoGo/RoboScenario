"""Reproducible pickup rounds. Each block visits every choice once."""

from dataclasses import replace
from random import Random

from roboassets.kitchen_design import TEMPLATES

from . import HOME

KITCHENS = TEMPLATES
LEGACY_KITCHENS = (HOME, "galley_kitchen", "corner_kitchen")
# RGB, roughness and surface pattern. Contact geometry and friction stay fixed.
FRONTS = {
    "teal": ((24, 83, 87), 0.54, "plain"),
    "ivory": ((235, 229, 210), 0.48, "plain"),
    "sage": ((131, 155, 130), 0.5, "plain"),
    "navy": ((44, 63, 89), 0.43, "plain"),
    "oak": ((189, 148, 102), 0.61, "oak"),
    "walnut": ((109, 73, 48), 0.48, "oak"),
}
COUNTERS = {
    "limestone": ((217, 213, 201), 0.61, "stone"),
    "quartz": ((241, 239, 235), 0.28, "stone"),
    "slate": ((69, 73, 79), 0.57, "stone"),
    "butcher_block": ((182, 128, 79), 0.52, "oak_cross"),
}


def choose(seed, channel, options):
    """Shuffle in independent blocks, avoiding repeats at block boundaries."""

    if len(options) == 1:
        return options[0]

    def block(index):
        items = list(options)
        Random(f"pickup-v1/{channel}/{index}").shuffle(items)
        return items

    index, position = divmod(seed, len(options))
    items = block(index)
    if index and items[0] == block(index - 1)[-1]:
        items[0], items[1] = items[1], items[0]
    # The last uint32 seed wraps to zero in both collectors. A partial
    # final block may end at any position in its permutation.
    last, end = divmod(2**32 - 1, len(items))
    if index == last and items[end] == block(0)[0]:
        other = next(
            i
            for i in range(1, len(items))
            if i != end and (end != 0 or items[i] != block(index - 1)[-1])
        )
        items[end], items[other] = items[other], items[end]
    return items[position]


def finishes(places, design):
    from roboassets.model import Finish

    def finish(spec):
        rgb, roughness, pattern = spec
        return Finish(rgb, roughness=roughness, pattern=pattern)

    fronts = finish(FRONTS[design["fronts"]])
    top = finish(COUNTERS[design["counter"]])

    def paint(part):
        if part.name == "cap":
            return replace(part, finish=top)
        if part.name in ("left", "right") or part.name.startswith(
            ("door_panel", "door_stile", "door_rail")
        ):
            return replace(part, finish=fronts)
        return part

    for place in places:
        if place.asset.name == "cabinet":
            asset = replace(place.asset, parts=tuple(paint(part) for part in place.asset.parts))
            place = replace(place, asset=asset)
        yield place
