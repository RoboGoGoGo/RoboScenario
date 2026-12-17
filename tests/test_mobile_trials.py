import json
from hashlib import sha256
from zipfile import ZipFile

import pytest

from roboscenario.__main__ import main
from roboscenario.mobile_trials import collect, replay

pytest.importorskip("roboassets")
import roboassets as ra
from roboassets.robot_rooms import APPROACHES

from roboscenario.asset_room import from_environment


def test_collect_matches_full_assembly_and_separates_short_approaches(tmp_path):
    out = tmp_path / "batch"
    result = collect(out)
    count = sum(len(v) for v in APPROACHES.values())
    assert result["passed"] == 3 * count and result["failed"] == count
    assert result["starts"] == len(APPROACHES)
    assert replay(out) == result
    data = json.loads((out / "attempts.json").read_bytes())
    for trial in data["attempts"]:
        start = data["starts"][trial["start_sha256"]]
        places = {p["instance"]: p for p in start}
        assert places[trial["robot"]]["center_m"] == trial["centers_m"][0]
        assert len(trial["centers_m"]) == len(trial["wheel_radians"]) + 1
        assert set(trial["cargo"]).issubset(places)
        if trial["controller"] == "short":
            assert trial["goal"] == "dock"
            assert trial["error_m"] == pytest.approx(0.05)
            assert trial["failure"] == "missed_target" and not trial["passed"]
        else:
            assert trial["passed"]
    with pytest.raises(FileExistsError):
        collect(out)


def test_cli_executes_one_supplied_action_sequence(tmp_path, capsys):
    controls = tmp_path / "input.json"
    controls.write_text("[[0,0], [0,0]]")
    out = str(tmp_path / "attempt")
    assert main(["mobile", "list", "--room", "delivery_warehouse"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 2
    assert (
        main(
            [
                "mobile",
                "collect",
                out,
                "--room",
                "robot_cafe",
                "--robot",
                "tray_service_robot",
                "--goal",
                "dock",
                "--actions",
                str(controls),
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["steps"] == 2
    assert report["passed"] == 0 and report["failed"] == 1
    controls.write_text("[]")
    assert main(["mobile", "replay", out]) == 0
    assert json.loads(capsys.readouterr().out) == {**report, "verified": True}


@pytest.mark.parametrize(
    "bad",
    [
        ["--room", "guest_suite"],
        ["--robot", "unknown"],
        ["--goal", "hold"],
        ["--steps", "0"],
    ],
)
def test_invalid_cli_request_writes_no_attempt(tmp_path, bad, capsys):
    out = tmp_path / "bad"
    assert main(["mobile", "collect", str(out), *bad]) == 2
    assert capsys.readouterr().err
    assert not out.exists()


def test_replay_recomputes_outcomes_even_with_a_matching_file_hash(tmp_path):
    out = tmp_path / "batch"
    report = collect(out, room="robot_cafe")
    path = out / "attempts.json"
    data = json.loads(path.read_bytes())
    data["attempts"][-1]["passed"] = True
    path.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")))
    with pytest.raises(ValueError, match="hash"):
        replay(out)
    report["attempts_sha256"] = sha256(path.read_bytes()).hexdigest()
    (out / "manifest.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match="mismatch"):
        replay(out)


def test_replay_of_native_archive_checks_every_placed_model_and_pose(tmp_path):
    path = tmp_path / "rooms.zip"
    room = from_environment("vacuum_apartment")
    rows = [dict(name=p.name, asset=p.asset.name, center=p.center, yaw=p.yaw) for p in room.places]

    def export():
        with ZipFile(path, "w") as out:
            out.writestr(
                "index.json",
                json.dumps(
                    {"units": "metres, radians", "coordinates": "Z up", "sets": {room.name: rows}}
                ),
            )
            for key, model in {p.asset.name: p.asset for p in room.places}.items():
                out.writestr(f"objects/{key}.ggg", ra.ggg.dumps(model, inline=True))

    export()
    batch = tmp_path / "archive"
    original = collect(batch, archive=path)
    with pytest.raises(ValueError, match="source"):
        replay(batch)
    assert replay(batch, archive=path) == original
    # The remote never moves with the robot. Its starting pose still belongs to the room.
    next(row for row in rows if row["name"] == "television_remote")["yaw"] += 0.02
    export()
    with pytest.raises(ValueError, match="mismatch"):
        replay(batch, archive=path)


def test_loaded_cafe_replays_physics_and_failures(tmp_path, capsys):
    out = tmp_path / "cafe"
    assert main(["mobile", "collect", str(out), "--room", "robot_cafe", "--tray-hz", "100"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["tray_hz"] == 100 and report["steps"] == 430
    assert report["passed"] == 3 and report["failed"] == 1
    assert report["payload_results"][-1]["failure"] == "unstable_payload"
    assert all(result["alignment_passed"] for result in report["payload_results"])
    assert replay(out) == report
    assert (
        main(
            [
                "mobile",
                "collect",
                str(tmp_path / "bad"),
                "--room",
                "vacuum_apartment",
                "--tray-hz",
                "100",
            ]
        )
        == 2
    )
    assert not (tmp_path / "bad").exists()


def test_supplied_rest_sequence_replays_without_the_controller(tmp_path):
    out = tmp_path / "hold"
    controls = [[0.0, 0.0]] * 10
    report = collect(
        out,
        room="robot_cafe",
        robot="tray_service_robot",
        tray_hz=100,
        goal="hold",
        actions=controls,
    )
    assert report["passed"] == 1 and report["steps"] == 10
    assert report["privileged_controller"] is None
    assert replay(out) == report
    with pytest.raises(ValueError, match="steps"):
        collect(tmp_path / "bad", tray_hz=200, steps=10)
