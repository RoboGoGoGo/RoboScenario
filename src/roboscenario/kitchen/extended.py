"""Explicit RoboCasa lift targets. The regular kitchen shuffle never samples them."""

from dataclasses import replace

SPOON = "robocasa_lightwheel_wooden_spoon_woodenspoon003"
_SPOON_MESH = "6ecd5d4e80949010e0d40ffb43d9fce26b4a2c7af093fedeb9d0a0559e440589"

# Catalog IDs are also the task keys. A pickup is supported only after checking
# the finger sites, clearances and actual held lift with the Mobile Panda.
LIFTS = {
    "robocasa_lightwheel_cinnamon_cinnamon004": "Cinnamon jar",
    "robocasa_lightwheel_cinnamon_cinnamon012": "Cinnamon jar",
    "robocasa_lightwheel_turmeric_turmeric010": "Turmeric jar",
    "robocasa_lightwheel_paprika_paprika002": "Paprika jar",
    "robocasa_lightwheel_glass_cup_glasscup023": "Drinking glass",
    "robocasa_lightwheel_juice_juice006": "Juice container",
    "robocasa_lightwheel_mustard_mustard006": "Mustard bottle",
    SPOON: "Small spoon",
}


def source(name):
    """Keep the original attribution and both catalog file hashes with each capture."""
    from roboassets import imported

    row = imported.rows().get(name)
    if name not in LIFTS or not row or "robocasa" not in row["sources"]:
        raise ValueError(
            f"Missing RoboCasa model {name}. Install the RoboAssets local import "
            "and set ROBOASSETS_ROBOCASA to its build/casa directory."
        )
    if name == SPOON and row["digests"]["glb"] != _SPOON_MESH:
        raise ValueError("The spoon mesh has changed. Recheck the handle and profile.")
    origin = row["quality"]["origin"]
    if origin["creator"] != "Lightwheel AI" or origin["license"] != "CC BY 4.0":
        raise ValueError(f"Unexpected model origin for {name}. Check the RoboAssets catalog.")
    return dict(
        id=name,
        title=row["title"],
        scope="extended",
        collection="RoboCasa365",
        **origin,
        license_url="https://creativecommons.org/licenses/by/4.0/",
        ggg_sha256=row["digests"]["ggg"],
        glb_sha256=row["digests"]["glb"],
        contact_model=(
            "RoboScenario 12-section spoon profile with a handle grasp and estimated mass"
            if name == SPOON
            else "Catalog box with estimated mass"
        ),
    )


def load(name, saved):
    """Keep the exact metric proxy paired with its textured skin."""
    import roboassets as ra

    if saved != source(name):
        raise ValueError(f"Recorded source differs from the installed model for {name}")
    try:
        model = ra.load(name)
    except FileNotFoundError as exc:
        raise ValueError(f"Missing pack for {name}. Check the RoboAssets import paths.") from exc
    if not model.movable or {s.name for s in model.sites} != {"left", "right"}:
        raise ValueError(f"Expected two opposing grasp sites on {name}")
    return _spoon(model) if name == SPOON else model


def _spoon(model):
    """A compound contact model for the curved handle, neck and spoon bowl."""
    from roboassets.solids import body_frame

    # Sections measured on the metric mesh. Each row is the width, y limits
    # and z limits in mm. Both ends rest on the worktop. A single bounding
    # box would let the fingers grasp empty space on either side of the handle.
    sections = (
        (18, -99.5, -80, 0, 8.5),
        (19.3, -80, -64, 7, 14),
        (17, -64, -48, 12, 18.5),
        (16, -48, -30, 15.2, 21.9),
        (15, -30, 0, 18.3, 23.3),
        (16.9, 0, 31, 16.5, 22.8),
        (22.5, 31, 43, 13.3, 19.2),
        (30, 43, 54, 7.1, 15.3),
        (35, 54, 64, 2.6, 12.2),
        (40.9, 64, 83, 0, 10),
        (35.1, 83, 94, 4.3, 12.4),
        (20, 94, 99.5, 8.1, 13.1),
    )
    (proxy,) = model.parts
    # As in native compound assets the hidden proxy supplies the total mass.
    # The union of the parts defines the inertia and contact surfaces.
    parts = [replace(proxy, visible=False)]
    for i, (width, y0, y1, bottom, top) in enumerate(sections):
        parts.append(
            replace(
                proxy,
                name="handle" if i == 5 else f"section_{i}",
                center=(0, (y0 + y1) / 2000, (bottom + top) / 2000),
                size=(width / 1000, (y1 - y0) / 1000, (top - bottom) / 1000),
                collision=False,
                mass=0,
                mass_source=None,
                bevel=0,
            )
        )
    shape = replace(model, compound=True, parts=tuple(parts))
    handle = next(p for p in parts if p.name == "handle")
    center = body_frame(shape)[0][:3, 3]
    along = (center[1] - handle.center[1]) / handle.half[1]
    sites = tuple(
        replace(site, part=handle.name, offset=(-1 if site.name == "left" else 1, along, 0))
        for site in shape.sites
    )
    return replace(shape, sites=sites)


def align_spoon(place):
    """Put the handle over the calibrated grasp, keeping the bowl fully supported."""
    points = place.interaction_points()
    offset = (points["left"] + points["right"]) / 2 - place.center
    offset[2] = 0
    return replace(place, center=place.center - offset)


def visual_options(places):
    """Use the same original textured mesh during capture and HD regeneration."""
    skins = {}
    for place in places:
        if place.asset.name == SPOON and place.asset.compound:
            from roboassets import imported
            from roboassets.exchange import ImportedMesh

            source(SPOON)
            original = imported.load(SPOON)
            if place.asset != _spoon(original):
                raise ValueError("Unexpected contact profile for the small spoon")
            skins[place.name] = ImportedMesh(place.asset, imported.skin(original))
    return {"skins": skins} if skins else {}
