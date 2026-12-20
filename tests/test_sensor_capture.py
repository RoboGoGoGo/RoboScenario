import json
from hashlib import sha256

import numpy as np
import pytest

pytest.importorskip("roboassets.sensors")
from roboscenario.__main__ import main
from roboscenario.mobile_trials import collect
from roboscenario.sensor_capture import audit, capture


def test_vacuum_lidar_intervals_and_forged_ranges(tmp_path):
    src, dest = tmp_path / "raw", tmp_path / "frames"
    collect(src, room="vacuum_apartment", steps=5)
    with pytest.raises(ValueError, match="control-hz"):
        capture(src, dest)
    with pytest.raises(ValueError, match="installed sensors"):
        capture(src, dest, control_hz=20, select=["front"])
    assert not dest.exists()
    report = capture(src, dest, control_hz=20, rate=10)
    assert report["trials"] == 4 and report["samples"] == 16 and report["passed"] == 3
    assert audit(src, dest) == {**report, "verified": True}
    stored = json.loads((src / "attempts.json").read_bytes())["attempts"]
    header = dest / "manifest.json"
    doc = json.loads(header.read_bytes())
    assert not doc["trials"][-1]["outcome"]["passed"]
    for t, trial in zip(doc["trials"], stored, strict=True):
        actions = []
        assert [f["tick"] for f in t["frames"]] == [0, 2, 4, 5]
        for f in t["frames"]:
            with np.load(dest / "observations" / f["file"]) as obs:
                assert set(obs.files) == {"previous_action", "lidar_range_m"}
                assert obs["lidar_range_m"].shape == (360,)
                assert np.isfinite(obs["lidar_range_m"]).any()
                actions.extend(obs["previous_action"])
            with np.load(dest / "evaluation" / f["file"]) as ids:
                assert ids.files == ["lidar_shape"]
        np.testing.assert_array_equal(actions, trial["wheel_radians"])
    f = doc["trials"][0]["frames"][0]
    path = dest / "observations" / f["file"]
    with np.load(path) as observations:
        bad = dict(observations)
    bad["lidar_range_m"][:] = 1
    np.savez_compressed(path, **bad)
    f["observation_sha256"] = sha256(path.read_bytes()).hexdigest()
    header.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="replay mismatch"):
        audit(src, dest)
    with pytest.raises(FileExistsError):
        capture(src, dest, control_hz=20)


def test_cli_inventory(capsys):
    assert main(["sensors", "list", "floor_scrubber_robot"]) == 0
    sensors = json.loads(capsys.readouterr().out)
    assert {k: m["kind"] for k, m in sensors.items()} == {
        "left": "rgbd",
        "right": "rgbd",
        "lidar": "lidar",
    }


def test_mixed_sensor_poses_and_coverage(tmp_path, monkeypatch):
    rg = pytest.importorskip("robographics")
    pytest.importorskip("robographics.sensors")

    class Fake:
        def __init__(self, w, h, **opts):
            self.shape = (h, w)

        def render_batch(self, scene, cameras):
            size = (len(cameras), *self.shape)
            return rg.Frame(
                np.zeros((*size, 3), np.uint8),
                np.ones(size, np.float32),
                np.zeros(size, np.uint32),
                np.zeros((*size, 3), np.float32),
            )

    monkeypatch.setattr(rg, "Renderer", Fake)
    src, dest = tmp_path / "raw", tmp_path / "frames"
    collect(src, room="robot_cafe", steps=2)
    result = capture(
        src,
        dest,
        room_camera=True,
        control_hz=10,
        seed=8,
        jitter_mm=2,
        effects={"depth_sigma_m": 0.01},
    )
    assert result["coverage_gaps"][0]["cup"] == 3
    assert audit(src, dest)["verified"]
    rows = json.loads((dest / "manifest.json").read_bytes())["trials"]
    frames = rows[0]["frames"]
    initial = frames[0]["sensors"]
    final = frames[-1]["sensors"]
    assert initial == rows[1]["frames"][0]["sensors"]
    assert set(initial) == {"room", "tray", "lidar"}
    assert initial["room"] == final["room"]

    def change(view):
        def position(m):
            return np.array(
                m["lidar"]["sensor_to_world"]
                if view == "lidar"
                else m[view]["calibration"]["camera_to_world_cv"]
            )[:3, 3]

        return position(final) - position(initial)

    np.testing.assert_allclose(change("tray"), change("lidar"), atol=1e-10)
    assert np.linalg.norm(change("lidar")) > 0.1
    with np.load(dest / "observations" / frames[0]["file"]) as a:
        assert "tray_instance" not in a and a["tray_depth_m"].std() > 0


def test_laser_dropout_preserves_evaluation(tmp_path):
    src, dest = tmp_path / "raw", tmp_path / "laser"
    collect(src, room="vacuum_apartment", steps=3)
    assert (
        main(
            [
                "sensors",
                "capture",
                str(src),
                str(dest),
                "--control-hz",
                "20",
                "--lidar-dropout",
                "1",
                "--select",
                "lidar",
            ]
        )
        == 0
    )
    with np.load(dest / "observations/000/000000.npz") as inputs:
        assert np.isinf(inputs["lidar_range_m"]).all()
    with np.load(dest / "evaluation/000/000000.npz") as labels:
        assert np.any(labels["lidar_shape"] >= 0)
    assert audit(src, dest)["verified"]


