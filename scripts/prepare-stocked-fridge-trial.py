"""Write a separate Cedar & Sage recipe for the stocked-fridge transfer experiments."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--shelf", choices=("none", "low", "high", "transfer"), default="none")
    args = parser.parse_args()
    # Keep the recorded transfer experiment on its original floor plan.
    # The interactive flagship now has an entry-side, rotated refrigerator.
    source = Path(__file__).resolve().parents[1] / "examples/kitchen-cedar-and-sage-rear-fridge.json"
    trial = json.loads(source.read_text())
    milk = next(item for item in trial["objects"] if item["name"] == "chilled_milk")
    milk["offset_m"] = [-0.14, -0.085]
    if args.shelf != "none":
        center, height = {
            "low": (1.04, 0.735),
            "high": (1.37, 1.02),
            "transfer": (1.27, 1.326),
        }[args.shelf]
        trial["landing_shelf"] = {
            "center_from_back_m": center,
            "projection_m": 0.16 if args.shelf == "transfer" else 0.18,
            "length_m": 0.32,
            "height_m": height,
        }
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(trial, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
