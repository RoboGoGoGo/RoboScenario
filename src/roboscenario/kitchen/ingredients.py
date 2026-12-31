"""Resolve kitchen replacements and record exact stock and workpiece choices."""

import roboassets as ra

from ..shuffle import choose

# A rinse includes repeated reversals in the basin. The pear-shaped Roma
# balances below its widest ring. Each entry gives a whole-fruit key, the
# pickup height offset in mm, and the pad force in N for the supported grip.
_RINSE = {
    "roma_tomato": ("roma", -3.5, 3.3),
    "salad_tomato": ("campari", 0.0, None),
    "vine_tomato": ("vine", 0.0, None),
}


_MIXED = {
    "sort_produce": ("tomato", "lime"),
    "select_apple": ("apple", "lime", "pear"),
    "select_tomato": ("salad_tomato", "other_tomato_a", "other_tomato_b"),
    "basket_tomatoes": ("tomato_1", "tomato_2", "tomato_3"),
}


def tomato_description(color, shape):
    """One visible cue for every eligible tomato, independent of its location."""
    if color == "gold":
        return "golden yellow"
    if color == "brown":
        return "dark brown"
    if color == "red":
        if shape == "roma":
            return "oblong red"
        if shape == "ribbed":
            return "ribbed red"
        if shape in ("round", "cocktail"):
            return "round red"
    raise ValueError("No selection cue for this tomato")


def tomato_positions(seed):
    """Shuffle the three positions separately from size, shape and color."""
    from itertools import permutations

    order = choose(seed, "tomato/positions", tuple(permutations(_MIXED["select_tomato"])))
    row = choose(
        seed,
        "tomato/spacing",
        (
            ((-0.176, 0.025), (-0.008, -0.038), (0.147, 0.039)),
            ((-0.148, -0.024), (0.032, 0.044), (0.195, -0.012)),
            ((-0.206, 0.030), (-0.041, -0.013), (0.128, -0.049)),
        ),
    )
    return dict(zip(order, row, strict=True))


def pinch_force(record):
    """Two opposing pads with about 3x margin over gravity at dry friction 0.55."""
    return max(0.80, min(4.0, record["mass_g"] * 0.027))


def _short_tomatoes():
    # Long fruit can tip against a bowl or saucer lip on release.
    return tuple(
        s for s in ra.alternatives("tomato", grasp_mm=(38, 54)) if s.body_mm <= s.diameter_mm
    )


def target_specimens(action, name):
    """Whole produce qualified for the mobile Panda's opposed fingertip contacts."""
    if not hasattr(ra, "alternatives"):
        return ()  # Recorded environments may predate the produce catalog.
    if action == "wash_tomato" and name in _RINSE:
        return (ra.specimen_info(_RINSE[name][0]),)
    if action == "put_tomato_in_bowl" and name == "salad_tomato":
        return _short_tomatoes()
    if name in _MIXED.get(action, ()):
        if action == "select_tomato":
            return ra.alternatives("tomato", grasp_mm=(38, 65), max_mass_g=110)
        if action == "select_apple":
            if name == "apple":
                return ra.alternatives("apple", color="red", grasp_mm=(38, 69))
            return tuple(s for s in ra.alternatives(name) if s.color != "red")
        if name == "lime":
            return ra.alternatives("lime", grasp_mm=(38, 47))
        if action == "sort_produce":
            # The dish lip is 6 mm above the floor. The open finger backs
            # need 19.5 mm to withdraw safely at the fruit's equator.
            return tuple(s for s in _short_tomatoes() if s.grip_height_mm >= 19.5)
        # Leave room in the basket for the approaching fingers and nearby fruit.
        return ra.alternatives("tomato", shape="cocktail", grasp_mm=(38, 45))
    if action not in ("lift", "put") or name not in ("salad_tomato", "lime", "plum"):
        return ()
    # Leave at least 5 mm for each finger to approach. A smaller item than
    # 38 mm puts the fingertips too close to the work surface.
    options = ra.alternatives(name, grasp_mm=(38, 65), max_mass_g=110)
    if action == "lift":
        return options
    # Bowl placements require a stable landing and clearance down to
    # the inner floor. The long prune and large Persian lime tend to tip.
    if name == "lime":
        return tuple(f for f in options if f.diameter_mm <= 47)
    if name == "plum":
        return tuple(f for f in options if f.shape == "plum")
    return options


