"""A slow start or a new episode must not hide another episode's finished HD demo."""

import json
import os

import pytest

pytest.importorskip("roboassets")
from roboscenario import workspace_runs


def episode(parent, number, *, ready=True):
    uid = f"{number:032x}"
    root = parent / "episodes" / uid
    root.mkdir(parents=True)
    row = dict(
        id=uid,
        created=f"2026-12-30T10:00:{number:02d}",
        task="lift",
        scene="townhouse_bar",
        object="tomato",
        control="teacher",
        passed=True,
        channels=["wrist_rgb", "onboard_rgb"],
    )
    (root / "summary.json").write_text(json.dumps(row))
    if ready:
        complete(root)
    return root


def complete(root):
    hd = root / "demo" / "kitchen"
    hd.mkdir(parents=True)
    (hd / "manifest.json").write_text("{}")
    (hd / "preview.webp").write_bytes(b"preview")
    os.utime(root.parent)


def test_concurrent_initial_load_incremental_add_remove_and_demo_publication(tmp_path, monkeypatch):
    cache = {}
    initial = [episode(tmp_path, i) for i in range(35)]
    partial = episode(tmp_path, 35, ready=False)
    expected = workspace_runs.history(tmp_path)
    reads = []
    read = workspace_runs._summary

    def track(root):
        reads.append(root)
        return read(root)

    monkeypatch.setattr(workspace_runs, "_summary", track)
    assert workspace_runs.history(tmp_path, cache=cache) == expected
    assert len(reads) == 36 and len(cache) == 35
    assert expected[0]["id"] == partial.name and not expected[0]["has_demo"]
    reads.clear()
    added = episode(tmp_path, 36)
    complete(partial)
    # Simulate removal and a new publication under the same ID.
    initial[8].rename(tmp_path / "elsewhere")
    initial[9].rename(tmp_path / "prior")
    replaced = episode(tmp_path, 9, ready=False)
    rows = workspace_runs.history(tmp_path, cache=cache)
    assert len(reads) == 3 and set(reads) == {partial, added, replaced}
    assert rows == workspace_runs.history(tmp_path)
    assert rows[0]["id"] == added.name and rows[1]["has_demo"] and rows[1]["has_preview"]
    assert initial[8].name not in {row["id"] for row in rows}
    assert not next(row["has_demo"] for row in rows if row["id"] == replaced.name)
    assert len(cache) == 35


def test_invalid_directories_and_symlinks_do_not_reuse_a_good_entry(tmp_path):
    cache = {}
    folder = episode(tmp_path, 1)
    assert len(workspace_runs.history(tmp_path, cache=cache)) == 1
    original = folder.rename(tmp_path / "elsewhere")
    folder.symlink_to(original, target_is_directory=True)
    (folder.parent / ("c" * 32)).mkdir()
    (folder.parent / ("e" * 32)).write_text("{}")
    assert workspace_runs.history(tmp_path, cache=cache) == []
    assert cache == {}
