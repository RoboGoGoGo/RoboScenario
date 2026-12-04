"""Opt-in native integration: ROBOSCENARIO_NATIVE_TESTS=1 pytest tests/test_native.py."""

import json
import os

import numpy as np
import pytest

from roboscenario.generate import export_policy_dataset, generate
from roboscenario.scenario import Scenario

pytestmark = pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1",
    reason="Native physics test explicitly enabled; requires robosuite and EGL",
)


@pytest.fixture(scope="module")
def job(tmp_path_factory):
    output = tmp_path_factory.mktemp("roboscenario") / "job"
    summary = generate(
        Scenario(camera_size=64), output, report=True, live_output=output.parent / "scene.json"
    )
    assert summary["errors"] == 0
    export_policy_dataset(output)
    return output, summary


def test_native_generation_and_policy_loader(job):
    from robogogogo.workbench.episodes import Episode
    from robopolicy.data import load_frames

    output, summary = job
    assert summary["attempted"] == 3 and summary["successful"] == 3
    assert (output / "report.html").is_file()
    for row in summary["episodes"]:
        episode = Episode(output / row["episode"])
        assert episode.data["state"].shape[0] == episode.steps + 1
        assert episode.spec.task_metadata["privileged_state"] is False
        assert set(episode.images(0)) == {"agentview", "robot0_eye_in_hand"}
        assert episode.manifest["policy"]["runtime"]["uses_privileged_state"] is True
        checks = [d["scenario"] for d in episode.diagnostics]
        assert {c["behavior_stage"] for c in checks} == {
            "approach",
            "descend",
            "close",
            "lift",
            "hold",
        }
        assert checks[-1]["success"] and checks[-1]["grasp_contact"]
        assert checks[-1]["height_above_rest_m"] >= 0.1
        assert checks[-1]["linear_speed_m_s"] < 0.03
        assert checks[-1]["valid_hold_steps"] >= 5
    for split in ("train", "validation"):
        batch, processor, manifest = load_frames(output, split=split)
        assert len(batch["action"]) > 0
        assert batch["rgb"].shape[1:] == (3, 64, 64)
        assert np.isfinite(batch["action"].numpy()).all()
        assert manifest["teacher"]["uses_privileged_state"]
        assert processor["camera"] == "agentview"
    with pytest.raises(FileExistsError):
        export_policy_dataset(output)
    with pytest.raises(FileExistsError):
        generate(Scenario(), output)


def test_step_budget_retains_failure_episodes(tmp_path):
    from robogogogo.workbench.episodes import Episode

    output = tmp_path / "bounded"
    summary = generate(
        Scenario(train_seeds=(7,), validation_seeds=(100007,), max_steps=1, camera_size=64), output
    )
    assert summary["complete"] and summary["successful"] == 0
    assert summary["attempted"] == 2 and summary["errors"] == 0
    for row in summary["episodes"]:
        episode = Episode(output / row["episode"])
        assert episode.steps == 1 and episode.summary()["success"] is False
        assert episode.data["truncated"][-1]
    with pytest.raises(ValueError, match="successful episode in each split"):
        export_policy_dataset(output)
    assert not (output / "dataset.json").exists()


def test_tampered_archive_is_rejected(job):
    output, summary = job
    archive = output / summary["episodes"][0]["episode"]
    index = output / "dataset.json"
    # Preserve the exported index as evidence; use a fresh directory for the tamper check.
    import shutil
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        copied = Path(tmp)
        for path in output.glob("*.json"):
            if path.name != index.name:
                shutil.copyfile(path, copied / path.name)
        for row in summary["episodes"]:
            shutil.copyfile(output / row["episode"], copied / row["episode"])
        with (copied / archive.name).open("ab") as stream:
            stream.write(b"tampered")
        with pytest.raises(ValueError, match="Episode file changed"):
            export_policy_dataset(copied)
    assert json.loads(index.read_text())["complete"]


def test_live_frames_are_native_and_recording_alignment_is_preserved(job):
    import base64
    import io

    from PIL import Image
    from robogogogo.workbench.episodes import Episode

    output, summary = job
    packet = json.loads((output.parent / "scene.json").read_text())
    episode = Episode(output / summary["episodes"][-1]["episode"])
    assert packet["schema"] == "robogogogo-live-scene-v1"
    assert packet["phase"] == "episode_complete"
    assert packet["seed"] == episode.manifest["seed"]
    assert packet["step"] == episode.steps
    assert packet["simulation_time"] == episode.data["timestamp"][-1]
    assert packet["diagnostics"]["generation"]["episode"] == 3
    assert packet["diagnostics"]["scenario"]["behavior_stage"] == "hold"
    assert set(packet["images"]) == set(episode.spec.camera_shapes)
    np.testing.assert_array_equal(packet["state"], episode.data["state"][-1])
    for name, data in packet["images"].items():
        assert data.startswith("data:image/jpeg;base64,")
        with Image.open(io.BytesIO(base64.b64decode(data.split(",")[1]))) as image:
            assert image.size == (64, 64) and image.mode == "RGB"
