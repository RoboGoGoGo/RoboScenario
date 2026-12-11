"""Explicit browser robot trials; these are scripted, stationary Panda tasks."""

from .domestic_model import ROOMS, build

MOVE_KINDS = {"book", "magazine", "cushion", "pillow", "folded-linen", "slippers", "tray", "chair"}


def trials(room):
    primary = "robot-toy" if room == "living-room" else "bedroom-phone"
    props = sorted(ROOMS[room]["props"], key=lambda p: p["id"] != primary)
    rows = []
    for prop in props:
        if prop.get("gate"):
            continue
        goal = "move" if prop["kind"] in MOVE_KINDS else "lift"
        rows.append(
            dict(
                asset=prop["id"],
                goal=goal,
                label=("Push · " if goal == "move" else "Pick up · ") + prop["name"],
            )
        )
    if room == "living-room":
        rows.insert(1, dict(asset="toy-train", goal="basket", label="Train into basket"))
        rows.insert(2, dict(asset="play-ball", goal="basket", label="Ball into basket"))
    for fixture in build(room)[1]:
        if fixture.get("joint"):
            rows.extend(
                dict(asset=fixture["id"], goal=goal, label=verb + " · " + fixture["name"])
                for goal, verb in (("open", "Open"), ("close", "Close"))
            )
    return tuple(rows)


TRIALS = {room: trials(room) for room in ROOMS}