def test_relay_wrist_tracks_measured_motion():
    pytest.importorskip("robographics")
    from roboassets.sensors import sensor_mounts

    from roboscenario.scara import RelayBench
    from roboscenario.scara_trials import _setup
    from roboscenario.sensor_sources import Relay

    source = Relay(_setup(RelayBench()))
    view = source.visuals()
    bench = source.bench
    obs = bench.world.observe()
    q = np.zeros((2, len(source.joints)))
    q[1, source.joints.index("quill")] = 0.1
    source.arrays = {"q": q, "v": q * 0}
    for key in ("position", "rotation"):
        source.arrays[key] = np.array(
            [[obs[bench.world.key(name + ".body", key)] for name in source.focus]] * 2
        )
    (wrist,) = sensor_mounts(source.base.asset)
    origins = []
    for tick in (0, 1):
        root, positions, inputs = source.pose(tick, view)
        assert set(inputs) == {"q", "v"}
        origins.append(
            (root @ wrist.site_frame(source.base.asset, robot=source.rig, positions=positions))[
                :3, 3
            ]
        )
    np.testing.assert_allclose(origins[1] - origins[0], [0, 0, -0.1], atol=1e-10)


def test_new_robot_room_and_user_sensors(tmp_path):
    from dataclasses import replace

    import roboassets as ra
    from roboassets.sensors import ImuMount, LidarMount

    from roboscenario.asset_inputs import load_layout

    archive = tmp_path / "lab.zip"
    places = []
    for p in load_layout("vacuum_apartment"):
        if p.name == "vacuum_robot":
            asset = replace(
                p.asset,
                name="lab_rover",
                sensors=(
                    ImuMount("scanner"),
                    LidarMount("scanner", beams=20, elevations_deg=(-15, 0, 15)),
                ),
            )
            p = replace(p, name="pilot", asset=asset)
        if p.name == "vacuum_dock":
            p = replace(p, asset=replace(p.asset, sensors=(ImuMount("top"),)))
        places.append(p)
    ra.save_layout(archive, "lab", places)
    raw = tmp_path / "raw"
    dest = tmp_path / "frames"
    collect(raw, archive=archive, steps=5)
    with pytest.raises(ValueError, match="contact probes"):
        capture(
            raw, dest, archive=archive, control_hz=20, extra=[{"kind": "force", "part": "scanner"}]
        )
    capture(
        raw,
        dest,
        archive=archive,
        control_hz=20,
        extra=[{"kind": "imu", "part": "button", "name": "aux"}],
    )
    assert audit(raw, dest, archive=archive)["verified"]
    rows = json.loads((dest / "manifest.json").read_bytes())["trials"]
    assert len({t["start_group"] for t in rows}) == 1
    assert rows[0]["robot"] == "lab_rover"
    assert rows[0]["mounts"]["vacuum_dock__imu"]["instance"] == "vacuum_dock"
    with np.load(dest / "observations/000/000000.npz") as obs:
        assert obs["lidar_range_m"].shape == (3, 20)
        np.testing.assert_allclose(obs["aux_specific_force_m_s2"], [0, 0, 9.81])
        np.testing.assert_allclose(obs["vacuum_dock__imu_gyro_rad_s"], 0)


def test_contact_sensors_from_saved_bench(tmp_path):
    from dataclasses import replace

    import roboassets as ra
    from roboassets.sensors import ForceMount, ImuMount, TactileMount

    from roboscenario.scara import RelayBench
    from roboscenario.scara_trials import collect as collect_arm

    bench = RelayBench()
    arm = bench.arm.base
    arm = replace(
        arm,
        asset=replace(
            arm.asset,
            sensors=(
                ImuMount("quill", on_link=True),
                ForceMount("left_pad"),
                TactileMount("left_pad"),
            ),
        ),
    )
    archive = tmp_path / "bench.zip"
    ra.save_layout(archive, "tabletop", [bench.table, arm, *bench.objects])
    raw = tmp_path / "raw"
    dest = tmp_path / "contacts"
    collect_arm(raw, goal="left-right")
    capture(raw, dest, archive=archive, rate=10)
    frames = json.loads((dest / "manifest.json").read_bytes())["trials"][0]["frames"]
    with np.load(raw / "0.npz") as data:
        forces = data["jaw_force_n"][:, :, 0].sum(axis=1)
    peak = 0
    for f in frames:
        with np.load(dest / "observations" / f["file"]) as obs:
            touch = obs["touch_normal_n"]
            assert touch.shape == (4,)
            assert touch.sum() == pytest.approx(forces[f["tick"]])
            peak = max(peak, np.linalg.norm(obs["force_force_n"]))
    assert peak > 1
