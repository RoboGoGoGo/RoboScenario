"""The source archive stays read-only and command playback bypasses the teacher."""

import io
import json
from hashlib import sha256
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import runtime as environment
from roboscenario import tasks
from roboscenario.kitchen import action_columns, replay


@pytest.fixture
def episode(tmp_path, monkeypatch):
    joints = ["left_wheel", "right_wheel", "torso", *[f"joint{i}" for i in range(1, 8)]]
    joints += ["finger_joint1", "finger_joint2"]
    robot = SimpleNamespace(
        model=SimpleNamespace(joint_names=joints), places=(), component=None, item="cup"
    )
    runtime = {key: {"commit": "a" * 40} for key in ("roboassets", "robophysics")}
    calls = []
    q = np.arange(51 * 12).reshape(51, 12) * 1e-5
    commands = q[1:] + 1e-11
    outcome = dict(passed=True, step_ticks=[10, 35, 48], effects={"dispensed_ml": 115.25})

    def run(station, *, efforts):
        assert station is robot
        np.testing.assert_array_equal(efforts, commands)
        calls.append(len(efforts))
        return dict(effort=efforts, q=q, v=-q)

    def installed(package, expected):
        if runtime[package]["commit"] != expected:
            raise ValueError(f"Wrong installed {package}")
        return runtime[package]

    monkeypatch.setattr(environment, "_installed", installed)
    monkeypatch.setattr(replay, "build_station", lambda seed, **kwargs: robot)
    monkeypatch.setattr(replay.trials, "execute", run)
    monkeypatch.setattr(replay, "score", lambda station, data: outcome)

    def archive(*, drift=False, **updates):
        meta = dict(
            **tasks.shuffle(3402, "fill_cup"),
            format="roboscenario.vla-pairs/1",
            trial="cup",
            passed=True,
            task="fill_cup",
            instruction="Fill the cup",
            robot="mobile_panda",
            action="joint_effort",
            control_hz=250,
            joints=joints,
            cameras=["onboard", "wrist"],
            runtime=runtime,
            action_mode="arm_only",
            active_actions="active_actions.npy",
            **action_columns("arm_only", joints),
            pairs=[],
            step_ticks=outcome["step_ticks"],
            effects=outcome["effects"],
        )
        path = tmp_path / "cup.zip"
        with ZipFile(path, "w") as z:
            with z.open(meta["active_actions"], "w") as f:
                np.save(f, commands[:, 2:])
            for t in (0, 25):
                obs = io.BytesIO()
                np.savez(obs, q=q[t], v=-q[t] + (0.01 if drift and t else 0))
                z.writestr(f"{t}.npz", obs.getvalue())
                with z.open(f"{t}.npy", "w") as f:
                    np.save(f, commands[t : t + 25])
                meta["pairs"].append(
                    dict(tick=t, end_tick=t + 25, observation=f"{t}.npz", action=f"{t}.npy")
                )
            z.writestr("manifest.json", json.dumps({**meta, **updates}))
        return path

    return archive, calls


