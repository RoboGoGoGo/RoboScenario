import base64
from io import BytesIO

import numpy as np
import pytest

from roboscenario import vla
from roboscenario.vla_review import _png, _visibility, review


def test_review_transports_rgb_bytes_exactly():
    image = pytest.importorskip("PIL.Image")
    data = np.random.default_rng(10).integers(0, 256, (91, 128, 3), dtype=np.uint8)
    uri = _png(data)
    assert uri.startswith("data:image/png;base64,")
    with image.open(BytesIO(base64.b64decode(uri.split(",")[1]))) as decoded:
        np.testing.assert_array_equal(data, np.asarray(decoded))


def test_review_catalog_only_includes_local_export_directories(tmp_path):
    workspace = tmp_path / "workspace"
    base = workspace / "vla"
    assert review(workspace, "/api/vla") == []
    folder = base / "panda-123"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text("{}")
    (base / "partial").mkdir()
    elsewhere = tmp_path / "private"
    elsewhere.mkdir()
    (elsewhere / "manifest.json").write_text("{}")
    (base / "external").symlink_to(elsewhere, target_is_directory=True)
    (base / "link").mkdir()
    (base / "link" / "manifest.json").symlink_to(elsewhere / "manifest.json")
    assert review(workspace, "/api/vla") == ["panda-123"]
    for target in ["external", "link", "..", "%2e%2e", "panda-123/a/b", "partial", "/etc/passwd"]:
        with pytest.raises(ValueError, match="Unknown recording"):
            review(workspace, "/api/vla/" + target)


@pytest.mark.parametrize(
    ("task", "goal", "item", "label"),
    [
        ("transfer", "green-blue", "package", 11),
        ("mug", "rim", "mug", 10),
        ("drawer", "close", "drawer", 200),
    ],
)
def test_visibility_requires_each_component_in_the_same_view(task, goal, item, label):
    row = {"goal": goal, "status": "success", "control": False, "split": "train"}
    doc = {"episodes": {"k": row}, "size": 16, "cameras": [{}, {}], "schedule": {"task": task}}
    ids = np.zeros((93, 2, 16, 16), dtype=np.uint16)
    left, right = vla._finger_labels()
    ids[:, :, 0, :8] = label
    ids[:, :, 1, :8] = left
    ids[:, :, 2, :8] = right
    ids[1, 0, 0, 0] = 0
    ids[1, 1, 2, 0] = 0
    ids[20:30, 1, 1, :] = 0
    ids[-1] = 0
    result = _visibility(doc, "k", ids)
    assert result["minimum"] == 8 and result["object"] == item
    seen = np.asarray(result["seen"])
    assert seen.shape == (92, 2)
    assert seen.sum(axis=0).tolist() == [91, 81]
    assert not seen[1].any()
    assert vla._visibility(doc, "k", ids, 8)[item + "_and_fingers"][1, -1]
    with pytest.raises(ValueError, match="instance"):
        _visibility(doc, "k", ids[:-1])
    for override in [
        {"goal": "still"},
        {"goal": "hold"},
        {"control": True},
        {"split": "test"},
        {"split": "development"},
        {"status": "failure"},
    ]:
        doc["episodes"]["k"] = {**row, **override}
        assert _visibility(doc, "k", ids) is None
