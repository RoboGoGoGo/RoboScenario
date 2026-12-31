"""The CLI, workspace and physical task catalog share the same object choices."""

import json

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboassets.kitchen_design import FINISHES, SIZES

from roboscenario import tasks
from roboscenario.__main__ import main
from roboscenario.shuffle import KITCHENS


def test_shuffle_covers_each_set_and_never_repeats_adjacent_choices():
    rows = [tasks.shuffle(i) for i in range(120)]
    assert rows == [tasks.shuffle(i) for i in range(120)]
    for a, b in zip([tasks.shuffle(2**32 - 1), *rows[:-1]], rows, strict=True):
        assert a["scene"] != b["scene"]
        assert a["object"] != b["object"]
        assert a["design"]["recipe"]["size"] != b["design"]["recipe"]["size"]
    for i in range(0, 120, 6):
        assert {r["object"] for r in rows[i : i + 6]} == {t.key for t in tasks.TARGETS}
    for i in range(0, 120, len(KITCHENS)):
        assert {r["scene"] for r in rows[i : i + len(KITCHENS)]} == set(KITCHENS)


@pytest.mark.parametrize("action,count", [("put", 10), ("lift", 6)])
def test_collection_across_shuffle_boundaries(action, count):
    from roboscenario.collect import collection_seeds

    for start in (29, 2**32 - 2):
        seeds = list(collection_seeds(start, 30, action))
        assert seeds[0] == start and len(set(seeds)) == 30
        rows = [tasks.shuffle(i, action) for i in seeds]
        assert {r["scene"] for r in rows} == set(KITCHENS)
        for i in range(0, 30, count):
            assert len({r["object"] for r in rows[i : i + count]}) == count
        for i in range(0, 30, 5):
            assert {r["design"]["recipe"]["size"] for r in rows[i : i + 5]} == set(SIZES)


def test_collect_fixed_lid_shuffles_kitchens_and_preserves_default_targets(tmp_path, monkeypatch):
    from roboscenario import collect, workspace_runs

    captured = []

    def capture(root, scene, task, control, settings):
        assert task == "lift" and control == "teacher"
        assert settings["object"] == "pot_lid" and settings["fixed_object"]
        captured.append((scene, settings["design"]["recipe"]["size"], settings["seed"]))
        return str(settings["seed"])

    monkeypatch.setattr(workspace_runs, "run", capture)
    monkeypatch.setattr(workspace_runs, "summary", lambda root, uid: dict(vla=True))
    opts = ["--workspace", str(tmp_path), "--seed", "2000", "--task", "lift", "--object"]
    assert collect.main([*opts, "pot_lid"]) == 0
    assert [s for _, _, s in captured] == [2000, 2001, 2002]
    assert len({room for room, _, _ in captured}) == len({size for _, size, _ in captured}) == 3
    assert tasks.shuffle(302)["object"] == "tomato"
    with pytest.raises(SystemExit):
        collect.main([*opts, "top_drawer"])


def test_counter_collection_skips_blocked_layouts(tmp_path, monkeypatch):
    from roboscenario import collect, workspace_runs
    from roboscenario.kitchen.layout import NoWorktopError

    captured = []

    def capture(root, seed, **kwargs):
        if seed not in (2105, 2106, 2111):
            raise NoWorktopError("blocked")
        captured.append(seed)
        return str(seed)

    monkeypatch.setattr(tasks, "record", capture)
    monkeypatch.setattr(workspace_runs, "summary", lambda root, uid: dict(vla=True))
    args = ["--task", "place_lid_on_counter", "--workspace", str(tmp_path), "--seed"]
    assert collect.main([*args, "2105"]) == 0
    assert captured == [2105, 2106, 2111]
    with pytest.raises(NoWorktopError, match="Found only 0"):
        collect.main([*args, "3000", "--rounds", "1"])


