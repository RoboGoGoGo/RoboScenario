"""Synthetic regression traces for evaluating the scorer without a simulator."""

import numpy as np


def reference(task, case):
    if task["skill"] != "transfer":
        raise ValueError("Choose a transfer")
    ep = dict(task_id=task["id"], controller="synthetic-regression", frames=[])
    if case == "error":
        return dict(ep, error="injected simulation error")
    reset = task["reset"]
    item = task["roles"]["item"]
    destination = task["roles"]["destination"]
    start = np.array(reset["item_bounds"])
    low, high = np.array(reset["interior"])
    delta = (low + high) / 2 - start.mean(0)
    delta[2] = low[2] - start[0, 2]
    if case == "outside":
        delta[0] += high[0] - low[0]
    if case == "held":
        delta[2] += high[2] - low[2]

    def append(bounds, held=None, supported=False, opened=True):
        positions = {}
        if "access_joint" in reset:
            positions[reset["access_joint"]] = reset["access_target"] if opened else 0
        ep["frames"].append(
            dict(
                step=len(ep["frames"]),
                bounds={item: bounds.tolist()},
                translation={destination: [0, 0, 0]},
                support={item: destination} if supported else {},
                positions=positions,
                held=held,
            )
        )

    append(start, opened=False)
    if case == "timeout":
        for _ in range(task["budget"]):
            append(start)
        return ep
    append(start, "other" if case == "wrong" else item, opened=case != "closed")
    for f in np.linspace(0, 1, 11):
        append(start + f * delta, item)
    for _ in range(task["settle_steps"]):
        append(start + delta, item if case == "held" else None, case == "valid")
    return ep
