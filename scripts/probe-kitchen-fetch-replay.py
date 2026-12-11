"""Replay archived fetch controls and trace the physical object without policy access."""

import argparse
from pathlib import Path

import numpy as np
from robocasa.utils.object_utils import check_obj_any_counter_contact, check_obj_fixture_contact
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_tasks import register_tasks


def replay(path, steps=None):
    source = Episode(path)
    origin = source.images(0)
    adapter = make_environment(source.spec.config)
    try:
        for _ in range(8):
            start = adapter.reset(source.manifest["seed"])
            if np.array_equal(start.state, source.data["state"][0]) and all(
                np.array_equal(start.images[name], image) for name, image in origin.items()
            ):
                break
        else:
            raise RuntimeError("Archived fetch reset could not be matched from the public observation")
        native = adapter.env
        for camera in source.spec.config.cameras:
            sensor = native._observables[f"{camera}_image"]
            sensor.set_enabled(False)
            sensor.set_active(False)
        robot = native.robots[0]
        object_model = native.objects["obj"]
        arm = robot.part_controllers["right"]
        chassis = robot.part_controllers.get("base")
        gripper = robot.gripper["right"]
        important = gripper.important_geoms
        finger_groups = [important.get(name) for name in ("left_finger", "right_finger")]
        finger_geoms = set(gripper.contact_geoms)
        count = min(steps, source.steps) if steps is not None else source.steps
        trace = []
        for tick, action in enumerate(source.data["action"][:count]):
            native.step(action)
            if tick % 10 == 0 or tick + 1 == count:
                xyz = native.sim.data.body_xpos[native.obj_body_id["obj"]].copy()
                grasp = native._check_grasp(gripper, object_model)
                opposed_contact = (
                    native._check_grasp(finger_groups, object_model) if all(finger_groups) else None
                )
                model = native.sim.model
                contacts = []
                for item in native.sim.data.contact[:native.sim.data.ncon]:
                    names = [model.geom_id2name(geom) for geom in (item.geom1, item.geom2)]
                    if finger_geoms.intersection(names):
                        contacts.append(names)
                trace.append({"tick": tick + 1, "object_xyz_m": xyz.tolist(),
                              "tool_xyz_m": arm.ref_pos.tolist(), "grasped": bool(grasp),
                              "opposed_finger_contact": opposed_contact,
                              "base_xyz_m": chassis.get_base_pose()[0].tolist() if chassis else None,
                              "counter_contact": bool(check_obj_any_counter_contact(native, "obj")),
                              "target_contact": bool(check_obj_fixture_contact(native, "obj", native.prep_counter))
                              if hasattr(native, "prep_counter") else None,
                              "drawer_fraction": next(iter(native.drawer.get_door_state(native).values()))
                              if hasattr(native, "drawer") else None,
                              "gripper_command": float(action[10]), "gripper_contacts": contacts,
                              "handle_xyz_m": native.sim.data.get_site_xpos(
                                  object_model.naming_prefix + f"{native.mug_preset}_handle_grasp_center"
                              ).tolist() if hasattr(native, "mug_preset") else None})
        counter = native.counter if hasattr(native, "counter") else native.source_counter
        return {"archive_sha256": file_hash(path), "traced_ticks": len(trace),
                "native_success": bool(native._check_success()),
                "counter": counter.name, "counter_position_m": np.asarray(counter.pos).tolist(),
                "counter_extents_m": np.asarray(counter.get_ext_sites(relative=False)).tolist(),
                "target_extents_m": np.asarray(native.prep_counter.get_ext_sites(relative=False)).tolist()
                if hasattr(native, "prep_counter") else None,
                "object_model": Path(native.object_cfgs[0]["info"]["mjcf_path"]).parent.name, "trace": trace}
    finally:
        adapter.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--steps", type=int)
    args = p.parse_args()
    register_tasks()
    write_json(args.output, {"scope": "Privileged post-rollout diagnosis, not a policy observation",
                             **replay(args.archive, args.steps)})


if __name__ == "__main__":
    main()
