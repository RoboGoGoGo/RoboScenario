"""Screen three recorded transfers before moving them into the review gallery."""

from itertools import combinations

import numpy as np


def signature(replay):
    """Measure pickup and wrist motion in the local frame of the work area."""
    motion = replay["motion"]
    # The closed appliance or the range is the common origin across layouts.
    anchors = [name for name in motion if name.endswith(".door")]
    anchor = "sink" if replay["task"] == "clear_two_mugs" else "oven"
    if replay.get("outcome", {}).get("workpieces"):
        # A counter task can be on any wall. Measure left and right relative
        # to the parked robot instead of an unrelated oven across the room.
        anchor = "mobile_panda"
    elif replay["task"] == "retrieve_peeler":
        anchor = replay["item"].split(".")[0]
    elif anchors:
        anchor = anchors[0].split(".")[0]
    instance = next(p for p in replay["instances"] if p["name"] == anchor)
    frame = np.asarray(instance["pose"]).reshape(3, 4)
    payload = replay.get("payload", replay["item"])

    def points(name):
        poses = np.asarray(motion[name]).reshape(-1, 3, 4)
        if not np.isfinite(poses).all():
            raise ValueError("Nonfinite trajectory")
        return (poses[:, :, 3] - frame[:, 3]) @ frame[:, :3]

    obj = points(payload + ".body")
    # A lid can finish in its original position. Use the first completed
    # carry to judge direction and destination for multi-grasp sequences.
    if replay.get("outcome", {}).get("events", {}).get("transfers"):
        obj = obj[: replay["outcome"]["step_ticks"][1] + 1]
    wrist = points("mobile_panda.joint7")
    samples = np.linspace(0, len(wrist) - 1, 101).round().astype(int)
    return dict(
        scene=replay["scene"],
        model=anchor,
        pickup=obj[0],
        landing=obj[-1],
        # Pure lifts have no horizontal carry. Measure the pickup side
        # instead of using the sign of sub-millimetre grasp drift.
        direction=np.sign(
            obj[0, 0]
            if anchor == "mobile_panda" and replay.get("destination") is None
            else obj[-1, 0] - obj[0, 0]
        ),
        wrist=wrist[samples] - wrist[0],
    )


def validate_trio(replays):
    """Reject near duplicates even when the kitchen, finish or duration changes."""
    if len(replays) != 3 or len({r["task"] for r in replays}) != 1:
        raise ValueError("Expected three recordings of one task")
    if not all(r["vla"] and r["passed"] and r["covered"] for r in replays):
        raise ValueError("Every recording must pass physics and policy coverage")
    rows = [signature(r) for r in replays]
    if len({row["scene"] for row in rows}) != 3:
        raise ValueError("Use three different layouts")
    if replays[0]["task"] in {"retrieve_bottle", "stock_refrigerator"}:
        if len({row["model"] for row in rows}) != 3:
            raise ValueError("Use different refrigerator models")
    if not {-1, 1} <= {r["direction"] for r in rows}:
        raise ValueError("Include both left and right carries")
    for a, b in combinations(rows, 2):
        if max(np.linalg.norm(a[k] - b[k]) for k in ("pickup", "landing")) < 0.04:
            raise ValueError("Pickup and landing positions repeat within 4 cm")
        if np.linalg.norm(a["wrist"] - b["wrist"], axis=1).max() < 0.04:
            raise ValueError("Wrist paths repeat within 4 cm")