def test_replay_preserves_full_precision_and_parked_efforts(episode, capsys):
    archive, calls = episode
    path = archive()
    original = path.read_bytes()
    assert tasks.main(["replay", str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["control"] == "recorded_efforts" and result["observations_checked"] == 2
    assert result["control_ticks"] == 50 and calls == [50]
    assert path.read_bytes() == original


def _save_recording(episode, tmp_path, *, drift=False, skipped=False):
    root = tmp_path / "pickups" / "episodes" / ("c" * 32)

    def save(name, data):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        return sha256(path.read_bytes()).hexdigest()

    with ZipFile(episode[0]()) as z:
        meta = json.loads(z.read("manifest.json"))
        actions = np.concatenate([np.load(io.BytesIO(z.read(p["action"]))) for p in meta["pairs"]])
    row = {k: meta[k] for k in ("scene", "task", "seed", "object", "design", "runtime", "robot")}
    row.update(
        id=root.name,
        control="teacher",
        method="joint_effort",
        channels=["onboard_rgb", "wrist_rgb"],
        passed=True,
        steps=50,
    )
    source = save("source/manifest.json", dict(id=root.name, spec=row, runtime=row["runtime"]))
    frames = []
    q = np.arange(51 * 12).reshape(51, 12) * 1e-5
    for tick in (0, 25, 50):
        name = f"000/{tick:06}.npz"
        path = root / "observations" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez(
            path,
            q=q[tick],
            v=-q[tick] + (1e-9 if drift and tick == 50 else 0),
            previous_action=actions[max(0, tick - 25) : tick],
        )
        frames.append(
            dict(file=name, tick=tick, observation_sha256=sha256(path.read_bytes()).hexdigest())
        )
    if skipped:
        frames[1]["tick"] += 1
    trial = {k: meta[k] for k in ("robot", "control_hz", "action", "joints")}
    trial.update(
        frames=frames,
        outcome=dict(passed=True, step_ticks=meta["step_ticks"], effects=meta["effects"]),
        trajectory_sha256=save("trajectory/000.npz", {}),
    )
    row["capture_sha256"] = save("manifest.json", dict(source_sha256=source, trials=[trial]))
    row["replay_sha256"] = save("replay.json", {})
    save("summary.json", row)
    return root


def test_replay_workspace_checks_terminal_state_and_never_exports(episode, tmp_path, capsys):
    root = _save_recording(episode, tmp_path)
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert tasks.main(["replay", str(root)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["observations_checked"] == 3 and result["control_ticks"] == 50
    assert result["trial"] == root.name and episode[1] == [50]
    assert before == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_replay_workspace_refuses_discontinuous_and_changed_frames(episode, tmp_path):
    root = _save_recording(episode, tmp_path, skipped=True)
    with pytest.raises(ValueError, match="Nonconsecutive"):
        replay.verify_recording(root)
    root = _save_recording(episode, tmp_path)
    (root / "observations/000/000025.npz").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Missing or changed file observations"):
        replay.verify_recording(root)
    assert not episode[1]
    root = _save_recording(episode, tmp_path, drift=True)
    with pytest.raises(ValueError, match="observation tick 50"):
        replay.verify_recording(root)
    assert episode[1] == [50]


def test_replay_reconstructs_unsampled_stock_without_changing_new_tasks(episode, monkeypatch):
    archive, calls = episode
    before = tasks.shuffle(3402, "fill_cup")["design"]
    before["recipe"].pop("produce", None)
    sampled = dict(
        before,
        recipe=dict(before["recipe"], produce={"pear": "bartlett"}),
        ingredients={"tomato": {"key": "roma"}},
    )
    current = dict(room=tasks.shuffle(3402, "fill_cup")["scene"], design=sampled)
    monkeypatch.setattr(tasks, "resolve", lambda *args, **kwargs: current)
    build = replay.build_station
    resets = []

    def station(seed, **spec):
        resets.append(spec["design"])
        return build(seed, **spec)

    monkeypatch.setattr(replay, "build_station", station)
    replay.verify_pairs(archive(design=before))
    replay.verify_pairs(archive(design=sampled))
    assert resets == [before, sampled]
    assert calls == [50, 50]
    assert "produce" in sampled["recipe"] and "ingredients" in sampled
    for changed in (
        dict(design=before, placed_produce={}),
        dict(design=dict(before, recipe=sampled["recipe"])),
        dict(design=dict(before, ingredients=sampled["ingredients"])),
        dict(design=dict(before, fronts="other")),
        dict(design=dict(before, overrides={"specimen": "roma"})),
    ):
        with pytest.raises(ValueError, match="saved kitchen"):
            replay.verify_pairs(archive(**changed))
    assert len(resets) == 2


def test_replay_refuses_a_different_kitchen_before_actuation(episode):
    archive, calls = episode
    for changes, message in [
        (dict(runtime=None), "roboassets recording revision"),
        (dict(runtime={"roboassets": {"commit": "a" * 40}}), "robophysics recording revision"),
        (
            dict(runtime={"roboassets": {"commit": "b" * 40}, "robophysics": {"commit": "a" * 40}}),
            "Wrong installed roboassets",
        ),
        (dict(scene="other"), "saved kitchen"),
        (dict(placed_produce={"tomato": {"key": "roma"}}), "produce placements"),
        (dict(placed_swaps={"apple": {"model": "plum"}}), "stock replacements"),
        (dict(active_indices=list(range(12))), "Active command columns"),
        (dict(pickup_position_m=[1, 2, 3]), "pickup position"),
        (dict(destination_position_m=[1, 2, 3]), "destination position"),
    ]:
        with pytest.raises(ValueError, match=message):
            replay.verify_pairs(archive(**changes))
    assert not calls


@pytest.mark.parametrize(
    "changes, message",
    [
        (dict(drift=True), "observation tick 25"),
        (dict(effects={"dispensed_ml": 0}), "effects"),
        (dict(step_ticks=[10, 36, 48]), "step_ticks"),
        (dict(route=[{"action": "drive"}]), "route"),
        (dict(base_travel_m=2.4), "base_travel_m"),
    ],
)
def test_replay_rejects_changed_observations_or_outcomes(episode, changes, message):
    archive, calls = episode
    with pytest.raises(ValueError, match=message):
        replay.verify_pairs(archive(**changes))
    assert calls == [50]


@pytest.mark.parametrize("action, seed", [("store_sponge", 8800), ("drain_sponge", 8918)])
def test_original_caddy_matches_the_recorded_pickup_and_goal(action, seed):
    from roboscenario.kitchen.home import _FIRST_COUNTER, _WIDE_CADDY

    spec = tasks.resolve(action, tasks.shuffle(seed, action)["object"], seed)
    old = replay.build_station(seed, **spec, recorded_revision=_FIRST_COUNTER)
    new = replay.build_station(seed, **spec)
    earlier = replay.build_station(seed, **spec, recorded_revision=_WIDE_CADDY)

    def positions(station):
        item = next(p for p in station.places if p.name == station.item)
        return dict(
            pickup_position_m=list(item.center), destination_position_m=list(station.landing)
        )

    def depth(station):
        caddy = next(p for p in station.places if p.name == "sink_caddy")
        return caddy.asset.bounds[1, 1] - caddy.asset.bounds[0, 1]

    assert depth(old) == pytest.approx(0.23)
    assert depth(new) == pytest.approx(0.264)
    original = positions(old)
    current = positions(new)
    assert positions(earlier) == current
    shifted = "pickup_position_m" if action == "drain_sponge" else "destination_position_m"
    for key in original:
        error = np.linalg.norm(np.subtract(original[key], current[key]))
        assert error == pytest.approx(0.006 if key == shifted else 0)
    replay._check_positions(old, original)
    replay._check_positions(new, current)
    with pytest.raises(ValueError, match="position"):
        replay._check_positions(new, original)


def test_old_tea_setting_restores_the_original_spoon_side():
    from roboscenario.kitchen.home import _WIDE_CADDY

    seed, action = 9201, "tea_for_one"
    spec = tasks.resolve(action, tasks.shuffle(seed, action)["object"], seed)

    def spoon(revision):
        station = replay.build_station(seed, **spec, recorded_revision=revision)
        return next(p.center for p in station.places if p.name == "spoon")

    assert np.linalg.norm(np.subtract(spoon(None), spoon(_WIDE_CADDY))) == pytest.approx(0.222)


@pytest.mark.parametrize(
    "action, seed, item, radius, height",
    [
        ("select_short_tin", 8002, "green_tea_tin", 0.032, 0.077),
        ("serve_cream", 7000, "cream_jug", 0.030, 0.068),
    ],
)
def test_first_pantry_replay_restores_contact_geometry_and_load(action, seed, item, radius, height):
    from roboscenario.kitchen.pantry import _FIRST_PANTRY

    spec = tasks.resolve(action, item, seed)

    def contact(revision):
        station = replay.build_station(seed, **spec, recorded_revision=revision)
        asset = next(p.asset for p in station.places if p.name == item)
        envelope = next(p for p in asset.parts if p.name == "envelope")
        return (*envelope.size, envelope.mass, station.offset[2])

    mass = 0.12 * (radius / 0.03) ** 2 * (height / 0.08)
    assert contact(_FIRST_PANTRY) == pytest.approx((radius, height, mass, height * 0.45))
    current = (0.030, height, 0.085, height * 0.46)
    assert contact(None) == pytest.approx(current)
    assert contact("04c100846a1dd3c144b8e38e6cb0fe781be3e938") == pytest.approx(current)
