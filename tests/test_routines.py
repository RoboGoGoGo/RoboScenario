"""Routine selection never joins reset episodes into one motion trace."""

import pytest

pytest.importorskip("roboassets")

from roboscenario import routines, tasks


def row(action, seed, revision):
    recipe = tasks.shuffle(seed, action)
    return dict(
        **recipe,
        task=action,
        passed=True,
        covered=True,
        vla=True,
        runtime=dict(roboassets=dict(commit=revision)),
    )


@pytest.mark.parametrize("name", routines.ROUTINES)
def test_routine_selects_all_phases_in_order(tmp_path, monkeypatch, name):
    latest = "e" * 40
    rows = []
    for action, seed, _ in routines.ROUTINES[name]:
        rows.extend(
            [
                row(action, seed, "d" * 40),
                dict(row(action, seed, latest), vla=False),
                dict(row(action, seed, latest), runtime={}),
                row(action, seed, latest),
            ]
        )
    monkeypatch.setattr(routines.workspace_runs, "history", lambda _: rows[::-1])

    def stage(folder, r, setup):
        assert r["vla"] and r["runtime"]["roboassets"]["commit"] == latest
        return dict(task=r["task"], steps=tasks.task_steps(r["task"]), setup=setup)

    monkeypatch.setattr(routines, "stage", stage)
    doc = routines.build(tmp_path, name, latest)
    assert [s["task"] for s in doc["stages"]] == [a for a, _, _ in routines.ROUTINES[name]]
    assert doc["total_steps"] >= 9 and doc["reset_between_stages"]
    rows.pop()
    with pytest.raises(ValueError, match="Missing passing"):
        routines.build(tmp_path, name, latest)


def test_collect_missing_renders_new_and_existing_policy_only_stages(tmp_path, monkeypatch):
    revision = "e" * 40
    first, second, third = routines.ROUTINES["make_coffee"]
    complete, raw, missing = [
        dict(row(action, seed, revision), id=action, has_demo=hd)
        for (action, seed, _), hd in ((first, True), (second, False), (third, True))
    ]
    rows = [complete, raw]
    calls = []
    monkeypatch.setattr(routines.workspace_runs, "history", lambda _: rows)
    monkeypatch.setattr(
        routines, "stage", lambda _, r, setup: dict(steps=tasks.task_steps(r["task"]))
    )
    monkeypatch.setattr(
        routines.workspace_runs, "ensure_kitchen_demo", lambda _, uid: calls.append(uid)
    )

    def collect(folder, seed, *, demo, action):
        assert (folder, seed, demo, action) == (tmp_path, third[1], True, third[0])
        calls.append(action)
        return action

    monkeypatch.setattr(tasks, "record", collect)
    monkeypatch.setattr(routines.workspace_runs, "summary", lambda _, uid: missing)
    with pytest.raises(ValueError, match="Missing passing"):
        routines.build(tmp_path, "make_coffee", revision)
    assert not calls
    routines.build(tmp_path, "make_coffee", revision, collect_missing=True)
    # A manifest alone cannot establish that all four MP4s and the preview survived.
    assert calls == [first[0], second[0], third[0]]


def _saved_cup(tmp_path):
    import json

    from roboscenario.room_rgbd_capture import sha256

    r = row("fill_cup", 3402, "d" * 40)
    r.update(id="a" * 32, instruction="Fill the cup", task_steps=["Fill"], steps=25)
    root = tmp_path / "episodes" / r["id"]
    (root / "source").mkdir(parents=True)
    spec = {key: r[key] for key in ("task", "seed", "object", "design", "scene")}
    source = root / "source/manifest.json"
    source.write_text(json.dumps(dict(spec=spec, runtime=r["runtime"])))
    outcome = dict(passed=True, step_ticks=[25], step_targets=["cup"])
    trial = dict(instruction=r["instruction"], outcome=outcome, frames=[{}, {}])
    manifest = root / "manifest.json"
    manifest.write_text(json.dumps(dict(source_sha256=sha256(source), trials=[trial])))
    replay = root / "replay.json"
    replay.write_text("{}")
    r.update(capture_sha256=sha256(manifest), replay_sha256=sha256(replay))
    return r


def test_routine_does_not_accept_changed_or_relabeled_sources(tmp_path):
    r = _saved_cup(tmp_path)
    replay = tmp_path / "episodes" / r["id"] / "replay.json"
    stage = routines.stage(tmp_path, r, "cup")
    assert stage["observation_action_pairs"] == 1
    assert stage["step_ticks"] == [25] and stage["step_targets"] == ["cup"]
    assert stage["replay_url"] == f"/?trial={r['id']}&seed=3402&mode=demo&tick=0"
    with pytest.raises(ValueError, match="source or version"):
        routines.stage(tmp_path, dict(r, seed=999), "cup")
    replay.write_text("changed")
    with pytest.raises(ValueError, match="Changed recording"):
        routines.stage(tmp_path, r, "cup")


