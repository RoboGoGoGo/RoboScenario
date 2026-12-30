"""Single-door freezer inserts for the full-width appliance bay."""

from dataclasses import replace

import roboassets as ra

from .finishes import BLUE, DARK, STEEL, WHITE
from .tabletop import prop


def upright(unit, level):
    """Reuse the bay liner and hinge geometry with a full-height insulated door."""
    door = next(j for j in unit.joints if j.name == "door")
    shelf = next(p for p in unit.parts if p.name == f"shelf_{level}")
    shell = {"plinth", "base", "back", "cap", "left", "right", "air_tower"}
    parts = [
        p
        for p in unit.parts
        if p.name in shell
        or p.name.startswith(("air_slot_", "intake_", "left_", "right_", shelf.name))
    ]
    panel = next(p for p in unit.parts if p.name == "door_panel")
    top = next(p for p in parts if p.name == "cap")
    bottom = next(p for p in parts if p.name == "base")
    lo = bottom.center[2] - bottom.half[2]
    hi = top.center[2] + top.half[2]
    z = (lo + hi) / 2
    parts.append(
        replace(panel, center=(0, panel.center[1], z), size=(*panel.size[:2], hi - lo - 0.005))
    )
    for p in unit.parts:
        if p.link != "door" or p == panel:
            continue
        if p.name in {"door_inside", "door_liner", "door_seal"}:
            p = replace(p, center=(0, p.center[1], z), size=(*p.size[:2], hi - lo - 0.062))
        elif not p.name.startswith(
            ("door_pull", "door_mount", "door_socket", "door_ferrule", "door_cap")
        ):
            continue
        parts.append(p)
    # Keep both pull-out bins below the transfer shelf. Clear the full
    # insertion path above the middle shelf for the top-down grasp.
    width = shelf.size[0] - 0.036
    front = shelf.center[1] - shelf.half[1] + 0.028
    for i, h in enumerate((lo + 0.09, lo + 0.385)):
        parts.extend(
            (
                ra.Part(f"bin_floor_{i}", (0, 0, h), (width, -2 * front, 0.012), WHITE),
                ra.Part(
                    f"bin_front_{i}",
                    (0, front, h + 0.087),
                    (width, 0.014, 0.17),
                    WHITE,
                    bevel=0.005,
                ),
                ra.Part(
                    f"bin_pull_{i}",
                    (0, front - 0.01, h + 0.153),
                    (0.22, 0.012, 0.02),
                    STEEL,
                    bevel=0.004,
                ),
                ra.Part(
                    f"bin_recess_{i}", (0, front - 0.008, h + 0.133), (0.21, 0.002, 0.019), DARK
                ),
            )
        )
        for j, tint in enumerate((BLUE, ra.Finish((193, 115, 56)), ra.Finish((66, 125, 93)))):
            x = (j - 1) * 0.132
            parts.append(
                ra.Part(
                    f"carton_{i}_{j}",
                    (x, -0.075, h + 0.114),
                    (0.122, 0.172, 0.216),
                    tint,
                    bevel=0.004,
                )
            )
            parts.append(
                ra.Part(f"band_{i}_{j}", (x, -0.162, h + 0.192), (0.11, 0.002, 0.022), WHITE)
            )
    return ra.Asset("upright_freezer", parts, (door,))


def tub(name, seed):
    """Tall, sealed single-portion freezer pots with a ribbed snap lid."""
    tint = (BLUE, ra.Finish((151, 53, 93)), ra.Finish((49, 123, 87)))[seed % 3]
    frozen = name == "sorbet_tub"
    parts = [
        ra.Part("foot", (0, 0, 0.002), (0.026, 0.004), WHITE),
        ra.Part("container", (0, 0, 0.083), (0.029, 0.162), WHITE if frozen else tint),
        ra.Part("sleeve", (0, 0, 0.072), (0.0292, 0.095), tint if frozen else WHITE),
        ra.Part("lid", (0, 0, 0.168), (0.031, 0.011), tint),
        ra.Part("lip", (0, 0, 0.163), (0.0315, 0.003), WHITE),
        ra.Part("cap", (0, 0, 0.174), (0.027, 0.002), WHITE),
    ]
    for i in range(3):
        parts.append(ra.Part(f"ring_{i}", (0, 0, 0.167 + 0.002 * i), (0.0315, 0.001), tint))
    if frozen:
        for i, color in enumerate((WHITE, tint, WHITE)):
            parts.append(ra.Part(f"stripe_{i}", (0, 0, 0.036 + 0.005 * i), (0.0294, 0.004), color))
    # Match the existing small-container grasp envelope and mass rating.
    radius, height, mass = 0.037 * 0.78, 0.241 * 0.78, 0.55 * 0.78**3
    scale = height / 0.175
    parts = [
        replace(p, center=(0, 0, p.center[2] * scale), size=(p.size[0], p.size[1] * scale))
        for p in parts
    ]
    return prop(name, (radius, height), mass, parts)
