"""Check kitchen upgrades without editing prior policy data."""

import json
from hashlib import sha256

import pytest

pytest.importorskip("roboassets")

from roboscenario import __main__, recordings, tasks

CURRENT = "a" * 40
EARLIER = "b" * 40


def _row(**kwargs):
    return dict(
        **tasks.shuffle(307, "lift", object_key="tomato", **kwargs),
        id="1" * 32,
        task="lift",
        robot="mobile_panda",
        method="joint_effort",
        control="teacher",
        passed=True,
        covered=True,
        channels=["wrist_rgb"],
        steps=25,
        runtime={"roboassets": {"commit": CURRENT}},
        vla=True,
    )


def test_upgrade_preserves_target_and_explicit_specimen():
    row = _row(specimen="roma")
    before = json.dumps(row)
    result = recordings._comparison(row, CURRENT)
    assert result["status"] == "current"
    assert result["changed_design_fields"] == []
    assert result["object"] == "tomato"
    assert json.dumps(row) == before
    row["runtime"]["roboassets"]["commit"] = EARLIER
    older = recordings._comparison(row, CURRENT)
    assert older["status"] == "different_assets"
    assert older["changed_recipe_fields"] == []
    assert "assets=" + EARLIER in older["replay_url"]
    row.pop("runtime")
    unknown = recordings._comparison(row, CURRENT)
    assert unknown["status"] == "unversioned" and "assets=" not in unknown["replay_url"]


def test_same_release_can_have_an_earlier_sampler():
    row = _row()
    row["design"]["recipe"].pop("produce")
    result = recordings._comparison(row, CURRENT)
    assert result["status"] == "changed_setup"
    assert result["changed_recipe_fields"] == ["produce"]
    assert result["changed_design_fields"] == ["recipe"]
    row["design"]["overrides"] = {"specimen": "retired-choice"}
    assert recordings._comparison(row, CURRENT)["status"] == "unavailable"


def _save(workspace, *, frame_name=None):
    row = _row()
    root = workspace / "pickups/episodes" / row["id"]

    def write(name, data):
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data))
        return sha256(p.read_bytes()).hexdigest()

    spec = {k: row[k] for k in ("scene", "task", "seed", "design", "object")}
    source = write("source/manifest.json", dict(id=row["id"], spec=spec, runtime=row["runtime"]))
    frames = []
    for i in (0, 25):
        name = f"000/{i}.npz"
        frames.append(
            dict(
                file=frame_name or name,
                tick=i,
                observation_sha256=write("observations/" + name, i),
                evaluation_sha256=write("evaluation/" + name, i + 1),
            )
        )
    trial = dict(trajectory_sha256=write("trajectory/000.npz", [1, 2, 3]), frames=frames)
    row["capture_sha256"] = write("manifest.json", dict(source_sha256=source, trials=[trial]))
    row["replay_sha256"] = write("replay.json", {})
    write("summary.json", row)
    return root


@pytest.fixture
def installed(monkeypatch):
    monkeypatch.setattr(recordings, "pickup_runtime", lambda: {"roboassets": {"commit": CURRENT}})


def test_opening_a_trial_compares_the_recipe_without_changing_it(installed, monkeypatch):
    from roboscenario.viewer import _kitchen_status

    row = _row()
    assert _kitchen_status(row)["status"] == "current"
    row["runtime"]["roboassets"]["commit"] = EARLIER
    assert _kitchen_status(row)["status"] == "different_assets"
    row["design"]["recipe"].pop("produce")
    original = json.dumps(row)
    assert _kitchen_status(row) == {
        "status": "changed_setup",
        "assets_revision": CURRENT,
        "recipe_fields": ["produce"],
        "design_fields": ["recipe"],
    }

    def missing():
        raise ValueError("The playback environment lacks recording dependencies")

    monkeypatch.setattr(recordings, "pickup_runtime", missing)
    assert _kitchen_status(row) == {"status": "unavailable"}
    assert json.dumps(row) == original


def test_cli_checks_all_frames_keeps_archive_unchanged_and_refuses_overwrite(tmp_path, installed):
    root = _save(tmp_path)
    original = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    (root.parent / ".trial-in-progress").mkdir()
    report = tmp_path / "review.json"
    args = ["recordings", "--workspace", str(tmp_path), "--verify-files", "--output", str(report)]
    assert __main__.main(args) == 0
    result = json.loads(report.read_bytes())
    assert result["counts"] == {"current": 1} and result["errors"] == []
    assert result["episodes"][0]["verified_frames"] == 2
    with pytest.raises(SystemExit):
        __main__.main(args)
    with pytest.raises(SystemExit):
        __main__.main([*args[:-1], str(root / "other.json")])
    assert original == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize(
    "name",
    [
        "manifest.json",
        "source/manifest.json",
        "replay.json",
        "trajectory/000.npz",
        "observations/000/25.npz",
        "evaluation/000/0.npz",
    ],
)
def test_damaged_file_is_reported_separately(tmp_path, installed, name):
    root = _save(tmp_path)
    (root / name).write_bytes(b"changed")
    assert recordings.inventory(tmp_path)["counts"] == {"current": 1}
    result = recordings.inventory(tmp_path, verify_files=True)
    assert not result["episodes"]
    assert result["errors"][0]["episode"] == root.name
    assert name in result["errors"][0]["reason"]


@pytest.mark.parametrize("name", ["../a.npz", "/x.npz", "000/0.npz"])
def test_rejects_escaping_or_reused_frame_paths(tmp_path, installed, name, capsys):
    _save(tmp_path, frame_name=name)
    assert recordings.main(["--workspace", str(tmp_path), "--verify-files"]) == 1
    assert "distinct relative frame" in json.loads(capsys.readouterr().out)["errors"][0]["reason"]
