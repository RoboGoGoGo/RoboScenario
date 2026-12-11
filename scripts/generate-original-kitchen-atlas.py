"""Expand dimensioned original kitchens while retaining wall-mounted fixture offsets."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

from roboscenario.kitchen import Suite, file_hash, write_json


def variant_offsets(count):
    initial = ((0.22, 0.36), (0.56, 0.24), (0.34, 0.73), (0.82, 0.52),
               (1.04, 0.83), (0.71, 1.12), (1.34, 0.63), (1.52, 1.04))
    if not 1 <= count <= 50:
        raise ValueError("Use between one and fifty distinct compatibility IDs per split")
    for index in range(count):
        if index < len(initial):
            yield initial[index]
        else:
            # Coprime integer strides spread wider/deeper recipes without correlated scale.
            yield (0.21 + 1.52 * ((index * 17) % 53) / 53,
                   0.23 + 1.45 * ((index * 31) % 53) / 53)


def resize(room, *, layout, style, width_more, depth_more):
    room = deepcopy(room)
    shell = room["authored_envelope"]
    width, depth, height = shell["size_m"]
    expanded_width, expanded_depth = width + width_more, depth + depth_more
    shell["size_m"] = [round(expanded_width, 4), round(expanded_depth, 4), height]
    room["layout"], room["style"] = layout, style
    room["name"] = f"original-{layout:02d}-style-{style:02d}"
    if room.get("group_imports") or room.get("group_transforms") or room.get("fixture_edits"):
        raise ValueError("Size variation needs explicitly placed original furniture modules")
    for station in room["prep_stations"]:
        x, y = station["position_m"]
        pos = [x * expanded_width / width, y * expanded_depth / depth]
        if station.get("wall_cabinets"):
            angle = station["yaw_deg"]
            if angle == 90:
                pos[0] = x
            elif angle == -90:
                pos[0] = expanded_width - width + x
            elif angle == 0:
                pos[1] = y
            elif abs(angle) == 180:
                pos[1] = depth - expanded_depth + y
            else:
                raise ValueError("Wall cabinets need an axis-aligned mounting plane")
        station["position_m"] = [round(v, 5) for v in pos]
    return room


def rearrange_service_zones(room, turn):
    """Move appliance roles between complete wall stations, preserving their wall fit."""
    kitchens = [station for station in room["prep_stations"] if station.get("appliance")]
    if len(kitchens) != 4 or {x["appliance"] for x in kitchens} != {"microwave", "coffee_machine", "sink", "stovetop"}:
        raise ValueError("Service rearrangement needs the four standard countertop appliance roles")
    extras = ("microwave_shelf_gap_m", "microwave_size_m", "appliance_position_xy")
    if any(any(key in station for key in extras) for station in kitchens):
        raise ValueError("Permute basic modular countertop zones, not bespoke appliance mounts")
    n = turn % len(kitchens)
    sites = kitchens[n:] + kitchens[:n]
    furniture = {}
    for role, anchor in zip(kitchens, sites, strict=True):
        furniture[role["name"]] = {**deepcopy(anchor), "name": role["name"], "appliance": role["appliance"]}
    room["prep_stations"] = [furniture.get(station["name"], station) for station in room["prep_stations"]]
    return room


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", type=Path)
    parser.add_argument("--train", nargs="+", required=True, metavar="LAYOUT/STYLE")
    parser.add_argument("--evaluate", nargs="+", required=True, metavar="LAYOUT/STYLE")
    parser.add_argument("--task", action="append", required=True)
    parser.add_argument("--seed", nargs="+", type=int, required=True)
    parser.add_argument("--rearrange-service-zones", action="store_true",
                        help="Rotate the appliance roles between support-compatible wall stations")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    suite = Suite.from_dict(json.loads(args.template.read_text())).to_dict()
    families = {}
    for key, schedule in (("training_rooms", args.train), ("evaluation_rooms", args.evaluate)):
        parents = suite[key]
        if any("authored_envelope" not in parent for parent in parents):
            raise ValueError("Each atlas template needs an original envelope")
        parsed = [tuple(map(int, pair.split("/"))) for pair in schedule]
        if any(len(row) != 2 for row in parsed) or len({row[0] for row in parsed}) != len(parsed):
            raise ValueError("Each plan requires a distinct layout/style assignment")
        suite[key] = []
        for index, ((layout, style), (dw, dd)) in enumerate(zip(
                parsed, variant_offsets(len(schedule)), strict=True)):
            parent = parents[index % len(parents)]
            variation = resize(parent, layout=layout, style=style, width_more=dw, depth_more=dd)
            turn = (index // len(parents) + 1) % 4 if args.rearrange_service_zones else 0
            if turn:
                rearrange_service_zones(variation, turn)
            families[variation["name"]] = {"template": parent["name"], "service_rotation": turn,
                                           "size_delta_m": [dw, dd]}
            suite[key].append(variation)
    suite["tasks"], suite["seeds"] = args.task, args.seed
    checked = Suite.from_dict(suite).to_dict()
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "suite.json", checked)
    write_json(args.output / "recipe-provenance.json", {
        "scope": "New authored envelopes and measured fixture placements, not yet rolled out",
        "template_sha256": file_hash(args.template), "generator_sha256": file_hash(__file__),
        "training_rooms": len(checked["training_rooms"]), "evaluation_rooms": len(checked["evaluation_rooms"]),
        "variants": families,
    })


if __name__ == "__main__":
    main()
