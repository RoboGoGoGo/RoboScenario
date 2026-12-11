#!/usr/bin/env python3
"""Native current-room previews and independent portable-model field checks."""

import argparse
import json
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image

from roboscenario.laundry_latched_interactive import InteractiveLatchedLaundryRoom
from roboscenario.laundry_latched_scene import resolve_latched_room
from roboscenario.laundry_model import VIEWS
from roboscenario.scene_bundle import load_scene
from roboscenario.sewn_garment import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    scene = resolve_latched_room()
    room = InteractiveLatchedLaundryRoom(3101)
    preview = ROOT / "runs" / ("laundry-assets-preview-" + room.native_model_sha256[:16])
    preview.mkdir(exist_ok=False)
    try:
        before = room.data.qpos.copy(), room.data.qvel.copy(), float(room.data.time)
        for view in VIEWS:
            Image.fromarray(room.image(view)).save(preview / (view + ".png"))
        np.testing.assert_array_equal(room.data.qpos, before[0])
        np.testing.assert_array_equal(room.data.qvel, before[1])
        assert room.data.time == before[2]
        pack = ROOT / "runs/scene-packs/current-laundry-latches-v1"
        scene.export(pack)
        independent = load_scene(pack, expected_lock=scene.lock())
        model = mujoco.MjModel.from_xml_string(independent.xml)
        for field in (
            "body_mass",
            "body_inertia",
            "body_ipos",
            "body_iquat",
            "geom_type",
            "geom_pos",
            "geom_size",
            "jnt_range",
            "dof_armature",
            "dof_damping",
            "dof_frictionloss",
            "eq_type",
            "eq_obj1id",
            "eq_data",
            "eq_active0",
            "flex_elem",
            "flex_texcoord",
            "flex_radius",
        ):
            np.testing.assert_array_equal(
                getattr(model, field), getattr(room.model, field), err_msg=field
            )
        assert model.neq == room.model.neq
        result = dict(
            passed=True,
            scene_sha256=scene.lock()["scene_sha256"],
            native_model_sha256=room.native_model_sha256,
            previews=str(preview.relative_to(ROOT)),
            views=list(VIEWS),
            independent_portable_model_fields_exact=True,
            portable_scene_lock_exact=True,
            resources=len(scene.resources),
            portable_pack=str(pack.relative_to(ROOT)),
            cameras_do_not_step=True,
            recording=False,
            generated_episodes=0,
        )
        (preview / "summary.json").write_text(
            json.dumps(
                dict(model_sha256=room.native_model_sha256, views=list(VIEWS), recording=False),
                indent=2,
            )
            + "\n"
        )
        (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result), flush=True)
    finally:
        room.close()


if __name__ == "__main__":
    main()
