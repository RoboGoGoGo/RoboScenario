"""Cross locked kitchen layouts with new styles while preserving their station placement."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from roboscenario.kitchen import Suite, file_hash, write_json
from roboscenario.kitchen_styles import PALETTES
from roboscenario.kitchen_tasks import STATION_CLOSE_TASK


def expand(sources, layouts, styles, seeds, diagonal_offsets=(), *, authored_palettes=False):
    available = {}
    for path in sources:
        suite = Suite.from_dict(json.loads(path.read_text()))
        if suite.tasks != (STATION_CLOSE_TASK,):
            raise ValueError(f"Expected a station close suite at {path}")
        for role, rooms in (("training", suite.training), ("evaluation", suite.evaluation)):
            for room in rooms:
                if room.layout not in layouts:
                    continue
                entry = role, room
                if room.layout in available and available[room.layout] != entry:
                    raise ValueError(f"Layout {room.layout} has conflicting placements or roles")
                available[room.layout] = entry
    missing = set(layouts) - available.keys()
    if missing:
        raise ValueError(f"Layouts not provided by the authors: {sorted(missing)}")
    groups = {"training": [], "evaluation": []}
    if diagonal_offsets and (
        len(layouts) != len(styles) or len(set(diagonal_offsets)) != len(diagonal_offsets)
        or min(diagonal_offsets) < 0 or max(diagonal_offsets) >= len(styles)
    ):
        raise ValueError("A diagonal needs equal-length layout and style lists and unique in-range shifts")
    for index, (_, (role, room)) in enumerate(sorted(available.items())):
        if sum(station.drawer_width_m > 0 for station in room.stations) != 1:
            raise ValueError(f"Expected one articulated station in {room.name}")
        selected_styles = (
            [styles[(index + shift) % len(styles)] for shift in diagonal_offsets]
            if diagonal_offsets else styles
        )
        prefix = "original" if room.envelope is not None else "station"
        for style in selected_styles:
            if authored_palettes:
                if room.envelope is None or not 1 <= style <= len(PALETTES):
                    raise ValueError("Authored finishes need an original shell and a palette ID from 1 to 50")
                groups[role].append(replace(room, name=f"original-{room.layout:02d}-palette-{style:02d}",
                                            appearance_preset=PALETTES[style-1]))
            else:
                groups[role].append(replace(room, name=f"{prefix}-{room.layout:02d}-style-{style:02d}", style=style))
    template = Suite.from_dict(json.loads(sources[0].read_text())).to_dict()
    matrix = {
        **template,
        "seeds": seeds,
        **{f"{role}_rooms": [room.to_dict() for room in rooms] for role, rooms in groups.items()},
    }
    return Suite.from_dict(matrix).to_dict()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path, nargs="+")
    parser.add_argument("--layout", type=int, nargs="+", required=True)
    parser.add_argument("--style", type=int, nargs="+", required=True)
    parser.add_argument("--seed", type=int, nargs="+", required=True)
    parser.add_argument("--diagonal-offset", type=int, nargs="+", default=[])
    parser.add_argument("--authored-palettes", action="store_true",
                        help="Select original palettes by ID and keep donor fixture styling fixed")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if len(set(args.layout)) != len(args.layout) or len(set(args.style)) != len(args.style):
        raise ValueError("Use distinct layout and style IDs")
    result = expand(args.suite, args.layout, args.style, args.seed, args.diagonal_offset,
                    authored_palettes=args.authored_palettes)
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "suite.json", result)
    write_json(args.output / "matrix.json", {
        "scope": "Fixed geometry style variants, no native validation inferred",
        "sources": [{"suite": str(path), "sha256": file_hash(path)} for path in args.suite],
        "layouts": args.layout, "styles": args.style, "seeds": args.seed,
        "diagonal_offsets": args.diagonal_offset,
        "authored_palettes": args.authored_palettes,
        "planned_rooms": len(result["training_rooms"]) + len(result["evaluation_rooms"]),
    })


if __name__ == "__main__":
    main()
