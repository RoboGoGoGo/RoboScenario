"""Attributed material appearance, independent of mechanical parameters."""

import json
from pathlib import Path

TERRY_ROOT = Path(__file__).with_name("assets") / "material_detail" / "terry_cloth"


def cloth_surface():
    manifest = TERRY_ROOT / "manifest.json"
    if not manifest.is_file():
        raise ValueError("Prepare the cloth appearance with scripts/prepare-material-textures.py.")
    receipt = json.loads(manifest.read_text())
    return dict(
        texture=TERRY_ROOT / receipt["maps"]["color"],
        repeat=[400 / length for length in receipt["dimensions_mm"]],
        material="terry_cloth",
    )