def test_round_setup():
    for seed in range(102, 108):
        recipe = tasks.shuffle(seed)
        scene = tasks.round_setup(seed)
        assert recipe.items() <= scene.items()
        names = {item["name"] for item in scene["instances"]}
        assert scene["target"] in scene["payload"] and scene["subject"] in names
        assert set(scene["payload"]) <= names
        assert scene["start_motion"]
        assert len([n for n in names if n.endswith("_lid")]) == 1
        stove = next(item for item in scene["instances"] if item["name"] == "oven")
        assert {"front_left", "front_right", "rear_left", "rear_right"} <= stove["links"].keys()
        lid = next(item for item in scene["instances"] if item["name"].endswith("_lid"))
        assert any("vertices" in part for part in lid["links"]["body"])
        finishes = {
            tuple(part["rgb"])
            for item in scene["instances"]
            if item["model"] == "cabinet"
            for parts in item["links"].values()
            for part in parts
        }
        assert FINISHES["fronts"][recipe["design"]["fronts"]].rgb in finishes
        assert FINISHES["counter"][recipe["design"]["counter"]].rgb in finishes


def test_retired_rotation_and_button_tasks_cannot_be_collected_or_exported():
    from roboscenario import scene_trials, workspace_runs

    actions = {task["action"] for task in tasks.catalog()}
    for action in (
        "turn_carousel",
        "set_timer",
        "zero_scale",
        "range_light",
        "start_fan",
        "release_kettle",
        "turn_mug",
        "upright_bottle",
    ):
        assert action not in actions
        with pytest.raises(ValueError, match="Unknown action"):
            tasks.shuffle(1780, action)
        assert scene_trials.manipulation_control("galley", action) is None
        old = dict(
            scene="galley", task=action, control="teacher", passed=True, channels=["onboard_rgb"]
        )
        assert not workspace_runs._eligible(old)


def test_reject_unbound_object_or_action():
    for action, obj in [("place", "mug"), ("lift", "bowl"), ("unknown", "lime")]:
        with pytest.raises(ValueError):
            tasks.run(action, obj)
    for seed in (True, -1, 2**32, 2.5):
        with pytest.raises(ValueError):
            tasks.shuffle(seed)


def test_preview_is_scored_and_keeps_last_pose():
    import roboassets as ra
    from roboassets.solids import body_frame

    result = tasks.run("lift", "mug", seed=102, preview=True)
    assert result["outcome"]["passed"]
    assert result["times"][0] == 0
    assert result["times"][-1] == pytest.approx(6.3)
    assert all(len(poses) == len(result["times"]) for poses in result["motion"].values())
    mug = result["motion"]["cortado_mug.body"]
    # Scoring uses the center of mass, while the viewer moves the asset root.
    offset = body_frame(ra.load("cortado_mug", fidelity="L1"))[0][:, 3]
    centers = np.asarray(mug).reshape(-1, 3, 4) @ offset
    np.testing.assert_allclose(
        centers[-1] - centers[0], result["outcome"]["final_delta_m"], atol=1e-8
    )
    json.dumps(result, allow_nan=False)


