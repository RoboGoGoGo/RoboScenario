import json
from pathlib import Path

import pytest

from roboscenario import living_pbr_release as gate


@pytest.mark.parametrize("change", ("source", "all_asset_physics_claim", "missing_switches"))
def test_current_living_release_rejects_unqualified_changes(tmp_path, change):
    candidate = gate.ROOT/"runs/asset-candidates/living-pbr-current-v1.json"
    release = json.loads(candidate.read_text())
    if change == "source":
        release["implementation_sha256"]["src/roboscenario/household_live.py"] = "changed"
    elif change == "all_asset_physics_claim":
        release["deformable_plush_qualified"] = True
    else:
        del release["evidence"]["switch_browser"]
    path = Path(tmp_path)/"release.json"
    path.write_text(json.dumps(release))
    with pytest.raises(ValueError):
        gate.verify(path=path)
