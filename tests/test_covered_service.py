"""One lid must travel off the vessel and come back after the food moves."""

import numpy as np
import pytest

pytest.importorskip("roboassets")

from roboscenario import tasks
from roboscenario.kitchen.activities import ACTIVITIES
from roboscenario.kitchen.cameras import covered
from roboscenario.kitchen.sequence_review import directions
from roboscenario.kitchen.station import build_station


@pytest.mark.parametrize(
    "name,seed",
    [
        ("refill_cookie_tin", 18003),
        ("exchange_lunch_side", 18102),
        ("serve_roll_and_jam", 18207),
        ("cover_steamer", 18306),
    ],
)
def test_work_on_contents_before_replacing_cover(name, seed):
    job = ACTIVITIES[name]
    scene = build_station(seed, **tasks.resolve(name, job.objects[seed % 3], seed))
    assert len(scene.items) == 3
    closing = job.order.index(0, 1)
    assert len(job.steps) == 8
    assert scene.visits[closing][0] == 0
    frame = scene.arm.base.root
    fixtures = {p.name: (p.root[:3, 3] - frame[:3, 3]) @ frame[:3, :3] for p in scene.places}
    local = (np.array([g for i, g in scene.visits]) - frame[:3, 3]) @ frame[:3, :3]
    np.testing.assert_allclose(fixtures[scene.items[0]], local[closing])
    directions(job, local, fixtures)
    local[closing, 2] -= 0.012
    with pytest.raises(ValueError, match="rim"):
        directions(job, local, fixtures)


def test_repeated_lid_view():
    names = ("cover", "rice", "dumpling")
    outcome = dict(
        passed=True,
        destination="lunch_exchange",
        workpieces=(*names, "cover"),
        events={"transfers": []},
        step_ticks=[66, 99, 192, 210, 270, 310, 390, 435],
    )
    frames = []
    for t in range(0, 451, 25):
        counts = dict(cover=10, rice=10 if t >= 100 else 0, dumpling=10)
        frames.append(dict(tick=t, sensors={"onboard": dict(visible_pixels=counts)}))
    trial = dict(frames=frames, outcome=outcome)
    assert covered(trial, "cover", names)
    for index, key in ((4, "rice"), (4, "dumpling"), (15, "cover")):
        pixels = frames[index]["sensors"]["onboard"]["visible_pixels"]
        pixels[key] = 2
        assert not covered(trial, "cover", names)
        pixels[key] = 10
