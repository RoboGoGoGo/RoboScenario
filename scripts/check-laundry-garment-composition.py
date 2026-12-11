#!/usr/bin/env python3
"""Check room/garment native fields before furnished-room handling tests."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.laundry_sewn_garment import compose_laundry_garment
from roboscenario.sewn_garment_scene import RUNTIME


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    assert mujoco.__version__ == "4.1.0"
    xml, scene, mesh, provenance = compose_laundry_garment()
    parent = mujoco.MjModel.from_xml_string(scene.xml)
    garment = mujoco.MjModel.from_xml_path(str(RUNTIME / "model.xml"))
    combined = mujoco.MjModel.from_xml_string(xml)
    checked = {}
    for kind, count, fields in (
        (
            "body",
            parent.nbody,
            (
                "body_mass",
                "body_pos",
                "body_quat",
                "body_ipos",
                "body_iquat",
                "body_inertia",
                "body_gravcomp",
            ),
        ),
        (
            "geom",
            parent.ngeom,
            (
                "geom_type",
                "geom_size",
                "geom_pos",
                "geom_quat",
                "geom_friction",
                "geom_solref",
                "geom_solimp",
                "geom_contype",
                "geom_conaffinity",
            ),
        ),
        ("joint", parent.njnt, ("jnt_type", "jnt_range", "jnt_pos", "jnt_axis", "jnt_stiffness")),
    ):
        checked[kind] = 0
        for index in range(count):
            name = getattr(parent, kind)(index).name
            if not name:
                continue
            target = getattr(combined, kind)(name).id
            for field in fields:
                np.testing.assert_array_equal(
                    getattr(parent, field)[index],
                    getattr(combined, field)[target],
                    err_msg=name + ":" + field,
                )
            if kind == "joint":
                a, b = int(parent.jnt_dofadr[index]), int(combined.jnt_dofadr[target])
                width = {0: 6, 1: 3, 2: 1, 3: 1}[int(parent.jnt_type[index])]
                for field in ("dof_armature", "dof_damping", "dof_frictionloss"):
                    np.testing.assert_array_equal(
                        getattr(parent, field)[a : a + width],
                        getattr(combined, field)[b : b + width],
                    )
            if kind == "body":
                width = int(parent.body_dofnum[index])
                assert width == int(combined.body_dofnum[target])
                a, b = int(parent.body_dofadr[index]), int(combined.body_dofadr[target])
                for field in ("dof_armature", "dof_damping", "dof_frictionloss"):
                    np.testing.assert_array_equal(
                        getattr(parent, field)[a : a + width],
                        getattr(combined, field)[b : b + width],
                    )
            checked[kind] += 1
    assert combined.nflex == parent.nflex + 1
    fid = mujoco.mj_name2id(combined, mujoco.mjtObj.mjOBJ_FLEX, "cotton_tee")
    first, count = int(combined.flex_vertadr[fid]), int(combined.flex_vertnum[fid])
    bodies = combined.flex_vertbodyid[first : first + count]
    np.testing.assert_allclose(combined.body_mass[bodies], mesh["vertex_mass_kg"], rtol=1e-13)
    assert (combined.body_dofnum[bodies] == 3).all()
    assert combined.flex_elemnum[fid] == garment.flex_elemnum[0] == 4124
    for field in ("radius", "friction", "solref", "solimp", "passive", "selfcollide"):
        values = getattr(combined, "flex_" + field)
        expected = getattr(garment, "flex_" + field)
        np.testing.assert_array_equal(values[fid], expected[0])
    assert parent.opt.timestep == combined.opt.timestep == garment.opt.timestep
    assert parent.opt.solver == combined.opt.solver == garment.opt.solver
    np.testing.assert_array_equal(combined.opt.gravity, parent.opt.gravity)
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    (args.output / "sources").mkdir()
    hashes = {}
    for name in ("laundry_sewn_garment.py", "sewn_garment.py", "sewn_garment_scene.py"):
        hashes[name] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        shutil.copy2(source / name, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    (args.output / "model.xml").write_text(xml + "\n")
    result = dict(
        passed=True,
        provenance=provenance,
        source_sha256=hashes,
        exact_parent_named_fields=checked,
        exact_parent_joint_dynamics=True,
        garment_nodes=count,
        garment_mass_kg=float(combined.body_mass[bodies].sum()),
        garment_native_contact_fields_unchanged=True,
        garment_world_pins=0,
        room_dynamics_qualified=False,
        room_handling_qualified=False,
        current_room_promoted=False,
        recording=False,
        generated_episodes=0,
    )
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
