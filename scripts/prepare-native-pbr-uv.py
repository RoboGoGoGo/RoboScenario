#!/usr/bin/env python3
"""Keep source geometry when a source UV triangle cannot support normal mapping."""

import argparse
import json
from pathlib import Path

from roboscenario.native_pbr_uv import prepare

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--input",type=Path,required=True)
parser.add_argument("--output",type=Path,required=True)
args = parser.parse_args()
print(json.dumps(prepare(args.input,args.output)))
