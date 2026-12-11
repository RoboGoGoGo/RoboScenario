"""Stable identities for the interactable fixtures in Cedar & Sage."""

from dataclasses import dataclass


@dataclass(frozen=True)
class KitchenPart:
    title: str
    fixture: str
    joint: str
    handle: str
    # Slides called "drawer" use the upstream drawer stroke. The other limits
    # are a signed fraction of the range of the named native joint.
    mode: str = "drawer"
    travel: float = -1.0
    view: str | None = None


PARTS = {
    label: KitchenPart(title, f"drawers_prep_island_{index}", "slidejoint", "door_handle_reg_main")
    for label, title, index in (
        ("prep-top", "Top prep drawer", 3),
        ("prep-middle", "Middle prep drawer", 2),
        ("prep-bottom", "Bottom prep drawer", 1),
    )
}
PARTS.update(
    {
        "fridge": KitchenPart(
            "Fridge door",
            "fridge_cold_tower",
            "fridge_door_joint",
            "fridge_door_handle_main",
            "hinge",
            1.0,
            "fridge-open",
        ),
        "freezer": KitchenPart(
            "Freezer drawer",
            "fridge_cold_tower",
            "freezer0_door_joint",
            "freezer0_door_handle_main",
            "slide",
            1.0,
            "fridge-open",
        ),
        "cupboard-left": KitchenPart(
            "Left cupboard door",
            "upper_cabinet_2_beverage",
            "leftdoorhinge",
            "left_door_handle_reg_main",
            "hinge",
            -0.82,
            "cupboard-open",
        ),
        "cupboard-right": KitchenPart(
            "Right cupboard door",
            "upper_cabinet_2_beverage",
            "rightdoorhinge",
            "right_door_handle_reg_main",
            "hinge",
            0.82,
            "cupboard-open",
        ),
    }
)
DEFAULT_PART = "prep-top"