def selection(action, target, seed, specimen):
    """Pin both the target and any loose fruit beside it. Never resize a specimen."""
    result = {}
    names = _MIXED.get(action, (target.asset,) if target.destination else target.companions)
    for name in names:
        options = target_specimens(action, name)
        if action == "select_tomato":
            # Two distinct catalog keys can both be "round red". The words
            # heard by the policy must identify exactly one of the three.
            seen = {tomato_description(s["color"], s["shape"]) for s in result.values()}
            options = tuple(s for s in options if tomato_description(s.color, s.shape) not in seen)
            if not options:
                raise ValueError("Selecting a tomato needs three distinguishable whole tomatoes")
        if action == "basket_tomatoes":
            used = {s["key"] for s in result.values()}
            options = tuple(f for f in options if f.key not in used)
        if options:
            if name == target.asset and specimen is not None:
                fruit = ra.specimen_info(specimen)
                if fruit not in options:
                    raise ValueError(f"{specimen!r} is incompatible with {action} {target.key}")
            else:
                fruit = choose(seed, "fruit/" + name, options)
            result[name] = fruit.metadata()
    if specimen is not None and target.asset not in result:
        raise ValueError("No compatible specimen for this task and object")
    return result


def rinsing(station, name):
    key, correction, force = _RINSE[name]
    record = station.design["ingredients"][name]
    fruit = ra.specimen_info(key)
    if record != fruit.metadata():
        raise ValueError("Incompatible rinse specimen")
    station.grip_n = force or pinch_force(record)
    return fruit.build(), (fruit.grip_height_mm + correction) / 1000


def load(design, name, *, slot=None):
    if name.startswith("robocasa_"):
        from . import extended

        return extended.load(name, design.get("extended_model"))
    record = design.get("ingredients", {}).get(slot or name)
    if record is None:
        return ra.load(name, fidelity="L1")
    fruit = ra.specimen_info(record["key"])
    if record != fruit.metadata():
        raise ValueError(f"Stale produce metadata for {name}")
    return fruit.build(as_name=name)


def placed_produce(places, design):
    """Report actual instance origins at reset, after clearing the work area."""
    result = {}
    task = design.get("ingredients", {})
    for place in places:
        key = getattr(place.asset, "specimen", None)
        if key is None:
            continue
        result[place.name] = dict(
            **ra.specimen_info(key).metadata(),
            role="task" if place.name in task else "stock",
            origin_m=list(map(float, place.center)),
            yaw_rad=float(place.yaw),
        )
    return result


def swap_stock(recipe, swaps):
    """Keep exact saved varieties except at placements whose food changed."""
    installed = ra.kitchen_options(**recipe)
    stock = {**recipe.get("swaps", {}), **swaps}
    resolved = ra.kitchen_recipe(**{**recipe, "swaps": stock, "produce": True})
    pins = dict(recipe.get("produce", {}))
    defaults = resolved.pop("produce", {})
    for name, model in swaps.items():
        if installed[name]["installed"] == model:
            continue
        pins.pop(name, None)
        if name in defaults:
            pins[name] = defaults[name]
    if pins:
        resolved["produce"] = pins
    return resolved


def placed_swaps(places, design):
    """Describe the selected models as instantiated, including any fresh variant."""
    requested = design.get("recipe", {}).get("swaps")
    if not requested:
        return {}
    from roboassets.kitchen_stock import item_info

    options = ra.kitchen_options(**design["recipe"])
    result = {}
    for place in places:
        if place.name in requested:
            result[place.name] = dict(
                **item_info(place.asset),
                support=options[place.name]["support"],
                carrier=options[place.name]["carrier"],
                specimen=getattr(place.asset, "specimen", None),
                origin_m=list(map(float, place.center)),
                yaw_rad=float(place.yaw),
            )
    return result


def check_pins(places, design, *, target=None):
    """An explicit background request must survive the work area setup."""
    requested = design.get("recipe", {}).get("swaps", {})
    if requested:
        present = placed_swaps(places, design)
        varieties = design["recipe"].get("produce", {})
        for name, model in requested.items():
            actual = present.get(name, {})
            if (
                name == target
                or actual.get("model") != model
                or actual.get("specimen") != varieties.get(name)
            ):
                raise ValueError(f"Kitchen placement {name!r} is occupied by this task")
    pins = overrides(design).get("produce")
    if not pins:
        return
    present = placed_produce(places, design)
    for name, key in pins.items():
        actual = present.get(name, {})
        if actual.get("key") != key or actual.get("role") != "stock":
            raise ValueError(f"Kitchen placement {name!r} is occupied by this task")


def parse_pins(values, flag="--produce"):
    """Parse independent named placements without silently discarding duplicate flags."""
    result = {}
    for raw in values or ():
        name, _, key = raw.partition("=")
        if not name.isidentifier() or not key.isidentifier() or name in result:
            kind = "MODEL" if flag == "--swap" else "KEY"
            raise ValueError(f"Expected one {flag} SLOT={kind} per kitchen placement")
        result[name] = key
    return result or None


def overrides(design):
    """Reapply only explicit choices when checking the seed on capture or replay."""
    if not isinstance(design, dict):
        return {}
    value = design.get("overrides", {})
    if not isinstance(value, dict) or value.keys() - {"specimen", "produce", "swaps", "kitchen"}:
        raise ValueError("Invalid kitchen overrides")
    return value
