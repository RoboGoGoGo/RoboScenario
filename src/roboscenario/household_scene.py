"""Explicit household scene profiles shared by manual and robot viewers."""

import hashlib
from pathlib import Path

from .domestic_model import ROOMS, build
from .room_detail import (
    BEDROOM_FURNITURE,
    FURNITURE,
    ROOT,
    detailed_fixture_names,
    detailed_room_xml,
)
from .scene_bundle import compile_native_scene, verify_manifest


def room_profile(room="living-room", *, toys="authored", source_pillows=False, layout=None):
    if room not in ROOMS or toys not in ("authored", "scanned") or type(source_pillows) is not bool:
        raise ValueError("Choose a supported room and explicit asset profile")
    if room != "living-room" and (toys != "authored" or source_pillows):
        raise ValueError("Toy and source-pillow profiles require the living room")
    if layout not in (None, "rover"):
        raise ValueError("Choose the original or rover room layout")
    profile = dict(room=room, toys=toys, source_pillows=source_pillows)
    if layout is not None:
        profile["layout"] = layout
    return profile


def process_room_xml(xml, profile):
    profile = room_profile(**profile)
    if profile["toys"] == "scanned":
        from .scanned_room_detail import scanned_toy_room_xml

        result = scanned_toy_room_xml(xml, source_pillows=profile["source_pillows"])
    else:
        result = detailed_room_xml(xml, profile["room"], source_pillows=profile["source_pillows"])
    if profile.get("layout"):
        from .room_layout import apply_layout

        result, _ = apply_layout(result, profile["room"], profile["layout"])
    return result


def resolve_room(
    room="living-room", *, toys="authored", source_pillows=False, layout=None, expected_lock=None
):
    """Compile existing geometry with verified source bytes; never run physics."""
    profile = room_profile(room, toys=toys, source_pillows=source_pillows, layout=layout)
    entries = [
        (body, ROOT / slug)
        for body, slug, _, _ in (FURNITURE if room == "living-room" else BEDROOM_FURNITURE)
    ]
    if toys == "scanned":
        from .scanned_room_detail import SCANNED_TOYS, candidate_asset_root

        entries += [(body, candidate_asset_root() / slug) for body, slug, _, _ in SCANNED_TOYS]
    if source_pillows:
        from .source_pillow_detail import PILLOWS, candidate_asset_root

        entries += [(body, candidate_asset_root() / slug) for body, slug in PILLOWS]
    manifests, source_info, extra_resources = [], {}, []
    for body, folder in entries:
        source = verify_manifest(folder)
        manifests.append(
            dict(
                asset=source["asset"],
                manifest_sha256=hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest(),
                source=source.get("source"),
                source_url=source.get("source_url"),
                license=source.get("license"),
                authors=source.get("authors"),
                geometry_decimated=source.get("geometry_decimated"),
                visual_triangles=sum(part.get("faces", 0) for part in source.get("parts", [])),
                contact_pieces=len(source.get("collision_meshes", [])),
                physical_scope=source.get(
                    "physical_scope",
                    "native rigid contacts; source manifest does not establish robot manipulation",
                ),
                file_resources={
                    name: "resources/" + sha + Path(name).suffix.lower()
                    for name, sha in source["files"].items()
                },
            )
        )
        extra_resources.extend(folder / name for name in ["manifest.json", *source["files"]])
        source_info[body] = dict(source=manifests[-1], license=source.get("license"))
    xml, fixtures = build(room)
    xml = process_room_xml(xml, profile)
    root = Path(__file__).parent
    names = (
        "household_scene.py",
        "scene_bundle.py",
        "domestic_model.py",
        "domestic_geometry.py",
        "domestic_assets.py",
        "room_detail.py",
        "room_clock.py",
        "room_cable.py",
        "scanned_room_detail.py",
        "source_pillow_detail.py",
    )
    provenance = dict(
        implementation_sha256={
            name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in names
        },
        sources=manifests,
        recording=False,
        scope="Existing native room geometry packaged with explicit assets; no new physics or robot-task qualification",
    )
    variant = ("scanned" if toys == "scanned" else "authored") + (
        "-source-pillows" if source_pillows else ""
    )
    if layout:
        from .room_layout import layout_definition

        provenance["layout_definition"] = layout_definition(room)
        provenance["implementation_sha256"]["room_layout.py"] = hashlib.sha256(
            (root / "room_layout.py").read_bytes()
        ).hexdigest()
        variant += "-" + layout
    scene = compile_native_scene(
        xml,
        identity="roboscenario/rooms/" + room + "/" + variant,
        name=ROOMS[room]["name"],
        profile=profile,
        provenance=provenance,
        asset_info={
            s["id"]: {**s, **source_info.get(s["id"], {})}
            for s in detailed_fixture_names(
                [*ROOMS[room]["props"], *fixtures], room, source_pillows=source_pillows
            )
        },
        extra_resources=extra_resources,
    )
    scene.verify(expected_lock=expected_lock)
    return scene


def scene_summary(scene):
    """Small product-facing inventory; does not imply task qualification."""
    models = {}
    for value in scene.definitions[1:]:
        source = value["data"]["visual"].get("source")
        joints = value["data"]["physics"]["joints"]
        body = value["id"].split("/assets/", 1)[1]
        models[body] = dict(
            representation="Source mesh · rigid contacts"
            if source
            else "Authored articulated geometry"
            if joints
            else "Authored geometry",
            source=source.get("source") if source else None,
            license=value["data"]["license"],
            visual_triangles=source.get("visual_triangles") if source else None,
            material_dynamics="Rigid" if source else "Native model",
        )
    return dict(
        identity=dict(sha256=scene.lock()["scene_sha256"], profile=scene.profile), assets=models
    )
