"""Check that saved transforms remain attached to the right kitchen meshes."""

import json
from hashlib import sha256
from types import SimpleNamespace

import numpy as np
import pytest

from roboscenario.sensor_demo import load_trajectory, trajectory

ra = pytest.importorskip("roboassets")
rg = pytest.importorskip("robographics")
pytest.importorskip("trimesh")
pytest.importorskip("PIL")
pytestmark = pytest.mark.skipif(
    not hasattr(ra.Visuals, "KITCHEN_DETAIL") or not hasattr(rg.Scene, "placement_signature"),
    reason="Requires the versioned kitchen cameras",
)


@pytest.mark.parametrize("current", [False, True])
def test_rebuild_camera_with_recorded_mesh_grouping(tmp_path, current):
    places = [
        ra.Place("pepper", ra.load("pbr_bell_pepper", fidelity="L1"), (0.2, 0.1, 0.8), 0.6),
        ra.Place("carrot", ra.load("pbr_carrot", fidelity="L1"), (-0.25, 0.2, 0.8), -0.3),
        ra.Place("cook", ra.load("pbr_cast_iron_skillet", fidelity="L1"), (0.3, 0.8, 0.8)),
    ]
    view = ra.Visuals(places, label_resolution=0, kitchen_detail=current)
    rig = SimpleNamespace(
        source=SimpleNamespace(places=places),
        view=view,
        views={"room": None},
        scene=SimpleNamespace(pose=lambda tick, view: ({}, None)),
        calibrations=lambda parents: {"room": {"camera_to_world_cv": np.eye(4)}},
    )
    data = trajectory(rig, 1)
    layout = json.loads(data["layout"].tobytes())
    if current:
        assert layout["kitchen_surfaces"] == "kitchen/1"
        assert layout["placement_sha256"] == view.placement_signature
    else:
        assert "kitchen_surfaces" not in layout
        del layout["placement_sha256"]  # Original trajectory format had neither field.
    path = tmp_path / "trajectory/000.npz"
    path.parent.mkdir()

    def restore():
        data["layout"] = np.frombuffer(json.dumps(layout).encode(), np.uint8)
        np.savez(path, **data)
        trial = dict(instances=view.labels, trajectory_sha256=sha256(path.read_bytes()).hexdigest())
        return load_trajectory(tmp_path, trial, 0)

    world, _, _, saved = restore()
    np.testing.assert_array_equal(world.transforms(), saved["initial"])
    layout["placement_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="placement order"):
        restore()
    layout["kitchen_surfaces"] = "kitchen/99"
    with pytest.raises(ValueError, match="Unsupported kitchen surfaces"):
        restore()