def test_saved_reports_require_the_recorded_release_and_complete_trials(tmp_path, monkeypatch):
    saved = _saved_cup(tmp_path)
    entry = routines.stage(tmp_path, saved, "cup")
    monkeypatch.setattr(routines.workspace_runs, "summary", lambda folder, uid: saved)
    monkeypatch.setattr(tasks, "shuffle", lambda *_: pytest.fail("Resampled the kitchen"))
    household = dict(
        format="roboscenario.household/1",
        assets_revision="d" * 40,
        requested=1,
        ready=1,
        missing=[],
        episodes=[entry],
    )
    named = dict(
        format="roboscenario.routine/1",
        assets_revision="d" * 40,
        total_steps=1,
        stages=[entry],
    )
    for report in (household, named):
        assert routines.recorded_stages(tmp_path, report) == [entry]
    for invalid in (
        dict(household, requested=2),
        dict(household, missing=[{}]),
        dict(named, total_steps=2),
        dict(named, assets_revision="f" * 40),
        dict(named, stages=[entry, entry], total_steps=2),
        dict(named, stages=[dict(entry, capture_sha256="0" * 64)]),
        dict(named, stages=[dict(entry, seed=3500)]),
        dict(named, stages=[dict(entry, step_ticks=[17])]),
        dict(named, stages=[dict(entry, step_targets=["door"])]),
        dict(named, stages=[dict(entry, replay_sha256="1" * 64)]),
    ):
        with pytest.raises(ValueError):
            routines.recorded_stages(tmp_path, invalid)
    saved["vla"] = False
    with pytest.raises(ValueError, match="Ineligible"):
        routines.recorded_stages(tmp_path, named)


def test_gallery_links_only_complete_current_routines():
    revision = "a" * 40
    stages = routines.ROUTINES["make_coffee"]
    rows = [
        dict(row(action, seed, revision), id=str(i)) for i, (action, seed, _) in enumerate(stages)
    ]
    incomplete = [
        {},
        dict(rows[0], runtime=None),
        dict(rows[0], covered=False),
        dict(rows[0], design={}),
        *rows[1:],
    ]
    assert not routines.available(incomplete, revision)
    assert not routines.available(rows, "b" * 40)
    assert routines.available(rows[::-1], revision) == {
        "make_coffee": [
            dict(task=action, seed=seed, setup=setup, id=str(i))
            for i, (action, seed, setup) in enumerate(stages)
        ]
    }


@pytest.mark.parametrize(
    "name,count", [("make_coffee", 9), ("prepare_breakfast", 23), ("clean_after_dinner", 26)]
)
def test_continuous_requires_one_current_episode(tmp_path, monkeypatch, name, count):
    revision = "e" * 40
    rows = [
        dict(row(action, seed, revision), id=action) for action, seed, _ in routines.ROUTINES[name]
    ]
    monkeypatch.setattr(routines.workspace_runs, "history", lambda _: rows)
    ((action, seed, _),) = routines.CONTINUOUS[name]
    rows.append(dict(row(action, seed, "a" * 40), id="older"))
    with pytest.raises(ValueError, match="Missing passing"):
        routines.build(tmp_path, name, revision, continuous=True)
    rows.append(dict(row(action, seed, revision), id="continuous"))
    monkeypatch.setattr(
        routines, "stage", lambda _, r, setup: dict(steps=tasks.task_steps(r["task"]))
    )
    result = routines.build(tmp_path, name, revision, continuous=True)
    assert not result["reset_between_stages"] and len(result["stages"]) == 1
    assert result["total_steps"] == count
    available = routines.available(rows, revision)
    assert available[name + "_continuous"][0]["id"] == "continuous"
    assert len(available[name]) == len(routines.ROUTINES[name])


