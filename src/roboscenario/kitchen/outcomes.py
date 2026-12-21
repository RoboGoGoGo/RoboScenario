"""Physical event checks independent of the teacher trajectory or its phase boundaries."""

import numpy as np

from .station import COLORS, TRAVEL

WINDOW = 25  # 100 ms at 250 Hz


def _first(mask, after=0):
    """End tick of the first sustained event, or None."""
    if len(mask) - after < WINDOW:
        return None
    hits = np.flatnonzero(
        np.lib.stride_tricks.sliding_window_view(mask[after:], WINDOW).all(axis=1)
    )
    return int(after + hits[0] + WINDOW - 1) if hits.size else None


def score(station, data):
    n = station.steps + 1
    if any(
        len(v) != (n - 1 if k == "effort" else n) or not np.isfinite(v).all()
        for k, v in data.items()
    ):
        raise ValueError("Expected complete finite kitchen measurements")
    task = station.task
    p = data["position"]
    turn = data["rotation"]
    jaw = data["jaw_n"]
    travel = data["fixture"]
    touch = data["contact_n"] > 0.05
    i = list(COLORS).index(station.item)
    events = {}

    def result(failure=None):
        return dict(passed=failure is None, failure=failure, events=events)

    def still(j):
        return (
            np.linalg.norm(p[:, j] - p[0, j], axis=1).max() <= 0.003
            and np.linalg.norm(turn[:, j] - turn[0, j], axis=(1, 2)).max() <= 0.06
            and jaw[:, j].max() < 0.05
        )

    def resting(j, xy, level):
        return (
            (np.linalg.norm(p[:, j, :2] - xy, axis=1) < 0.018)
            & (abs(p[:, j, 2] - (station.height + level + 0.027)) < 0.002)
            & (np.linalg.norm(data["velocity"][:, j], axis=1) < 0.01)
            & (turn[:, j, 2, 2] > 0.98)
            & (data["support_n"][:, j] > 0.05)
            & (jaw[:, j].max(axis=1) < 0.05)
        )

    def lifted(j):
        return (p[:, j, 2] - p[0, j, 2] >= 0.08) & (jaw[:, j] > 0.05).all(axis=1)

    fixture_only = task in ("open", "close", "cabinet", "press", "hold")
    if (task != "sort" and not still(1 - i)) or (fixture_only and not still(i)):
        return result("disturbed_carton")
    if task == "hold":
        if (
            abs(data["q"] - data["q"][0]).max() > 0.002
            or touch.any()
            or abs(travel - travel[0]).max() > 0.001
        ):
            return result("moved")
        return result()

    if fixture_only or task == "store":
        fraction = travel / station.travel
        if task == "close":
            fraction = 1 - fraction
        tick = _first(fraction >= 0.95)
        if tick is None or not touch[: tick + 1].any():
            return result("missing_fixture_motion")
        events["actuated"] = tick
        if fixture_only:
            if not (fraction[-WINDOW:] >= 0.95).all() or touch[-WINDOW:].any():
                return result("fixture_not_released")
            return result()
    elif abs(travel - travel[0]).max() > 0.002:
        return result("unrequested_fixture_motion")

    first_lift = _first(lifted(i))
    if first_lift is None:
        return result("no_grasped_lift")
    events["lift"] = first_lift
    if task == "lift":
        return result(None if lifted(i)[-WINDOW:].all() else "dropped")
    if task == "store" and (events["actuated"] >= first_lift or travel[first_lift] < 0.95 * TRAVEL):
        return result("wrong_order")

    if task in ("place", "unpack", "retrieve"):
        placed = resting(i, station.mat, 0.002)
    elif task in ("stow", "store"):
        placed = resting(i, station.drawer, 0.006) & (travel >= 0.95 * TRAVEL)
    else:
        placed = resting(i, station.bin, 0.006)
    deposit = _first(placed, first_lift + 1)
    if deposit is None:
        return result("missing_deposit")
    events["deposit"] = deposit
    if task == "store":
        shut = _first(travel <= 0.05 * TRAVEL, deposit + 1)
        if shut is None or not touch[deposit : shut + 1].any():
            return result("drawer_not_closed")
        events["closed"] = shut
        # The carton must remain inside as the drawer slides.
        center = np.tile(station.drawer, (n, 1))
        center[:, 1] += TRAVEL - travel
        if (
            np.abs(p[deposit:, i, :2] - center[deposit:]).max() > 0.035
            or np.abs(p[deposit:, i, 2] - station.height - 0.033).max() > 0.005
            or jaw[deposit:, i].max() > 0.05
        ):
            return result("lost_during_closure")
        placed = resting(i, center, 0.006) & (travel <= 0.05 * TRAVEL) & ~touch
    elif task in ("sort", "return"):
        j = 1 - i if task == "sort" else i
        next_lift = _first(lifted(j), deposit + 1)
        if next_lift is None or (task == "sort" and lifted(j)[: deposit + 1].any()):
            return result("wrong_second_lift")
        events["second_lift"] = next_lift
        if task == "sort":
            placed = placed & resting(j, station.drawer, 0.006)
        else:
            placed = resting(j, station.pick[station.item], 0.0)
    if not placed[-WINDOW:].all():
        return result("not_settled_at_goal")
    return result()
