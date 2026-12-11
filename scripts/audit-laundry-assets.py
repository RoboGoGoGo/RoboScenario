"""Isolated native interaction checks for every laundry asset and articulation."""

import argparse
import hashlib
import json
from pathlib import Path

from roboscenario.generate import write_json
from roboscenario.laundry import LaundryRoom, audit_seed
from roboscenario.laundry_assets import FIXTURES, STOCK
from roboscenario.laundry_detail import model_xml
from roboscenario.laundry_model import SEEDS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    receipt = {
        "model_sha256": hashlib.sha256(model_xml().encode()).hexdigest(),
        "scope": "Independent manual-force interactions restored to each seeded reset. No robot or cloth score.",
        "items": [],
        "fixtures": [],
        "sequences": [],
    }
    room = LaundryRoom(SEEDS[0])
    try:
        for seed in SEEDS:
            for row in STOCK:
                trials = []
                for action in ("place", "place-nudged", "drop"):
                    room.reset(seed)
                    name = row[0]
                    body = room.hands.bodies[name]
                    before = room.data.xipos[body].copy()
                    initially_supported = room.hands._supported(body)
                    gated = room.hands.gate(name)
                    gate_blocked = None
                    if gated:
                        room.hands.select(name)
                        try:
                            room.hands.pick()
                        except ValueError:
                            gate_blocked = True
                        else:
                            gate_blocked = False
                        if gated == "washer":
                            room.go_door(True)
                        else:
                            room.move_fixture("storage", True)
                    room.hands.select(name)
                    failure = None
                    try:
                        room.hands.pick()
                        moved = float(room.np.linalg.norm(room.data.xipos[body] - before))
                        held = room.hands.held == name
                        if action == "place-nudged":
                            room.hands.nudge(0.4, 0)
                        room.hands.release(place=action.startswith("place"))
                    except ValueError as error:
                        moved = 0.0
                        held = False
                        failure = str(error)
                    supported = room.hands._supported(body)
                    passed = bool(
                        initially_supported
                        and held
                        and moved > 0.02
                        and supported
                        and room.hands.held is None
                        and failure is None
                        and gate_blocked is not False
                    )
                    trials.append(
                        {
                            "action": action,
                            "initially_supported": initially_supported,
                            "held": held,
                            "displacement_m": moved,
                            "settled": supported,
                            "gate_blocked": gate_blocked,
                            "error": failure,
                            "passed": passed,
                        }
                    )
                receipt["items"].append({"seed": seed, "id": row[0], "trials": trials})
                write_json(args.output / "summary.json", receipt)
            for spec in FIXTURES:
                if not spec[3]:
                    continue
                room.reset(seed)
                joint = spec[3]
                if joint == "washer":
                    room.go_door(True)
                    opened = room.opening
                    room.go_door(False)
                    closed = room.opening
                else:
                    room.move_fixture(joint, True)
                    opened = float(
                        room.data.qpos[int(room.model.joint(joint + "_hinge").qposadr[0])]
                    )
                    room.move_fixture(joint, False)
                    closed = float(
                        room.data.qpos[int(room.model.joint(joint + "_hinge").qposadr[0])]
                    )
                slide = joint.startswith("drawer")
                passed = opened > (0.35 if slide else 95 if joint == "washer" else 1.2) and abs(
                    closed
                ) < (0.015 if slide else 3 if joint == "washer" else 0.06)
                receipt["fixtures"].append(
                    {
                        "seed": seed,
                        "id": spec[0],
                        "opened": opened,
                        "closed": closed,
                        "units": "m" if slide else "deg" if joint == "washer" else "rad",
                        "passed": passed,
                    }
                )
            receipt["sequences"].append(audit_seed(seed))
        receipt["passed"] = all(t["passed"] for r in receipt["items"] for t in r["trials"]) and all(
            r["passed"] for r in receipt["fixtures"] + receipt["sequences"]
        )
        write_json(args.output / "summary.json", receipt)
        print(
            json.dumps(
                {
                    "passed": receipt["passed"],
                    "items": len(receipt["items"]),
                    "fixtures": len(receipt["fixtures"]),
                }
            )
        )
    finally:
        room.close()
    return int(not receipt["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
