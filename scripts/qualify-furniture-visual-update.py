"""Transfer physics evidence only when a visual update preserves native physics."""

import argparse
import copy
import hashlib
import json
from pathlib import Path

import mujoco
import numpy as np

from roboscenario import furniture_room as room_module


def compare(a, b):
    full = [
        "body_mass",
        "body_inertia",
        "body_ipos",
        "body_iquat",
        "body_pos",
        "body_quat",
        "body_parentid",
        "jnt_type",
        "jnt_range",
        "jnt_axis",
        "jnt_pos",
        "dof_damping",
        "dof_frictionloss",
        "dof_armature",
    ]
    for name in full:
        assert np.array_equal(getattr(a, name), getattr(b, name)), name
    mask_a = np.flatnonzero(a.geom_contype | a.geom_conaffinity)
    mask_b = np.flatnonzero(b.geom_contype | b.geom_conaffinity)
    assert np.array_equal(mask_a, mask_b)
    arrays = [
        "geom_type",
        "geom_bodyid",
        "geom_size",
        "geom_pos",
        "geom_quat",
        "geom_friction",
        "geom_solref",
        "geom_solimp",
        "geom_contype",
        "geom_conaffinity",
        "geom_condim",
        "geom_margin",
        "geom_gap",
        "geom_priority",
    ]
    for name in arrays:
        assert np.array_equal(getattr(a, name)[mask_a], getattr(b, name)[mask_b]), name
    meshes = 0
    for ga, gb in zip(mask_a, mask_b):
        if a.geom_type[ga] != mujoco.mjtGeom.mjGEOM_MESH:
            continue
        ma, mb = int(a.geom_dataid[ga]), int(b.geom_dataid[gb])
        for table, adr, num in [
            ("mesh_vert", "mesh_vertadr", "mesh_vertnum"),
            ("mesh_face", "mesh_faceadr", "mesh_facenum"),
        ]:
            aa, ab = getattr(a, adr)[ma], getattr(b, adr)[mb]
            na, nb = getattr(a, num)[ma], getattr(b, num)[mb]
            assert na == nb and np.array_equal(
                getattr(a, table)[aa : aa + na], getattr(b, table)[ab : ab + nb]
            ), (ga, table)
        meshes += 1
    assert a.opt.timestep == b.opt.timestep and a.opt.integrator == b.opt.integrator
    assert np.array_equal(a.opt.gravity, b.opt.gravity)
    return dict(
        full_model_arrays=len(full),
        physical_geom_arrays=len(arrays),
        physical_geoms=len(mask_a),
        physical_mesh_instances=meshes,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    base_config = room_module.read_release(args.baseline)
    config = room_module.read_release(args.candidate)
    base_path = room_module.ROOT / base_config["qualification"] / "qualification.json"
    baseline = json.loads(base_path.read_text())
    assert (
        baseline["passed"]
        and baseline["release_sha256"] == hashlib.sha256(args.baseline.read_bytes()).hexdigest()
    )
    assert baseline["implementation_sha256"] == {
        name: hashlib.sha256(Path(room_module.__file__).with_name(name).read_bytes()).hexdigest()
        for name in room_module.IMPLEMENTATION
    }
    a = room_module.Bedroom(5101, release=args.baseline)
    b = room_module.Bedroom(5101, release=args.candidate)
    try:
        comparisons = compare(a.model, b.model)
        states = []
        for seed in (5101, 5113, 5129):
            a.reset(seed)
            b.reset(seed)
            assert np.array_equal(a.data.qpos, b.data.qpos) and np.array_equal(
                a.data.qvel, b.data.qvel
            )
            mujoco.mj_step(a.model, a.data, nstep=1000)
            mujoco.mj_step(b.model, b.data, nstep=1000)
            assert np.array_equal(a.data.qpos, b.data.qpos) and np.array_equal(
                a.data.qvel, b.data.qvel
            ), seed
            assert not a.data.warning.number.any() and not b.data.warning.number.any()
            states.append(dict(seed=seed, native_steps=1000, bit_exact_state=True))
        result = copy.deepcopy(baseline)
        result.update(
            release_sha256=hashlib.sha256(args.candidate.read_bytes()).hexdigest(),
            model_sha256=b.identity,
            scene_identity=b.scene_identity,
            asset_manifests_sha256={
                entry["folder"]: hashlib.sha256(
                    (room_module.ROOT / entry["folder"] / "manifest.json").read_bytes()
                ).hexdigest()
                for entry in config["instances"]
            },
            validation_lineage=dict(
                type="visual update with identical native physics",
                baseline_release=str(args.baseline),
                baseline_qualification=str(base_path.relative_to(room_module.ROOT)),
                baseline_qualification_sha256=hashlib.sha256(base_path.read_bytes()).hexdigest(),
                storage_rows_inherited=True,
                payload_evidence_inherited=True,
                native_comparisons=comparisons,
                reset_step_parity=states,
                scope="Only visual mesh export/normals and source metadata changed. Native mass, joints, physical contacts and contact meshes are bit-identical. Previous storage/retrieval/load evidence remains attached to its exact baseline; reset/step parity was checked on the candidate.",
            ),
        )
        output = room_module.ROOT / config["qualification"]
        output.mkdir(parents=True, exist_ok=False)
        (output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        (output / "native-physics-parity.json").write_text(
            json.dumps(
                dict(passed=True, comparisons=comparisons, states=states, recording=False), indent=2
            )
            + "\n"
        )
        print(
            json.dumps(dict(passed=True, comparisons=comparisons, states=states, recording=False)),
            flush=True,
        )
    finally:
        a.close()
        b.close()


if __name__ == "__main__":
    main()