@pytest.mark.parametrize(
    "name,seed", [("make_coffee", 3403), ("prepare_breakfast", 3503), ("clean_after_dinner", 3407)]
)
def test_continuous_selects_exact_alternate_kitchen(tmp_path, monkeypatch, name, seed):
    revision = "b" * 40
    ((action, default, setup),) = routines.CONTINUOUS[name]
    rows = [row(action, default, revision), row(action, seed, "a" * 40)]
    monkeypatch.setattr(routines.workspace_runs, "history", lambda _: rows)
    with pytest.raises(ValueError, match="--continuous"):
        routines.build(tmp_path, name, revision, seed=seed)
    with pytest.raises(ValueError, match=f"Missing passing {action} seed {seed}"):
        routines.build(tmp_path, name, revision, continuous=True, seed=seed)
    with pytest.raises(ValueError, match="uint32"):
        routines.build(tmp_path, name, revision, continuous=True, seed=-1)
    rows.append(row(action, seed, revision))
    monkeypatch.setattr(
        routines, "stage", lambda _, r, setup: dict(steps=[], seed=r["seed"], setup=setup)
    )
    doc = routines.build(tmp_path, name, revision, continuous=True, seed=seed)
    assert doc["stages"] == [dict(steps=[], seed=seed, setup=setup)]
    assert not doc["reset_between_stages"]
    assert routines.build(tmp_path, name, revision, continuous=True)["stages"][0]["seed"] == default


def test_kitchen_switcher_lists_only_current_complete_rollouts():
    revision = "c" * 40
    task, default, other = "prepare_breakfast", 3501, 3503
    key = task + "_continuous"
    a, b = row(task, default, revision), row(task, other, revision)
    rows = [
        dict(b, id="wrong-version", runtime={}),
        dict(b, id="not-covered", covered=False),
        dict(b, id="not-passing", passed=False),
        dict(b, id="invalid", seed=-1),
        dict(b, id="changed-recipe", design={}),
        dict(b, id="latest"),
        dict(b, id="earlier"),
    ]
    # Sites with only the alternate layout can still open the whole routine.
    (one,) = routines.available(rows, revision)[key]
    assert one["id"] == "latest" and "kitchens" not in one
    rows.append(dict(a, id="default"))
    (stage,) = routines.available(rows, revision)[key]
    assert stage["id"] == "default"
    assert stage["kitchens"] == [
        dict(id="latest", seed=other, scene=b["scene"]),
        dict(id="default", seed=default, scene=a["scene"]),
    ]
    assert key not in routines.available(rows, "d" * 40)


def test_gallery_keeps_prior_routines_visible_without_combining_different_releases():
    latest, middle, old = "a" * 40, "b" * 40, "c" * 40
    stages = routines.ROUTINES["make_coffee"]

    def saved(version, action, seed):
        return dict(row(action, seed, version), id=version[0] + action)

    rows = [
        saved("unknown", "prepare_breakfast", 3501),
        saved(old, "fill_cup", 3402),
        saved(middle, "prepare_breakfast", 3503),
        saved(old, "prepare_breakfast", 3501),
        saved(old, "make_coffee", 3402),
        saved(latest, "make_coffee", 3403),
        saved(latest, *stages[0][:2]),
        *(saved(middle, *step[:2]) for step in stages[1:]),
        *(saved(old, *step[:2]) for step in stages),
    ]
    groups = routines.gallery(rows, latest)
    assert [g["revision"] for g in groups] == [latest, middle, old]
    assert [g["current"] for g in groups] == [True, False, False]
    assert [list(g["routines"]) for g in groups] == [
        ["make_coffee_continuous"],
        ["prepare_breakfast_continuous"],
        ["make_coffee"],
    ]
    assert groups[0]["routines"]["make_coffee_continuous"][0]["seed"] == 3403
    assert groups[1]["routines"]["prepare_breakfast_continuous"][0]["seed"] == 3503
    assert all(r["id"].startswith("c") for r in groups[2]["routines"]["make_coffee"])
    assert "make_coffee" not in routines.available(rows, latest)
    assert "prepare_breakfast_continuous" not in routines.available(rows, latest)
    assert routines.gallery([], latest) == []


def test_older_kitchens_survive_recipe_changes_only_in_playback(monkeypatch):
    old, new = "a" * 40, "b" * 40
    name = "make_coffee"
    rows = [
        dict(row(action, seed, old), id=action)
        for action, seed, _ in (*routines.ROUTINES[name], *routines.CONTINUOUS[name])
    ]
    earlier = routines.available(rows, old)
    assert set(earlier) == {name, name + "_continuous"}
    original = tasks.shuffle

    def changed(seed, action):
        result = original(seed, action)
        result["design"]["new_option"] = True
        return result

    monkeypatch.setattr(tasks, "shuffle", changed)
    assert routines.available(rows, old) == {}
    assert routines.select(rows, name, 3402, old) is None
    monkeypatch.setattr(tasks, "shuffle", lambda *_: pytest.fail("regenerated an archived recipe"))
    assert routines.gallery(rows, new) == [dict(current=False, revision=old, routines=earlier)]
    for bad in ({"scene": "other"}, {"design": {}}, {"object": None}, {"covered": False}):
        altered = [*rows[:-1], dict(rows[-1], **bad)]
        assert set(routines.available(altered, old, archived=True)) == {name}
    rows[0]["design"]["counter"] = "inconsistent"
    assert set(routines.available(rows, old, archived=True)) == {name + "_continuous"}


