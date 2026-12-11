"""Export and qualify original countertop storage assets in MuJoCo."""

import argparse
from dataclasses import asdict
from math import pi
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_breadboxes import breadbox_model, breadboxes


def qualify(design, offset):
    model = mujoco.MjModel.from_xml_string(breadbox_model(design, bench=True))
    data = mujoco.MjData(model)
    hinge = model.joint("lid_hinge").qposadr[0]
    payload_joint = model.joint("payload_free").qposadr[0]
    data.qpos[hinge] = .49 * pi
    data.qpos[payload_joint:payload_joint+2] = offset
    base = model.body(design.name).id
    lid = model.body("lid").id
    payload = model.body("payload").id
    initial = float(data.qpos[hinge])
    measurements = []
    inappropriate_penetration = 0.
    for requested in (initial, 0., initial):
        data.ctrl[0] = requested
        for _ in range(1250):
            mujoco.mj_step(model, data)
            for contact in data.contact[:data.ncon]:
                pair = {int(model.geom_bodyid[index]) for index in (contact.geom1, contact.geom2)}
                if pair == {lid, base} or pair == {lid, payload}:
                    inappropriate_penetration = max(inappropriate_penetration, -float(contact.dist))

        local = data.xpos[payload] - data.xpos[base]
        touches_floor = any(
            {int(c.geom1), int(c.geom2)} == {model.geom("bottom").id, model.geom("payload_contact").id}
            for c in data.contact[:data.ncon]
        )
        inside = (abs(local[0]) + .020 < design.width_m / 2 - design.wall_m
                  and abs(local[1]) + .020 < design.depth_m / 2 - design.wall_m
                  and local[2] + .020 < design.height_m)
        actual = float(data.qpos[hinge])
        measurements.append({"requested_rad": requested, "actual_rad": actual,
                             "payload_center_m": local.tolist(), "payload_inside": bool(inside),
                             "payload_supported": touches_floor,
                             "passed": bool(np.isfinite(data.qpos).all() and np.linalg.norm(data.qvel) < .02
                                            and abs(actual-requested) < .14 and inside and touches_floor)})
    return {"offset_m": offset, "states": measurements, "worst_lid_penetration_m": inappropriate_penetration,
            "passed": inappropriate_penetration <= .001 and all(x["passed"] for x in measurements)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    results = []
    for box in breadboxes():
        model = args.output / f"{box.name}.xml"
        model.write_text(breadbox_model(box) + "\n")
        compiled = mujoco.MjModel.from_xml_path(str(model))
        if compiled.nu or compiled.njnt != 1:
            raise ValueError("The asset must have a physical hinge without a commanded actuator")
        offsets = ((0., 0.), (.28*box.width_m, -.25*box.depth_m))
        checks = [qualify(box, offset) for offset in offsets]
        result = {"design": asdict(box), "xml_sha256": file_hash(model), "checks": checks,
                  "passed": all(row["passed"] for row in checks)}
        results.append(result)
        print(box.name, result["passed"], flush=True)
    write_json(args.output / "summary.json", {
        "scope": "Original mechanism assets. Test-bench actuator, no kitchen robot trial.",
        "accepted_assets": sum(row["passed"] for row in results), "authored_assets": len(results),
        "test_sequences": sum(len(row["checks"]) for row in results), "assets": results,
    })
    return int(not all(row["passed"] for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
