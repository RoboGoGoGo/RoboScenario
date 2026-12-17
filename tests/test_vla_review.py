import base64
from io import BytesIO

import numpy as np
import pytest

from roboscenario.vla_review import _png, review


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
