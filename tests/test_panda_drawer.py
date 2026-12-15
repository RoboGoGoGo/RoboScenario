import numpy as np

from roboscenario.panda_drawer import _commands, _plan, score


def test_reserved_splits_and_matched_inputs():
    cases = list(_plan(11000, 2, 2))
    assert cases == list(_plan(11000, 2, 2))
    assert [c["split"] for c in cases] == ["train", "train", "test", "test"]
    tcp = np.array([0.3, 0, 0.49])
    assert len({c["seed"] for c in cases}) == len(cases)
    close = _commands(cases[0], "close", tcp)
    still = _commands(cases[0], "hold", tcp)
    np.testing.assert_array_equal(close[-1], still[-1])
    assert close[:, 0].max() > still[:, 0].max() + 0.09


def test_release_and_load_are_independent_of_position():
    trace = {
        "fixture_q": np.zeros((20, 1)),
        "fixture_v": np.zeros((20, 1)),
        "fixture_effort": np.zeros((20, 1)),
        "tcp": np.zeros((20, 3)),
        "q": np.zeros((20, 9)),
        "link_loads": np.zeros((20, 17, 4)),
        "object": np.zeros((20, 3)),
    }
    assert score(trace, "hold")["success"]
    trace["fixture_q"][:3] = -0.075
    assert not score(trace, "hold")["success"]
    assert not score(trace, "close")["success"]
    trace["link_loads"][3, 4, 1] = 10
    assert score(trace, "close")["success"]
    trace["fixture_effort"][2] = 0.1
    assert not score(trace, "close")["success"]
    trace["fixture_effort"][2] = 0.0
    trace["link_loads"][-1, 4, 1] = 1
    assert not score(trace, "close")["success"]
    trace["link_loads"][-1, 4, 1] = 0
    trace["link_loads"][3, 4, 1] = 100
    assert not score(trace, "close")["success"]
