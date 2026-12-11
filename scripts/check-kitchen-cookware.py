"""Export original vessel assets and verify open-cavity physics natively."""

import argparse
from dataclasses import asdict
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_cookware import (
    PRESETS,
    native_vessel_files,
    vessel_scene,
    workshop_series,
)


def check(spec, xml, files, offset):
    m = mujoco.MjModel.from_xml_string(xml, files)
    d = mujoco.MjData(m)
    joint = m.joint("payload_free").id
    d.qpos[m.jnt_qposadr[joint]] = offset
    for _ in range(2400):
        mujoco.mj_step(m, d)
    body, payload = m.body(spec.name).id, m.body("payload").id
    into_local = d.xmat[body].reshape(3, 3).T
    center = into_local @ (d.xpos[payload] - d.xpos[body])
    taper = (spec.rim_radius_m - spec.foot_radius_m) / (spec.height_m - spec.wall_m)
    radius = spec.foot_radius_m - spec.wall_m + taper * max(0.0, center[2] - spec.wall_m)
    cavity_gap = float(radius - np.linalg.norm(center[:2]) - 0.007 * np.hypot(taper, 1))
    physics_contact = any({int(m.geom_bodyid[item.geom1]), int(m.geom_bodyid[item.geom2])} == {body, payload}
                          for item in d.contact[:d.ncon])
    vessel_start = m.jnt_dofadr[m.joint(spec.name + "_free").id]
    payload_start = m.jnt_dofadr[joint]
    def surface_speed(start, extent):
        velocity = d.qvel[start:start + 6]
        return float(np.linalg.norm(velocity[:3]) + extent * np.linalg.norm(velocity[3:]))
    speed = max(surface_speed(vessel_start, max(spec.rim_radius_m, spec.height_m)),
                surface_speed(payload_start, 0.007))
    key = {"payload_local_m": center.tolist(), "vessel_mass_kg": float(m.body_mass[body]),
           "upright": bool(into_local[2, 2] > 0.995), "contact_inside": physics_contact,
           "within_cavity": bool(cavity_gap >= -0.00025 and
                                 spec.wall_m < center[2] < spec.height_m - 0.006),
           "cavity_envelope_gap_m": cavity_gap,
           "settled": speed < 0.012, "max_surface_speed_m_per_s": speed, "seeded_offset_m": offset}
    key["passed"] = all(key[name] for name in ("upright", "contact_inside", "within_cavity", "settled"))
    return key, m, d


def preview(model, data, path):
    from PIL import Image

    camera = mujoco.MjvCamera()
    camera.lookat[:] = [0.018, 0.0, 0.045]
    camera.distance, camera.azimuth, camera.elevation = 0.30, 113, -30
    option = mujoco.MjvOption()
    option.geomgroup[3] = 0
    model.vis.global_.offwidth, model.vis.global_.offheight = 640, 540
    with mujoco.Renderer(model, height=540, width=640) as renderer:
        renderer.update_scene(data, camera=camera, scene_option=option)
        with path.open("xb") as stream:
            Image.fromarray(renderer.render()).save(stream, format="PNG")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--preview", action="store_true")
    p.add_argument("--workshop", type=int, metavar="COUNT", help="Additional instances per vessel family")
    args = p.parse_args()
    designs = (*PRESETS, *workshop_series(args.workshop)) if args.workshop is not None else PRESETS
    args.output.mkdir(parents=True, exist_ok=False)
    rows = []
    for spec in designs:
        folder = args.output / spec.name
        folder.mkdir()
        xml, payload = vessel_scene(spec)
        (folder / "vessel.xml").write_text(xml + "\n")
        (folder / "vessel.obj").write_bytes(payload["vessel.obj"])
        native = folder / "native"
        native.mkdir()
        for name, content in native_vessel_files(spec).items():
            (native / name).write_bytes(content)
        (folder / "README.txt").write_text("Original RoboScenario procedural vessel. Geometry units are meters.\n")
        cases = []
        for offset in (0.0, 0.32 * (spec.foot_radius_m - spec.wall_m)):
            result, model, data = check(spec, xml, payload, offset)
            cases.append(result)
            if args.preview and offset == 0.0:
                preview(model, data, folder / "native.png")
        row = {"design": asdict(spec), "approx_capacity_ml": spec.capacity_ml, "physical_checks": cases,
               "mesh_sha256": file_hash(folder / "vessel.obj"), "physics_sha256": file_hash(folder / "vessel.xml"),
               "native_object_sha256": file_hash(native / "model.xml")}
        write_json(folder / "asset-receipt.json", row)
        print(spec.name, all(result["passed"] for result in cases), flush=True)
        rows.append(row)
    accepted = sum(all(case["passed"] for case in row["physical_checks"]) for row in rows)
    write_json(args.output / "summary.json", {"scope": "Original meshes and exercise of open-cavity contact",
               "authored_assets": len(rows), "accepted_assets": accepted, "results": rows})
    return int(accepted != len(rows))


if __name__ == "__main__":
    raise SystemExit(main())
