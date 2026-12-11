"""Create split pantry qualification runs from separate original floor families."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

from roboscenario.kitchen import Suite, write_json
from roboscenario.kitchen_pantry import pantry_packages
from roboscenario.kitchen_tasks import STATION_PANTRY_TASK


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("template",type=Path)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--seed",type=int,action="append",required=True)
    p.add_argument("--printed",action="store_true",help="Add original UV print artwork without changing collision")
    args = p.parse_args()
    suite = Suite.from_dict(json.loads(args.template.read_text())).to_dict()
    packages = pantry_packages()
    kinds = {shape:[name for name,spec in packages.items() if spec.shape==shape] for shape in ("can","carton")}
    for split,subset in (("training_rooms",slice(4)),("evaluation_rooms",slice(4,None))):
        originals = suite[split]
        rooms = []
        for i,name in enumerate([n for assets in kinds.values() for n in assets[subset]]):
            room = deepcopy(originals[i%len(originals)])
            room["name"] += "-"+name.replace("_","-")
            room["pantry_preset"] = name
            if args.printed:
                room["pantry_printed"] = True
            if not {"prep_station","source_bench"} <= {station["name"] for station in room["prep_stations"]}:
                raise ValueError("Pantry qualification requires the two modeled worktops")
            rooms.append(room)
        suite[split] = rooms
    suite.update(tasks=[STATION_PANTRY_TASK],seeds=args.seed,holdout_objects=True)
    write_json(args.output,Suite.from_dict(suite).to_dict())


if __name__=="__main__":
    main()
