#!/usr/bin/env python3
"""Prepare explicit full-resolution architectural materials over native geometry."""

import argparse
import json
from pathlib import Path

from roboscenario.architectural_pbr import prepare

parser = argparse.ArgumentParser(description=__doc__)
for name in ("input", "materials", "output"):
    parser.add_argument("--"+name,type=Path,required=True)
parser.add_argument("--surfaces",type=Path,help="JSON mapping of exact native surface names to material assets")
args = parser.parse_args()
result = prepare(args.input,args.materials,args.output,architecture=json.loads(args.surfaces.read_text()) if args.surfaces else None)
print(json.dumps(dict(passed=result["passed"],authored=result["architectural_appearance"]["authored"],current_room_promoted=False)))
