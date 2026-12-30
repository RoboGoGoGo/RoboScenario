"""Independent, replay-only checks for handoffs and regrasped workpieces."""

import numpy as np


def directions(job, local, fixtures):
    def target(i, name, offset=(0, 0), tolerance=0.014):
        actual = local[i, :2] - fixtures[name][:2]
        if np.linalg.norm(actual - offset) > tolerance:
            raise ValueError("The intermediate or final placement does not match the task")

    kind = job.goal
    if kind in {"cookie_tin", "lunch_exchange", "bread_keeper", "covered_steamer"}:
        target(0, "trivet")
        closing = 2 if kind == "bread_keeper" else 3
        target(closing, kind)
        if (
            abs(local[closing, 2] - fixtures[kind][2] - 0.068) > 0.002
            or abs(local[0, 2] - fixtures["trivet"][2] - 0.014) > 0.002
        ):
            raise ValueError("Cover is not supported by the pad or rim")
        if kind == "bread_keeper":
            target(1, "bread_plate")
            target(3, "jam_saucer")
        elif kind == "lunch_exchange":
            target(1, "rice_plate")
            target(2, kind)
        else:
            target(1, kind, (0, -0.042))
            target(2, kind, (0, 0.042))
    elif kind == "weighed_citrus":
        target(0, "scale")
        target(1, "produce_basket", tolerance=0.05)
    elif kind == "weighed_rolls":
        target(0, "scale")
        target(1, "roll_tray", (0, -0.062))
        target(2, "scale")
        target(3, "roll_tray", (0, 0.062))
    elif kind == "bakery_box":
        target(0, "cooling_rack")
        target(1, "bakery_box", (0, -0.060))
        target(2, "bakery_box", (0, 0.060))
    elif kind == "resting_board":
        target(0, "resting_board")
        target(1, "dinner_plate", (0, -0.048))
        target(2, "dinner_plate", (0, 0.048))
    elif kind == "breakfast_swap":
        for i, name in enumerate(("spare", "egg_plate", "roll_plate")):
            target(i, name)
    elif kind == "bento_order":
        target(0, "spare")
        for i in range(1, 4):
            target(i, "bento", (0, (i - 2) * 0.093))
    else:
        raise ValueError(f"No sequence checks for {kind}")


def visits(job, replay):
    """Check each contact and release against that specific leg of the replay."""
    ticks = replay["step_ticks"]
    outcome = replay["outcome"]
    rows = outcome["events"].get("transfers", ())
    names = outcome["workpieces"]
    physical = list(dict.fromkeys(names))
    if (
        len(rows) != len(job.order)
        or len(ticks) != 2 * len(rows)
        or len(names) != len(rows)
        or tuple(physical.index(n) for n in names) != job.order
    ):
        raise ValueError("Missing handoff or switched bodies")
    last = {}
    for i, (name, row) in enumerate(zip(names, rows, strict=True)):
        grasp, release = row["grasp"], row["release"]
        lift, place = ticks[2 * i : 2 * i + 2]
        if (
            row["workpiece"] != name
            or not 0 < grasp < lift < release <= place - 124
            or not np.isfinite(row["support_n"])
            or row["support_n"] <= 0.1
        ):
            raise ValueError("Missing independent release and support")
        start = last.get(name, 0)
        p = np.asarray(replay["motion"][name + ".body"]).reshape(-1, 3, 4)[:, :, 3]
        if not (
            grasp > start + 75
            and p[lift, 2] - p[start, 2] > 0.079
            and np.linalg.norm(p[start:grasp] - p[start], axis=1).max() <= 0.0051
            and np.linalg.norm(p[place - 124 : place + 1] - p[place], axis=1).max() < 0.005
        ):
            raise ValueError("Regrasp or stable placement not present in replay")
        if job.goal in {"weighed_citrus", "weighed_rolls"} and i % 2 == 0:
            if row.get("mass_g") != round(row["support_n"] * 1000 / 9.81, 1):
                raise ValueError("Scale reading missing or inconsistent with measured support")
        last[name] = place
    return rows
