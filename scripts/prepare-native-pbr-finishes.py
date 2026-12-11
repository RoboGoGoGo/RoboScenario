#!/usr/bin/env python3
"""Qualify explicit CAD enamel, steel, paint and glass finish roles."""

import argparse
import json
from pathlib import Path

from roboscenario.cad_finish_pbr import prepare

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--input",type=Path,required=True)
parser.add_argument("--output",type=Path,required=True)
args = parser.parse_args()
print(json.dumps(prepare(args.input,args.output)))