def test_failed_attempt_is_reported(capsys):
    assert main(["task", "lift", "lime", "--control", "stationary"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["outcome"]["failure"] == "no_grasped_lift"
    assert result["object"] == "lime"


def test_viewer_only_reads_saved_pickups(tmp_path, monkeypatch):
    from io import BytesIO
    from types import SimpleNamespace

    from roboscenario import viewer

    monkeypatch.setattr(
        viewer,
        "ThreadingHTTPServer",
        lambda address, handler: SimpleNamespace(server_port=address[1], handler=handler),
    )
    server = viewer.make_server(8766, tmp_path)

    def request(method, path, expected, *, headers="", include_headers=False):
        payload = f"{method} {path} HTTP/1.0\r\nHost: localhost:8766\r\n{headers}\r\n".encode()
        output = bytearray()
        stream = SimpleNamespace(makefile=lambda *args: BytesIO(payload), sendall=output.extend)
        server.handler(stream, ("127.0.0.1", 1), server)
        assert int(output.split()[1]) == expected
        head, body = output.split(b"\r\n\r\n", 1)
        return (head, body) if include_headers else body

    page = request("GET", "/?seed=106&mode=policy&tick=0", 200)
    assert b"VLA recordings" in page and b"Whole kitchen" in page
    assert b'id="assets"' in page
    assert b'id="cameras"' in page and b'id="versions"' in page
    assert page.index(b'id="steps"') < page.index(b'id="task"')
    for name in ("kitchen", "object", "destination", "fronts", "counter"):
        assert f'<select id="{name}"'.encode() not in page
    assert b'id="gallery"' in page and b"<dialog" not in page
    playback, setup = page.split(b'<aside class="inspector"')
    assert b'id="channels"' in playback and b'id="timeline"' in playback
    assert b'id="stage"' in setup and b'id="setup"' in setup
    assert request("GET", "/?kitchen=galley_kitchen&object=lime", 200) == page
    for field in ("preview", "run", "rounds", "hd", "stop", "render-hd", "focus"):
        assert f'id="{field}"'.encode() not in page
    head, body = request("GET", "/api/trials", 200, include_headers=True)
    assert json.loads(body) == []
    etag = head.split(b"ETag: ")[1].split(b"\r\n")[0].decode()
    conditional = f"If-None-Match: {etag}\r\n"
    assert request("GET", "/api/trials", 304, headers=conditional) == b""
    from roboscenario import runtime, workspace_runs

    current, archived = "a" * 40, "b" * 40
    saved = [
        dict(
            **tasks.shuffle(3402, "make_coffee"),
            task="make_coffee",
            id=uid,
            runtime={"roboassets": {"commit": version}},
            vla=True,
            passed=True,
            covered=True,
        )
        for version, uid in ((archived, "first"), (current, "second"))
    ]
    with monkeypatch.context() as patch:
        patch.setattr(workspace_runs, "history", lambda folder, **kwargs: saved)
        patch.setattr(runtime, "expected_revisions", lambda: {"roboassets": archived})
        old, _ = request("GET", "/api/trials", 200, include_headers=True)
        assert f"X-RoboAssets-Revision: {archived}".encode() in old
        patch.setattr(runtime, "expected_revisions", lambda: {"roboassets": current})
        head, body = request("GET", "/api/trials", 304, headers=conditional, include_headers=True)
        assert not body and f"X-RoboAssets-Revision: {current}".encode() in head
        # Older recipes may have different finishes for the very same seed.
        design = saved[0]["design"]
        design["counter"] = design["recipe"]["finishes"]["counter"] = "earlier stone"
        endpoint = "/api/routines"
        key = "make_coffee_continuous"
        assert json.loads(request("GET", endpoint, 200))[key][0]["id"] == "second"
        old = json.loads(request("GET", f"{endpoint}/{archived}", 200))
        assert old[key][0]["id"] == "first"
        assert "kitchens" not in old[key][0]
        menu = json.loads(request("GET", endpoint + "/gallery", 200))
        assert len(menu) == 1 and menu[0]["current"]
        assert menu[0]["routines"][key][0]["id"] == "second"
        retry = "d" * 32
        saved.append(dict(saved[-1], id=retry))
        bookmarked = json.loads(request("GET", f"{endpoint}/{current}/{retry}", 200))
        assert bookmarked[key][0]["id"] == retry
        assert json.loads(request("GET", f"{endpoint}/{archived}/{retry}", 200)) == {}
        request("GET", f"{endpoint}/gallery/{retry}", 404)
        saved.pop()
        saved.pop()
        assert json.loads(request("GET", endpoint, 200)) == {}
        assert json.loads(request("GET", endpoint + "/gallery", 200)) == [
            dict(current=False, revision=archived, routines=old)
        ]
        assert json.loads(request("GET", f"{endpoint}/{'c' * 40}", 200)) == {}
        for suffix in (archived[:8], "unknown", "../" + archived, archived + "/extra"):
            request("GET", f"{endpoint}/{suffix}", 404)
    request("GET", "/api/tasks/shuffle/106", 404)
    plans = json.loads(request("GET", "/api/task-plans", 200))
    stock = next(row for row in plans["actions"] if row["action"] == "stock_refrigerator")
    assert stock["step_count"] == 5 and "preview" not in stock
    assert "collection" not in stock
    assert {
        row["action"] for row in plans["actions"] if row.get("collection") == "kitchen_activities"
    } == set(tasks.ACTIVITIES)
    video = tmp_path / "task-previews" / "stock_refrigerator.mp4"
    video.parent.mkdir()
    video.write_bytes(b"test video")
    url = "/api/task-plans/stock_refrigerator.mp4"
    # Earlier direct preview links still work after a plan becomes executable.
    assert request("GET", url, 200) == b"test video"
    assert request("GET", "/api/trials", 200) == b"[]"
    video.rename(tmp_path / "other.mp4")
    video.symlink_to(tmp_path / "other.mp4")
    request("GET", url, 404)
    request("GET", "/api/task-plans/../other.mp4", 404)
    assert all(task["step_count"] == len(task["task_steps"]) for task in plans["actions"])
    for route in ("/api/tasks/run", "/api/tasks/record", "/api/trials/render"):
        request("POST", route, 405)
    uid = "a" * 32
    route = f"/api/trials/{uid}/kitchen.jpg"
    request("GET", route, 404)
    assert not (tmp_path / "pickups").exists()

    folder = tmp_path / "pickups" / "episodes" / uid
    folder.mkdir(parents=True)
    from roboscenario import workspace_runs

    job = tasks.ACTIVITIES["share_preserves"]
    saved = dict(
        id="c" * 32,
        task=job.name,
        object="honey",
        instruction=job.label + ".",
        task_steps=list(job.steps),
    )
    monkeypatch.setattr(
        workspace_runs,
        "history",
        lambda root, **kwargs: [
            {"id": uid, "task": "open"},
            {"id": "b" * 32, "task": "set_cutlery"},
            dict(saved),
        ],
    )
    instruction = "Put the honey jar on the bread board and lay the butter knife beside it."
    assert json.loads(request("GET", "/api/trials", 200, headers=conditional)) == [
        {"id": uid, "task": "open", "task_label": "Open a drawer"},
        {
            "id": "b" * 32,
            "task": "set_cutlery",
            "task_label": tasks.ACTIVITIES["set_cutlery"].label,
            "collection": "kitchen_activities",
        },
        dict(
            saved,
            task_label=job.label,
            collection="kitchen_activities",
            episode_instruction=instruction,
        ),
    ]
    monkeypatch.setattr(
        workspace_runs,
        "read",
        lambda *args: dict(saved, outcome=dict(workpieces=["honey", "next_1_butter_knife"])),
    )
    detail = json.loads(request("GET", "/api/trials/" + saved["id"], 200))
    assert detail["instruction"] == saved["instruction"]
    assert detail["activity_caption"]["instruction"] == instruction
    assert detail["activity_caption"]["steps"][0] == "Pick up the honey jar"

    from roboscenario import recordings

    original = dict(
        tasks.shuffle(307, "lift", object_key="tomato"),
        task="lift",
        id=uid,
        vla=True,
        steps=25,
        runtime={"roboassets": {"commit": "a" * 40}},
    )
    original["design"]["recipe"].pop("produce")
    monkeypatch.setattr(recordings, "pickup_runtime", lambda: {"roboassets": {"commit": "b" * 40}})
    monkeypatch.setattr(workspace_runs, "read", lambda *args, **kwargs: dict(original))
    for endpoint in ("", "/player"):
        saved_trial = json.loads(request("GET", f"/api/trials/{uid}{endpoint}", 200))
        assert saved_trial["design"] == original["design"]
        assert saved_trial["kitchen_status"]["status"] == "changed_setup"
        assert saved_trial["kitchen_status"]["recipe_fields"] == ["produce"]
    image = folder / "kitchen.jpg"
    image.write_bytes(b"saved thumbnail")
    assert request("GET", route, 200) == b"saved thumbnail"
    preview = f"/api/trials/{uid}/preview.webp"
    request("GET", preview, 404)
    (folder / "demo/kitchen").mkdir(parents=True)
    (folder / "demo/kitchen/preview.webp").write_bytes(b"cached preview")
    assert request("GET", preview, 200) == b"cached preview"
    image.rename(tmp_path / "outside.jpg")
    image.symlink_to(tmp_path / "outside.jpg")
    request("GET", route, 404)


def test_collect_visits_consecutive_rounds_and_exports_only_eligible(tmp_path, monkeypatch):
    from roboscenario import workspace_runs

    seen = []

    def record(root, seed, demo, action, object_key):
        assert object_key is None
        assert action == "lift"
        assert root == tmp_path / "pickups"
        assert demo
        seen.append(seed)
        return str(seed)

    monkeypatch.setattr(tasks, "record", record)
    monkeypatch.setattr(workspace_runs, "summary", lambda root, uid: dict(vla=uid != "103"))
    monkeypatch.setattr(workspace_runs, "export", lambda root, uid, kind: kind.encode())
    pairs = tmp_path / "pairs"
    assert (
        main(
            [
                "collect",
                "--seed",
                "102",
                "--workspace",
                str(tmp_path),
                "--output",
                str(pairs),
            ]
        )
        == 0
    )
    assert seen == [102, 103, 104]
    assert sorted(p.name for p in pairs.iterdir()) == ["102.zip", "104.zip"]


def test_lift_requires_continuous_bilateral_grasp_without_support(monkeypatch):
    from types import SimpleNamespace

    from roboscenario.kitchen import outcomes

    monkeypatch.setattr(outcomes, "_clear", lambda station, data: True)
    station = SimpleNamespace(items=["mug", "cup"], item="mug")
    n = tasks.HOLD_TICKS + 2
    data = dict(
        position=np.zeros((n, 2, 3)),
        jaw_n=np.zeros((n, 2, 2)),
        support_n=np.zeros((n, 2)),
        contact_n=np.zeros(n),
    )
    data["position"][1:, 0, 2] = tasks.LIFT_M
    data["jaw_n"][:, 0, :] = 1
    assert outcomes.score(station, data)["passed"]
    data["support_n"][-1, 0] = 1
    assert outcomes.score(station, data)["failure"] == "lost_grasp"
    data["support_n"][-1, 0] = 0
    data["jaw_n"][:, 0, 1] = 0
    assert outcomes.score(station, data)["failure"] == "no_grasped_lift"


def test_onboard_camera_tracks_torso_at_head_height():
    from roboscenario.kitchen.review import onboard_lens

    plate = np.eye(4)
    plate[2, 3] = 0.87
    lens = np.array(onboard_lens(plate)["camera_to_world_cv"])
    assert lens[2, 3] == pytest.approx(1.62)
    # The work surface is below and in front. The arm enters from camera right.
    assert lens[2, 2] < -0.6 and lens[1, 2] < -0.45
    assert np.dot(lens[:3, 0], -lens[:3, 3]) > 0
    local = np.linalg.inv(plate) @ lens
    plate[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]
    plate[:3, 3] = [2, -1, 0.9]
    np.testing.assert_allclose(
        onboard_lens(plate)["camera_to_world_cv"],
        plate @ local,
        atol=1e-7,
    )


def test_policy_mount_matches_raised_review_camera_through_torso_travel():
    from robophysics.mounted_sensors import MountedFrames

    from roboscenario.kitchen.cameras import POLICY_CAMERAS
    from roboscenario.kitchen.review import onboard_lens
    from roboscenario.kitchen.station import Station

    station = Station(102, **tasks.resolve("lift", "mug", 102))
    arm = station.arm
    mounts = arm.base.asset.sensors
    assert len({m.name for m in mounts}) == len(mounts)
    selected = {m.name: m for m in mounts if m.name in POLICY_CAMERAS}
    assert set(selected) == {"onboard", "wrist"}
    sensor = selected["onboard"]
    assert sensor.on_part and sensor.site == "mount_plate"
    frames = MountedFrames(arm.base.asset, selected.values(), robot=arm.rig)
    plate = next(part for part in arm.base.asset.parts if part.name == "mount_plate")
    for lift in (0, 0.10, 0.19):
        pose = frames.poses(arm.base.root, {"torso": lift})["onboard"]
        expected = arm.base.root.copy()
        expected[:3, 3] = (arm.base.root @ np.r_[plate.center, 1])[:3]
        expected[2, 3] += lift
        np.testing.assert_allclose(pose, expected)
        eye = (pose @ np.r_[sensor.eye_m, 1])[:3]
        np.testing.assert_allclose(
            eye, np.array(onboard_lens(expected)["camera_to_world_cv"])[:3, 3]
        )


@pytest.mark.parametrize("seed,action", [(303, "lift"), (308, "lift"), (315, "put")])
def test_room_and_gallery_share_worktop_closeup(seed, action):
    from roboscenario.kitchen.cameras import room_view
    from roboscenario.kitchen.station import Station

    recipe = tasks.shuffle(seed, action)
    station = Station(seed, **tasks.resolve(action, recipe["object"], seed))
    places = station.places
    assert {"ceiling", "kitchen_enclosure"} <= {p.name for p in places}
    clip = room_view(places, (640, 360))
    poster = room_view(places, (768, 432))
    room = room_view(places, (1920, 1080))
    pose = np.array(clip["camera_to_world_cv"])
    np.testing.assert_allclose(pose, poster["camera_to_world_cv"])
    np.testing.assert_allclose(pose, room["camera_to_world_cv"])

    def project(point):
        x, y, depth = np.array(clip["K"]) @ (np.linalg.inv(pose) @ [*point, 1])[:3]
        assert depth > 0
        return x / depth, y / depth

    for p in places:
        if p.name in (*station.items, "destination"):
            x, y = project(p.center)
            assert 64 < x < 576 and 36 < y < 324
    x, y, _ = station.arm.base.center
    assert project([x, y, 0])[1] - project([x, y, 1.5])[1] > 180


def test_front_camera_avoids_a_wall_when_food_is_hidden_by_a_lid(monkeypatch):
    from types import SimpleNamespace

    rg = pytest.importorskip("robographics")
    from roboscenario.kitchen.review import front_lens

    # First two positions see a wall. The remaining positions can see the
    # lid, but the two foods inside the closed box are never visible at t=0.
    counts = iter([0, 0, 824, 1389, 0, 652])

    def frame(*args, **kwargs):
        labels = np.zeros((180, 320), dtype=np.uint32)
        labels.flat[: next(counts)] = 1
        return SimpleNamespace(depth=np.ones_like(labels), instance=labels)

    monkeypatch.setattr(rg, "Renderer", lambda *a, **kw: SimpleNamespace(render_worlds=frame))
    labels = {"lid": 1, "rice_ball": 2, "dumpling": 3}
    lens = front_lens(np.eye(4), None, None, labels, labels)
    eye = np.asarray(lens["camera_to_world_cv"])[:3, 3]
    np.testing.assert_allclose(eye, [0.78, -0.03, 1.42])


def test_front_prefers_a_distinct_angle_but_can_use_the_only_clear_view(monkeypatch):
    from types import SimpleNamespace

    rg = pytest.importorskip("robographics")
    from roboscenario.kitchen.review import front_lens

    only_clear_eye = None

    def frame(world, camera, *, transforms):
        visible = only_clear_eye is None or np.allclose(camera.eye, only_clear_eye)
        labels = np.full((180, 320), int(visible), dtype=np.uint32)
        return SimpleNamespace(depth=np.ones_like(labels), instance=labels)

    monkeypatch.setattr(rg, "Renderer", lambda *a, **kw: SimpleNamespace(render_worlds=frame))
    options = (np.eye(4), None, None, {"blue_plate": 1}, ["blue_plate"], (), "counter")
    left = front_lens(*options)
    right = front_lens(*options, room=left)
    assert left["camera_to_world_cv"][0][3] < 0 < right["camera_to_world_cv"][0][3]

    # A nearby view is still better than placing the camera behind a wall.
    only_clear_eye = np.asarray(left["camera_to_world_cv"])[:3, 3]
    assert front_lens(*options, room=left) == left


def test_room_closeup_uses_the_entire_reach_and_keeps_the_same_camera_during_a_dwell():
    from types import SimpleNamespace

    from roboscenario.kitchen.cameras import room_view

    # A rotated base with a wrist lens looking down at the counter.
    root = np.array([[0, -1, 0, 3], [1, 0, 0, 2], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=float)
    sensor = SimpleNamespace(name="wrist", target_m=(0, 0, -0.12), eye_m=(0, 0, 0))
    asset = SimpleNamespace(name="mobile_panda", sensors=(sensor,))
    base = SimpleNamespace(name=asset.name, asset=asset, root=root, center=root[:3, 3])

    def sample(x, z):
        camera = np.diag([1.0, -1.0, -1.0, 1.0])
        camera[:3, 3] = (x, -0.65, z + 0.12)
        return {"sensors": {"wrist": {"calibration": {"camera_to_world_cv": root @ camera}}}}

    def lens(frames, size=(1920, 1080)):
        return room_view([base], size, items=["espresso_machine.control"], frames=frames)

    start, end = sample(-0.12, 0.91), sample(-0.40, 1.23)
    demo = lens([start, end])
    poster = lens([start, end, end, end], (768, 432))
    np.testing.assert_allclose(demo["camera_to_world_cv"], poster["camera_to_world_cv"])
    camera = np.linalg.inv(demo["camera_to_world_cv"])
    for point in ((-0.12, -0.65, 0.91), (-0.40, -0.65, 1.23)):
        x, y, depth = np.asarray(demo["K"]) @ (camera @ root @ [*point, 1])[:3]
        assert depth > 0
        assert 0.15 < x / depth / 1920 < 0.85 and 0.15 < y / depth / 1080 < 0.85

    wide = lens([])
    assert demo["K"][0][0] > wide["K"][0][0]
    assert lens([start, sample(0.95, 1.1)]) == wide
    asset.sensors = ()
    assert lens([start, end]) == wide


@pytest.mark.parametrize("item", ["blue_plate", "small_bowl"])
def test_counter_placements_keep_the_room_camera_beside_the_arm(item):
    from types import SimpleNamespace

    from roboscenario.kitchen.cameras import room_view

    sensor = SimpleNamespace(name="wrist", target_m=(0, 0, -0.12), eye_m=(0, 0, 0))
    asset = SimpleNamespace(name="mobile_panda", sensors=(sensor,))
    base = SimpleNamespace(name=asset.name, asset=asset, root=np.eye(4), center=np.zeros(3))
    pose = np.eye(4)
    pose[:3, 3] = [0, -0.5, 1.1]
    frame = dict(sensors=dict(wrist=dict(calibration=dict(camera_to_world_cv=pose))))
    lens = room_view([base], (1920, 1080), items=[item], destination="counter", frames=[frame])
    eye = np.asarray(lens["camera_to_world_cv"])[:3, 3]
    assert abs(eye[0]) > 0.4
    assert np.linalg.norm(eye - [0, -0.5, 0.98]) < 1.3


def test_room_camera_clears_split_level_fridge():
    from roboscenario.kitchen.cameras import room_view
    from roboscenario.kitchen.station import Station

    station = Station(205, **tasks.resolve("put", "egg", 205))
    lens = room_view(station.places, (1920, 1080))
    eye = np.asarray(lens["camera_to_world_cv"])[:3, 3]
    fridge = next(p for p in station.places if p.asset.name.startswith("refrigerator"))
    lo, hi = fridge.bounds
    for place in (station.arm.base, station.receiver):
        center = np.mean(place.bounds, axis=0)
        sightline = np.linspace(center, eye, 500)
        assert not ((sightline >= lo) & (sightline <= hi)).all(axis=1).any()


def test_put_block_visits_all_ten_destinations_and_objects():
    rows = [tasks.shuffle(i, "put") for i in range(200, 210)]
    assert {r["object"] for r in rows} == {t.key for t in tasks.PUT.targets}
    assert len({r["scene"] for r in rows}) == 10
    assert {r["design"]["recipe"]["size"] for r in rows} == set(SIZES)
    for row in rows:
        goal = tasks.resolve("put", row["object"], row["seed"])["target"]
        assert goal.destination
    with pytest.raises(ValueError):
        tasks.resolve("lift", "garlic")


def test_put_requires_transport_release_and_stable_support():
    from roboscenario.kitchen import outcomes, trials
    from roboscenario.kitchen.station import Station

    station = Station(204, **tasks.resolve("put", "lime", 204))
    data = trials.execute(station)
    result = outcomes.score(station, data)
    assert result["passed"] and result["destination"] == "bowl"
    assert result["placement_error_m"] < 0.025
    events = result["events"]
    assert events["lift"] < events["carry"] < events["release"] <= events["place"]
    for key, change in [("jaw_n", 1.0), ("support_n", 0.0), ("velocity", 0.1), ("position", 0.0)]:
        bad = data[key].copy()
        bad[-1] = change
        assert not outcomes.score(station, {**data, key: bad})["passed"]


def test_ordered_task_steps_and_legacy_recordings(tmp_path):
    from roboscenario.workspace_runs import summary

    catalog = {row["action"]: row for row in tasks.catalog()}
    assert all(row["step_count"] == len(row["task_steps"]) > 0 for row in catalog.values())
    assert catalog["open_refrigerator"]["step_count"] == 1
    action = "put_bottle_in_fridge"
    assert catalog[action]["task_steps"] == [
        "Pick up the bottle from the counter",
        "Put the bottle on the refrigerator shelf",
    ]
    uid = "a" * 32
    folder = tmp_path / "episodes" / uid
    folder.mkdir(parents=True)
    path = folder / "summary.json"
    row = dict(id=uid, task=action, steps=3375, scene="u_shape", control="stationary")
    path.write_text(json.dumps(row))
    legacy = summary(tmp_path, uid)
    assert legacy["step_count"] == 2 and legacy["steps"] == 3375
    assert json.loads(path.read_text()) == row
    recorded = ["Pick up", "Approach", "Place"]
    path.write_text(json.dumps(dict(row, task_steps=recorded)))
    assert summary(tmp_path, uid)["step_count"] == 3