def test_gallery_keeps_old_stock_separate_on_the_same_asset_revision():
    revision = "b" * 40
    name = "make_coffee"
    key = name + "_continuous"

    def saved(action, seed, *, sampled):
        item = row(action, seed, revision)
        recipe = item["design"]["recipe"]
        if sampled:
            recipe.setdefault("produce", {"pear": "bartlett"})
        else:
            recipe.pop("produce", None)
        return dict(item, id=f"{action}-{seed}-{sampled}")

    current = "produce" in tasks.shuffle(3402, name)["design"]["recipe"]
    old = [saved(name, s, sampled=not current) for s in (3402, 3403)]
    assert not routines.available(old, revision)
    (group,) = routines.gallery(old, revision)
    assert not group["current"] and len(group["routines"][key][0]["kitchens"]) == 2
    new = saved(name, 3402, sampled=current)
    rows = [dict(old[0], id="retry"), *old, new]
    (group,) = routines.gallery(rows, revision)
    assert group["current"] and group["routines"][key][0]["id"] == new["id"]
    (earlier,) = routines.gallery(rows, revision, assets=revision, trial=old[0]["id"])
    assert not earlier["current"]
    assert {r["id"] for r in earlier["routines"][key][0]["kitchens"]} == {r["id"] for r in old}
    assert not routines.gallery(rows, revision, assets=revision, trial="missing")

    stages = [
        saved(action, seed, sampled=i == 0)
        for i, (action, seed, _) in enumerate(routines.ROUTINES[name])
    ]
    assert not routines.gallery(stages, revision)
    assert not routines.gallery(stages, "c" * 40)


def test_household_checks_every_kitchen_and_collects_only_the_gaps(tmp_path, monkeypatch):
    from collections import Counter

    revision = "d" * 40
    plan = list(routines._household_plan())
    assert Counter(k for k, *_ in plan) == dict(continuous=17, stage=15, appliance=4)
    assert len({(task, seed) for _, task, seed, _ in plan}) == len(plan) == 36
    assert [
        (task, setup) for kind, task, seed, setup in plan if kind == "stage" and seed == 3406
    ] == [(task, setup) for task, _, setup in routines.ROUTINES["make_coffee"]]
    rows = [dict(row(t, s, revision), id=str(i)) for i, (_, t, s, _) in enumerate(plan)]
    previous = [
        dict(rows[0], runtime=dict(roboassets=dict(commit="e" * 40))),
        dict(rows[1], design={}),
        dict(rows[2], covered=False),
        *rows[3:],
    ]
    calls = []
    monkeypatch.setattr(routines.workspace_runs, "history", lambda _: previous)
    monkeypatch.setattr(
        routines,
        "stage",
        lambda _, r, setup: dict(episode=r["id"], seed=r["seed"], task=r["task"], setup=setup),
    )
    monkeypatch.setattr(
        routines.workspace_runs, "ensure_kitchen_demo", lambda _, uid: calls.append(uid)
    )

    def collect(folder, seed, *, demo, action):
        assert folder == tmp_path and demo
        i = len(calls)
        assert (rows[i]["task"], rows[i]["seed"]) == (action, seed)
        calls.append("new-" + str(i))
        return str(i)

    monkeypatch.setattr(tasks, "record", collect)
    monkeypatch.setattr(routines.workspace_runs, "summary", lambda _, uid: rows[int(uid)])
    report = routines.household(tmp_path, revision)
    assert report["ready"] == len(plan) - 3 and report["with_demo"] == 0
    assert [(m["task"], m["seed"]) for m in report["missing"]] == [p[1:3] for p in plan[:3]]
    assert not calls
    refreshed = routines.household(tmp_path, revision, collect_missing=True)
    assert refreshed["ready"] == refreshed["requested"] == len(plan) and not refreshed["missing"]
    assert calls == ["new-0", "new-1", "new-2", *map(str, range(3, len(plan)))]
    assert [e["episode"] for e in refreshed["episodes"]] == [str(i) for i in range(len(plan))]
    assert previous[1]["design"] == {} and not previous[2]["covered"]


def test_household_cli_is_read_only_by_default(tmp_path, monkeypatch, capsys):
    import json

    monkeypatch.setattr(routines, "pickup_runtime", lambda: {"roboassets": {"commit": "f" * 40}})
    args = ["all", "--workspace", str(tmp_path)]
    assert routines.main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ready"] == 0 and len(report["missing"]) == 36
    assert not list(tmp_path.iterdir())
    for extra in (["--seed", "3403"], ["--continuous"]):
        with pytest.raises(SystemExit):
            routines.main(args + extra)
