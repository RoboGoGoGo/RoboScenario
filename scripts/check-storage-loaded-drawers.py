"""Check native load support and transport in full-source candidate drawers.

Diagnostic metrics only; authored reset placements, no forces on loose contents,
no recording, no robot manipulation qualification.
"""

import argparse
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np

from roboscenario.storage_mechanism import standalone


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--room", action="store_true", help="Test the full larger living room")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    xml, fixtures = standalone(
        "painted_wooden_cabinet", folder=args.asset, contact_clearance=0.0015
    )
    prefix = "storage"
    if args.room:
        from roboscenario.storage_scene import LAYOUT, NAME, resolve_room

        scene = resolve_room(toys="scanned", source_pillows=True, layout=LAYOUT)
        xml, fixtures, prefix = scene.xml, scene.provenance["storage_fixtures"], NAME
    root = ET.fromstring(xml)
    for side, x in (("left", -0.28), ("right", 0.27)):
        position = f"-3 {-1.5 + x} 1.01" if args.room else f"{x} 0 1.01"
        body = ET.SubElement(root.find("worldbody"), "body", name="load-" + side, pos=position)
        ET.SubElement(body, "freejoint", name="load-" + side + "_free")
        ET.SubElement(
            body,
            "geom",
            name="load-" + side,
            type="box",
            size=".015 .015 .015",
            mass=".08",
            rgba=".8 .2 .1 1",
            friction=".65 .01 .001",
        )
    xml = ET.tostring(root, encoding="unicode")
    (args.output / "model.xml").write_text(xml)
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    joints = [model.joint(f["joint"]) for f in fixtures if f.get("joint")]
    qids = np.array([int(j.qposadr[0]) for j in joints])
    dofs = np.array([int(j.dofadr[0]) for j in joints])
    slides = np.array([int(j.type[0]) == mujoco.mjtJoint.mjJNT_SLIDE for j in joints])
    targets = np.zeros(len(joints))
    maximum_penetration = 0.0
    deepest_contact = None
    cabinet_bodies = {model.body(prefix).id, *(model.body(f["body"]).id for f in fixtures)}

    def run(steps, goal=None):
        nonlocal maximum_penetration, deepest_contact
        for _ in range(steps):
            if goal is not None:
                targets[:] += np.clip(
                    goal - targets,
                    -np.where(slides, 0.08, 0.6) * model.opt.timestep,
                    np.where(slides, 0.08, 0.6) * model.opt.timestep,
                )
            data.qfrc_applied[dofs] = np.clip(
                np.where(slides, 800.0, 40.0) * (targets - data.qpos[qids])
                - np.where(slides, 50.0, 8.0) * data.qvel[dofs],
                -np.where(slides, 40.0, 8.0),
                np.where(slides, 40.0, 8.0),
            )
            mujoco.mj_step(model, data)
            for c in data.contact:
                if (
                    any(int(model.geom_bodyid[g]) in cabinet_bodies for g in c.geom)
                    and -c.dist > maximum_penetration
                ):
                    maximum_penetration = float(-c.dist)
                    deepest_contact = dict(
                        time_s=float(data.time), geoms=[model.geom(int(g)).name for g in c.geom]
                    )
            assert np.isfinite(data.qpos).all() and not any(w.number for w in data.warning)
            assert not data.xfrc_applied.any()

    def supported(side):
        load = model.body("load-" + side).id
        drawer = model.body(prefix + "-drawer-" + side).id
        forces = np.empty(6)
        total = 0.0
        for i, c in enumerate(data.contact):
            a, b = map(int, model.geom_bodyid[c.geom])
            if {a, b} == {load, drawer}:
                mujoco.mj_contactForce(model, data, i, forces)
                total += forces[0] * c.frame[2] * (-1 if a == load else 1)
        return float(total)

    results = []
    try:
        run(2500)
        for side in ("left", "right"):
            index = next(
                i for i, j in enumerate(joints) if j.name == prefix + "-drawer-" + side + "_joint"
            )
            load = model.body("load-" + side).id
            start = data.xipos[load].copy()
            initial_support = supported(side)
            goal = targets.copy()
            goal[index] = 0.27
            run(5000, goal)
            end = data.xipos[load].copy()
            open_support = supported(side)
            opening = float(data.qpos[qids[index]])
            goal[index] = 0.0
            run(5000, goal)
            returned = data.xipos[load].copy()
            final_support = supported(side)
            results.append(
                dict(
                    side=side,
                    start_m=start.tolist(),
                    opened_m=end.tolist(),
                    returned_m=returned.tolist(),
                    support_force_N=[initial_support, open_support, final_support],
                    opening_m=opening,
                    closed_m=float(data.qpos[qids[index]]),
                    passed=bool(
                        all(v > 0.5 for v in (initial_support, open_support, final_support))
                        and opening > 0.25
                        and (end[0] - start[0] if args.room else start[1] - end[1]) > 0.23
                        and np.linalg.norm(returned[:2] - start[:2]) < 0.03
                        and max(abs(end[2] - start[2]), abs(returned[2] - start[2])) < 0.01
                    ),
                )
            )
    finally:
        data.qfrc_applied[:] = 0
    result = dict(
        passed=all(v["passed"] for v in results) and maximum_penetration < 0.003,
        drawers=results,
        maximum_native_penetration_m=maximum_penetration,
        deepest_contact=deepest_contact,
        commanded_drawer_speed_limit_m_per_s=0.08,
        native_version=mujoco.__version__,
        native_timestep_s=model.opt.timestep,
        furnished_room=args.room,
        native_model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
        recording=False,
        loose_object_force_assistance=False,
        robot_manipulation_qualified=False,
    )
    (args.output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
