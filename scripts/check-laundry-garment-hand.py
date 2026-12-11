#!/usr/bin/env python3
"""Native sewn-garment handling inside the full furnished laundry; no episodes."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np
from PIL import Image

from roboscenario.garment_ramped_grip import RampedGarmentHemGrip
from roboscenario.laundry_sewn_garment import compose_laundry_garment
from roboscenario.sewn_garment import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--standalone", type=Path, required=True)
    args = parser.parse_args()
    qualification = json.loads((args.standalone / "qualification.json").read_text())
    assert qualification["passed"] and qualification["handling_checked_every_native_step"]
    assert qualification["peak_native_step_edge_strain"] < 0.05
    assert mujoco.__version__ == "4.1.0"
    source = ROOT / "src/roboscenario"
    for name, expected in qualification["source_sha256"].items():
        assert hashlib.sha256((source / name).read_bytes()).hexdigest() == expected
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "sources").mkdir()
    hashes = {}
    for name in (
        "laundry_sewn_garment.py",
        "sewn_garment.py",
        "garment_grip.py",
        "garment_ramped_grip.py",
        "laundry_current.py",
        "laundry_cloth.py",
    ):
        hashes[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        shutil.copy2(source / name, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    xml, parent, mesh, provenance = compose_laundry_garment()
    root = ET.fromstring(xml)
    # Explicit new room integration profile. All original fixture fields remain
    # intact; the global timestep follows the separately qualified material.
    root.find("option").set("timestep", str(qualification["native_timestep_s"]))
    xml = ET.tostring(root, encoding="unicode")
    (args.output / "model.xml").write_text(xml + "\n")
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    assert mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_FLEX, "cotton_tee") == 0
    assert m.flex_vertnum[0] == len(mesh["vertices_m"])
    edge_groups = []
    for flex in range(m.nflex):
        edge_start = int(m.flex_edgeadr[flex])
        edge_count = int(m.flex_edgenum[flex])
        local = m.flex_edge[edge_start : edge_start + edge_count].copy()
        if local.max() < int(m.flex_vertnum[flex]):
            local += int(m.flex_vertadr[flex])
        edge_groups.append(local)
    edges = np.concatenate(edge_groups)
    p = d.flexvert_xpos
    rest = np.linalg.norm(p[edges[:, 0]] - p[edges[:, 1]], axis=1)
    floor = m.geom("room_floor").id
    count = int(m.flex_vertnum[0])
    dt = m.opt.timestep
    peak = 0.0
    grip = None
    rows = []
    started = time.monotonic()

    def metrics(phase):
        points = d.flexvert_xpos[:count]
        contacts = sum(floor in c.geom and 0 in c.flex and c.dist <= 0 for c in d.contact)
        return dict(
            phase=phase,
            time_s=float(d.time),
            lowest_point_m=float(points[:, 2].min()),
            highest_point_m=float(points[:, 2].max()),
            garment_floor_contacts=int(contacts),
            peak_all_textile_edge_strain=peak,
            native_warnings=d.warning.number.tolist(),
            manual_peak_force_n=grip.peak_force_n if grip else 0,
            elapsed_wall_s=time.monotonic() - started,
        )

    def sample(phase):
        row = metrics(phase)
        rows.append(row)
        (args.output / "progress.json").write_text(json.dumps(dict(rows=rows), indent=2) + "\n")
        np.savez(
            args.output / "last-native-state.npz",
            qpos=d.qpos,
            qvel=d.qvel,
            positions_m=d.flexvert_xpos,
        )
        print(json.dumps(row), flush=True)
        return row

    def step():
        nonlocal peak
        if grip:
            grip.before_step()
        mujoco.mj_step(m, d)
        points = d.flexvert_xpos
        lengths = np.linalg.norm(points[edges[:, 0]] - points[edges[:, 1]], axis=1)
        peak = max(peak, float(abs(lengths / rest - 1).max()))
        if (
            peak >= 0.05
            or d.warning.number.any()
            or not np.isfinite(d.qpos).all()
            or points[:, 2].min() <= -0.004
        ):
            failure = sample("native-step-failure")
            (args.output / "failure.json").write_text(
                json.dumps(dict(passed=False, metrics=failure, recording=False), indent=2) + "\n"
            )
            raise AssertionError("Furnished laundry native textile guard failed")

    with mujoco.Renderer(m, width=960, height=600) as renderer:

        def render(label):
            renderer.update_scene(d, camera="overview")
            Image.fromarray(renderer.render()).save(args.output / (label + "-room.png"))
            camera = mujoco.MjvCamera()
            camera.lookat[:] = d.flexvert_xpos[:count].mean(0)
            camera.azimuth, camera.elevation, camera.distance = 135, -40, 1.2
            renderer.update_scene(d, camera=camera)
            Image.fromarray(renderer.render()).save(args.output / (label + "-garment.png"))

        try:
            for tick in range(round(0.5 / dt)):
                step()
                if (tick + 1) % round(0.1 / dt) == 0:
                    sample("settling")
            render("settled")
            grip = RampedGarmentHemGrip(m, d, mesh)
            begin = grip.target.copy()
            steps = round(4.3 / dt)
            for tick in range(steps):
                grip.target = begin + np.array([0, 0, 1.05]) * (tick + 1) / steps
                step()
                if (tick + 1) % round(0.25 / dt) == 0:
                    sample("lifting")
            for _ in range(round(0.3 / dt)):
                step()
            mujoco.mj_forward(m, d)
            held = sample("unsupported-hold")
            assert held["lowest_point_m"] > 0.01 and held["garment_floor_contacts"] == 0
            render("held")
            grip.release()
            assert not d.xfrc_applied.any() and not d.qfrc_applied.any()
            for tick in range(round(1.2 / dt)):
                step()
                if (tick + 1) % round(0.2 / dt) == 0:
                    sample("release-settling")
            mujoco.mj_forward(m, d)
            final = sample("released")
            assert final["garment_floor_contacts"] > 0
            assert final["highest_point_m"] < held["highest_point_m"] - 0.2
            render("released")
            assert hashes == {
                name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in hashes
            }
            result = dict(
                passed=True,
                source_sha256=hashes,
                source_room_sha256=parent.lock()["scene_sha256"],
                native_model_sha256=hashlib.sha256(xml.encode()).hexdigest(),
                native_timestep_s=float(dt),
                peak_native_step_edge_strain=peak,
                rows=rows,
                manual_hem_force_limit_n=3,
                native_handling_checked_every_step=True,
                new_world_pins=0,
                native_pose_edits=False,
                existing_assets_replaced=False,
                scope="One initial floor placement, manual hem lift, unsupported hold and gravity release in the full furnished laundry. Does not qualify furniture operation under this new timestep, transfers, washer contents, wet cloth or robot grasping.",
                furniture_operations_qualified=False,
                robot_grasp_qualified=False,
                current_room_promoted=False,
                recording=False,
                generated_episodes=0,
            )
            (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        finally:
            if grip:
                grip.release()


if __name__ == "__main__":
    main()
