"""HTTP/job validation for native cleanup; fixture receipts are not physics trials."""

import time
from pathlib import Path

import pytest

from roboscenario.generate import write_json
from roboscenario.household_cleanup_trials import PROGRESS_SCHEMA, SCHEMA, revision
from roboscenario.workspace import ACTIVE, Workspace

TOYS = ["toy-car", "toy-train", "building-block", "play-ball", "robot-toy", "teddy"]


def receipt(seed=4101):
    return dict(
        schema=SCHEMA,
        task_revision=revision(),
        seed=seed,
        room="living-room",
        policy="scripted",
        manual_assistance=False,
        passed=True,
        native_resets_between_tasks=0,
        source_changed=False,
        physics_valid=True,
        assets=TOYS,
        results=[dict(asset=toy, passed=True) for toy in TOYS],
        final={
            toy: dict(inside=True, receiver_floor_supported=True, released=True, speed_m_s=0.0)
            for toy in TOYS
        },
        global_settled_ticks=20,
    )


@pytest.mark.parametrize("fault", [None, "duplicate", "supported", "revision", "physics"])
def test_cleanup_job_requires_matching_complete_native_receipt(tmp_path, monkeypatch, fault):
    launcher = tmp_path / "native-cleanup.sh"
    launcher.touch()
    monkeypatch.setattr("roboscenario.kitchen_web.native_room_runner", lambda *_: launcher)

    def command(self, identity, args, **options):
        assert args[:3] == ["bash", str(launcher), "render"]
        assert args[args.index("--task-revision") + 1] == revision()
        data = self.runs / identity / "data"
        data.mkdir()
        result = receipt()
        if fault == "duplicate":
            result["results"][-1]["asset"] = "toy-car"
        elif fault == "supported":
            result["final"]["teddy"]["receiver_floor_supported"] = False
        elif fault == "revision":
            result["task_revision"] = "old-revision"
        elif fault == "physics":
            result["physics_valid"] = False
        write_json(data / "summary.json", result)
        return 0

    monkeypatch.setattr(Workspace, "_command", command)
    manager = Workspace(tmp_path / "workspace")
    try:
        job = manager.submit_household_cleanup("living-room", {"seed": 4101})
        for _ in range(100):
            result = manager.get(job["id"])
            if result["status"] not in ACTIVE:
                break
            time.sleep(0.01)
        assert result["status"] == ("error" if fault else "complete")
        assert manager.file(job["id"], "trial.json").is_file()
        with pytest.raises(KeyError):
            manager.file(job["id"], "episode.rwepisode")
        with pytest.raises(ValueError, match="generation"):
            manager.export_dataset(job["id"])
    finally:
        manager.close()


def test_cleanup_endpoint_is_room_scoped_and_blocks_live_view(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from roboscenario.web import create_app

    launcher = tmp_path / "native-cleanup.sh"
    launcher.touch()
    monkeypatch.setattr("roboscenario.kitchen_web.native_room_runner", lambda *_: launcher)
    app = create_app(tmp_path / "workspace", checkout=Path(__file__).resolve().parents[1])
    manager = app.state.jobs
    monkeypatch.setattr(manager.pool, "submit", lambda *_: None)  # Test only queued HTTP state.
    with TestClient(app) as http:
        assert http.get("/api/living-room").json()["cleanup_available"]
        assert not http.get("/api/bedroom").json()["cleanup_available"]
        assert http.post("/api/bedroom/cleanup-trials", json={"seed": 4101}).status_code == 400
        assert http.post("/api/living-room/cleanup-trials", json={"seed": True}).status_code == 400
        response = http.post("/api/living-room/cleanup-trials", json={"seed": 4101})
        assert response.status_code == 201
        job = response.json()
        assert job["kind"] == "household-cleanup"
        assert http.post("/api/living-room/cleanup-trials", json={"seed": 4111}).status_code == 400
        assert http.post("/api/living-room/interaction", json={"seed": 4101}).status_code == 409
        data = manager.runs / job["id"] / "data"
        data.mkdir()
        progress = dict(
            schema=PROGRESS_SCHEMA,
            task_revision=job["task_revision"],
            phase="preparing",
            frame_ready=False,
            steps=0,
            updated_at=time.time(),
        )
        write_json(data / "progress.json", progress)
        assert http.get("/api/runs/" + job["id"]).json()["robot_progress"]["steps"] == 0
        url = f"/api/living-room/cleanup-trials/{job['id']}/frame"
        assert http.get(url).status_code == 404
        (data / "current.jpg").write_bytes(b"test-frame")
        assert http.get(url).content == b"test-frame"
        assert http.get(url.replace("living-room", "bedroom")).status_code == 404
        progress["task_revision"] = "stale"
        write_json(data / "progress.json", progress)
        assert "robot_progress" not in http.get("/api/runs/" + job["id"]).json()
