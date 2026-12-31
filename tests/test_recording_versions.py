"""Keep old kitchen revisions accessible without relabeling the recordings."""

import pytest

from roboscenario.viewer import _link_repeats, _link_revisions


def sample(revision, uid):
    return dict(
        id=uid,
        task="open_refrigerator",
        seed=1500,
        object="refrigerator",
        scene="horseshoe",
        design=dict(size="large", counter="oak"),
        robot="mobile_panda",
        control="effort",
        hz=250,
        channels=["wrist_rgb", "onboard_rgb"],
        vla=True,
        runtime=dict(roboassets=dict(commit=revision)),
    )


def test_revision_links_prefer_newest_eligible_and_ignore_dict_order():
    old, new = "a" * 40, "b" * 40
    rows = [sample(new, "latest"), sample(new, "prior"), sample(old, "original")]
    rows[-1]["design"] = dict(counter="oak", size="large")
    _link_revisions(rows)
    assert rows[-1]["other_revisions"] == {new: "latest"}
    for row in rows[:2]:
        assert row["other_revisions"] == {old: "original"}


@pytest.mark.parametrize(
    "delta",
    [
        dict(seed=1501),
        dict(design={}),
        dict(robot="other"),
        dict(object="freezer"),
        dict(task="close_refrigerator"),
        dict(hz=500),
        dict(channels=[]),
        dict(vla=False),
        dict(runtime=None),
        dict(runtime={}),
        dict(control=None),
    ],
)
def test_no_revision_links_across_unmatched_setups(delta):
    rows = [sample("a" * 40, "before"), dict(sample("b" * 40, "after"), **delta)]
    _link_revisions(rows)
    assert all("other_revisions" not in r for r in rows)


def _kitchen(commit, uid, *, sampled=False):
    row = sample(commit, uid)
    recipe = dict(template=row["scene"], seed=row["seed"], size="generous")
    if sampled:
        recipe["produce"] = {"apple": "long_pear"}
    row["design"]["recipe"] = recipe
    return row


def test_produce_link_keeps_exact_matches_distinct_and_prefers_same_release():
    old, middle, current = "a" * 40, "b" * 40, "c" * 40
    original = _kitchen(old, "original")
    fixed = _kitchen(middle, "fixed")
    named = _kitchen(middle, "named", sampled=True)
    retry = _kitchen(middle, "previous", sampled=True)
    new = _kitchen(current, "new", sampled=True)
    _link_revisions([new, named, retry, fixed, original])
    assert original["other_revisions"] == {middle: "fixed"}
    assert new["other_revisions"] == {middle: "named"}
    assert original["produce_variant"] == dict(id="new", assets=current, sampled=True)
    assert fixed["produce_variant"] == dict(id="named", assets=middle, sampled=True)
    for row in (new, named, retry):
        assert row["produce_variant"] == dict(id="fixed", assets=middle, sampled=False)
        assert row["design"]["recipe"]["produce"] == {"apple": "long_pear"}
    assert "produce" not in fixed["design"]["recipe"]


@pytest.mark.parametrize(
    "change",
    [
        {"size": "grand"},
        {"swaps": {"kettle": "other"}},
        {"template": "one_wall"},
        {"produce": None},
        {"produce": {}},
    ],
)
def test_produce_link_requires_a_complete_match_except_for_stock(change):
    old = _kitchen("a" * 40, "old")
    new = _kitchen("b" * 40, "new", sampled=True)
    new["design"]["recipe"].update(change)
    _link_revisions([new, old])
    assert all("produce_variant" not in r for r in (old, new))


def test_no_produce_links_for_changed_task_ingredients_or_ineligible_retries():
    fixed = _kitchen("a" * 40, "fixed")
    different = _kitchen("b" * 40, "named", sampled=True)
    different["design"]["ingredients"] = {"lime": {"key": "orchard_lime"}}
    failed = dict(_kitchen("b" * 40, "failed", sampled=True), vla=False)
    rows = [failed, different, fixed]
    _link_revisions(rows)
    assert all("produce_variant" not in row for row in rows)


def test_explicit_repeat_tracks_a_verified_source_across_recipe_changes_and_retries():
    original = dict(sample("a" * 40, "original"), capture_sha256="1" * 64)
    origin = dict(trial="original", capture_sha256="1" * 64, assets_revision="a" * 40)
    first = dict(sample("b" * 40, "first"), repeat_of=origin)
    second = dict(first, id="second", scene="galley", design=dict(counter="stone"))
    mismatches = [
        dict(first, id="changed", repeat_of=dict(origin, capture_sha256="2" * 64)),
        dict(first, id="bad", repeat_of=dict(origin, assets_revision="b" * 40)),
        dict(first, id="absent", repeat_of=dict(origin, trial="deleted")),
        dict(first, id="malformed", repeat_of=dict(origin, trial=[])),
        dict(first, id="seed", seed=1501),
        dict(first, id="failed", vla=False),
    ]
    _link_repeats([second, first, original, *mismatches])
    assert original["repeated_trials"] == ["second", "first"]
    assert second["original_trial"] == first["original_trial"] == original["id"]
    assert not any("original_trial" in r for r in mismatches)
