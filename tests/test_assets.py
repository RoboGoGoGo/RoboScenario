"""External scans must be pinned, bounded and usable without network in ordinary checks."""

import hashlib
import io
import json
import tarfile

import numpy as np
import pytest
from PIL import Image

from roboscenario import assets
from roboscenario.scenario import Scenario
from roboscenario.world import TARGETS


def archive_fixture(tmp_path, monkeypatch):
    texture = io.BytesIO()
    Image.new("RGB", (4, 4), (255, 180, 20)).save(texture, format="PNG")
    mesh = b"v 0 0 0\nv .04 0 0\nv 0 .04 0\nv 0 0 .04\nvt 0 0\nvt 1 0\nvt 0 1\nf 1/1 2/2 3/3\nf 1/1 3/2 4/3\nf 1/1 4/2 2/3\nf 2/1 4/2 3/3\n"
    path = tmp_path / "source.tgz"
    with tarfile.open(path, "w:gz") as archive:
        for name, data in [("textured.obj", mesh), ("texture_map.png", texture.getvalue())]:
            item = tarfile.TarInfo("test/google_16k/" + name)
            item.size = len(data)
            archive.addfile(item, io.BytesIO(data))
    entry = {
        **assets.registry()["ycb_lemon"],
        "object_id": "test",
        "size": [0.02, 0.02, 0.02],
        "archive_bytes": path.stat().st_size,
        "archive_sha256": assets.digest(path),
    }
    monkeypatch.setattr(assets, "registry", lambda: {"test": entry})
    return path, entry


def test_scan_processing_preserves_metric_scale_and_verifies_cache(tmp_path, monkeypatch):
    path, entry = archive_fixture(tmp_path, monkeypatch)
    folder = tmp_path / "derived"
    folder.mkdir()
    assets._prepare(path, folder, folder, "test")
    assert assets._valid(folder, "test")
    vertices = np.array(
        [
            [float(x) for x in line.split()[1:]]
            for line in (folder / "visual.obj").read_text().splitlines()
            if line.startswith("v ")
        ]
    )
    np.testing.assert_allclose(vertices.max(0), [0.02] * 3)
    np.testing.assert_allclose(vertices.min(0), [-0.02] * 3)
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["license"] == "CC-BY-4.0" and "convex hull" in manifest["collision"]
    (folder / "visual.obj").write_text("tampered")
    assert not assets._valid(folder, "test")


def test_corrupt_archive_is_rejected_before_derived_writes(tmp_path, monkeypatch):
    path, _ = archive_fixture(tmp_path, monkeypatch)
    path.write_bytes(b"bad archive")
    folder = tmp_path / "derived"
    folder.mkdir()
    with pytest.raises(ValueError, match="checksum"):
        assets._prepare(path, folder, folder, "test")
    assert not list(folder.iterdir())


def test_cached_scan_does_not_download_again(tmp_path, monkeypatch):
    path, _ = archive_fixture(tmp_path, monkeypatch)
    folder = tmp_path / "cache/test"
    folder.mkdir(parents=True)
    assets._prepare(path, folder, folder, "test")

    def unexpected(*args, **kwargs):
        raise AssertionError("A valid cached asset must not cause network access")

    monkeypatch.setattr("urllib.request.urlopen", unexpected)
    assert assets.ensure_asset("test", root=tmp_path / "cache") == folder


def test_download_is_limited_to_pinned_size(tmp_path, monkeypatch):
    _, entry = archive_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *a, **k: io.BytesIO(b"x" * (entry["archive_bytes"] + 1))
    )
    with pytest.raises(ValueError, match="size limit"):
        assets.ensure_asset("test", root=tmp_path / "cache")
    assert not (tmp_path / "cache/test").exists()


def test_selected_targets_are_part_of_portable_observation_contract():
    for target in TARGETS:
        scenario = Scenario(recipe="workcell-pick-place-v1", target=target)
        assert Scenario.from_dict(json.loads(json.dumps(scenario.to_dict()))) == scenario
        assert scenario.task_config().kwargs.get("target", "block") == target
        if target != "block":
            assert target.split("_")[1] in scenario.instruction.lower()
    with pytest.raises(ValueError):
        Scenario(recipe="dual-panda-pot-lift-v1", target="ycb_lemon")
    with pytest.raises(ValueError):
        Scenario(recipe="workcell-pick-place-v1", target="https://arbitrary-model")


def test_registry_provides_immutable_identity_and_separate_asset_terms():
    values = assets.registry()
    assert len(values) == 10
    for item in values.values():
        assert len(item["archive_sha256"]) == hashlib.sha256().digest_size * 2
        assert item["archive_url"].startswith(
            "https://ycb-benchmarks.s3.amazonaws.com/data/google/"
        )
        assert item["license"] == "CC-BY-4.0" and item["credit"]
        assert all(0 < v < 0.1 for v in item["size"])


def test_scanned_world_presets_are_valid_portable_drafts():
    from roboscenario.world import World, world_presets

    presets = world_presets()
    assert set(presets) == {"produce", "pantry"}
    for value in presets.values():
        world = World.from_dict(value["world"])
        assert len(world.objects) == 3
        assert all(obj["kind"].startswith("ycb_") for obj in world.objects)
        assert world.sample(17) == world.sample(17)


def test_scan_source_hash_is_bound_into_native_contract():
    from dataclasses import replace

    from roboscenario.workcell import make_adapter

    config = Scenario(recipe="workcell-pick-place-v1", target="ycb_lemon").task_config()
    assert config.kwargs["asset_lock"] == {
        "ycb_lemon": assets.registry()["ycb_lemon"]["archive_sha256"]
    }
    with pytest.raises(ValueError, match="pins differ"):
        make_adapter(
            replace(config, kwargs={**config.kwargs, "asset_lock": {"ycb_lemon": "0" * 64}})
        )
