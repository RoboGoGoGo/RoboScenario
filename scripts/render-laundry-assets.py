"""Generate the exact laundry previews used by the asset inspector."""

import hashlib
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
from roboscenario import laundry_current  # noqa: E402
from roboscenario.laundry_model import VIEWS  # noqa: E402
from roboscenario.room_layout import laundry_scene_xml  # noqa: E402

if laundry_current.RELEASE.is_file():
    if not laundry_current.available():
        raise SystemExit("The current laundry qualification is unavailable.")
    xml = laundry_current.resolve_room().xml
else:
    xml = laundry_scene_xml("rover")
identity = hashlib.sha256(xml.encode()).hexdigest()
output = root / "runs" / f"laundry-assets-preview-{identity[:16]}"
if not output.exists():
    subprocess.run(
        [
            "bash",
            str(root / "scripts/open-laundry-room.sh"),
            "render",
            "--layout",
            "rover",
            "--output",
            str(output),
        ],
        check=True,
    )
if not (output / "summary.json").is_file() or not all(
    (output / f"{view}.png").is_file() for view in VIEWS
):
    raise SystemExit(
        f"Preview incomplete at {output}. Keep its diagnostics and render to a fresh output directory."
    )
print(output)
