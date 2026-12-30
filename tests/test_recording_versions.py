"""Keep old kitchen revisions accessible without relabeling the recordings."""

import pytest

from roboscenario.viewer import _link_revisions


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
