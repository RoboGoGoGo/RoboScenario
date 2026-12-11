"""Retained source texture precision, provenance and physical texture scale."""

import hashlib
import json

from roboscenario.material_appearance import TERRY_ROOT, cloth_surface


def test_original_textile_maps_keep_source_precision_and_hashes():
    receipt = json.loads((TERRY_ROOT / "manifest.json").read_text())
    assert receipt["license"] == "CC0-1.0"
    assert receipt["authors"] == {"colormass": "Photography", "Rico Cilliers": "Processing"}
    assert receipt["maps_resampled"] is False
    assert receipt["physical_material_calibrated"] is False
    for name, source in receipt["source_maps"].items():
        path = TERRY_ROOT / name
        with path.open("rb") as stream:
            assert hashlib.file_digest(stream, "sha256").hexdigest() == source["sha256"]
        with path.open("rb") as stream:
            header = stream.read(26)
        assert header[:8] == b"\x89PNG\r\n\x1a\n"
        assert int.from_bytes(header[16:20], "big") == 4096
        assert int.from_bytes(header[20:24], "big") == 4053
        assert header[24] == 16  # Preserve 16-bit source normal and roughness precision.
    surface = cloth_surface()
    assert surface["texture"].is_file()
    assert all(1 < value < 1.11 for value in surface["repeat"])
