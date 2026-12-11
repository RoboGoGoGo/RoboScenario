"""Check native concave pillow contacts, source identity and independent state copies.

Static geometric references and native actuator-free drop diagnostics are not
robot episodes. This does not qualify textile deformation or robot grasping.
"""

import argparse
import copy
import ctypes
import gc
import hashlib
import json
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np

from roboscenario.mesh_sdf_plugin import load_mesh_sdf_plugin
from roboscenario.pillow_room_detail import PILLOWS, import_pillow_sdf_assets


def make_model(folder):
    root = ET.fromstring("""<mujoco>
      <option timestep=".002"/><asset/><worldbody>
        <geom name="floor" type="plane" size="3 3 .1"/>
        <body name="sofa-cushion-sage" pos="-.5 0 .1"><freejoint/>
          <inertial mass=".3" pos="0 0 0" diaginertia=".01 .01 .01"/></body>
        <body name="sofa-cushion-clay" pos=".5 0 .1"><freejoint/>
          <inertial mass=".3" pos="0 0 0" diaginertia=".01 .01 .01"/></body>
        <body name="probe" mocap="true" pos="0 0 2">
          <geom name="probe" type="sphere" size=".001"/></body>
      </worldbody></mujoco>""")
    import_pillow_sdf_assets(root, asset_root=folder)
    return mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))


def query_function():
    library = load_mesh_sdf_plugin()
    function = library.roboscenario_mesh_sdf_distances
    function.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        np.ctypeslib.ndpointer(dtype=np.float64, flags="C_CONTIGUOUS"),
        np.ctypeslib.ndpointer(dtype=np.float64, flags="C_CONTIGUOUS"),
    ]
    function.restype = ctypes.c_int
    return function


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--assets", type=Path, default=Path("runs/asset-candidates/room-pillows-sdf-v3")
    )
    parser.add_argument("--output", type=Path, default=Path("runs/pillow-exact-sdf-contact-v1"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    model = make_model(args.assets)
    model_mesh = model.mesh_vert.copy()
    model_inertia = model.body_inertia.copy()
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    query = query_function()

    def distances(geom, points):
        points = np.ascontiguousarray(points, dtype=np.float64)
        output = np.zeros(len(points))
        initial = data.qpos.copy(), data.qvel.copy(), data.time
        assert query(model._address, data._address, geom, len(points), points, output)
        assert np.isfinite(output).all()
        np.testing.assert_array_equal(data.qpos, initial[0])
        np.testing.assert_array_equal(data.qvel, initial[1])
        assert data.time == initial[2]
        return output

    assets = []
    manifests = {}
    probe = model.geom("probe").id
    for body_name, slug in PILLOWS:
        folder = args.assets / slug
        manifests[slug] = hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
        manifest = json.loads((folder / "manifest.json").read_text())
        body = model.body(body_name).id
        geom = next(
            i
            for i in range(model.ngeom)
            if model.geom_bodyid[i] == body and model.geom_type[i] == mujoco.mjtGeom.mjGEOM_SDF
        )
        visual = next(
            i
            for i in range(model.ngeom)
            if model.geom_bodyid[i] == body and model.geom_type[i] == mujoco.mjtGeom.mjGEOM_MESH
        )
        assert model.mesh_facenum[model.geom_dataid[visual]] == manifest["visual_triangles"]
        assert abs(model.body_mass[body] - 0.3) < 1e-12
        with np.load(folder / "contact-reference.npz", allow_pickle=False) as reference:
            source_distance = distances(geom, reference["source_points"])
            physical_distance = distances(geom, reference["physical_points"])
            native_distance = distances(geom, reference["probe_points"])
            expected = reference["expected_signed_distance_m"]
            distance_error = float(abs(native_distance - expected).max())
            evidence = dict(
                asset=slug,
                visual_triangles=manifest["visual_triangles"],
                sampled_source_max_contact_overreach_m=float(max(0, -source_distance.min())),
                sampled_source_max_missing_distance_m=float(max(0, source_distance.max())),
                maximum_native_boundary_distance_m=float(abs(physical_distance).max()),
                maximum_native_signed_distance_error_m=distance_error,
                signed_distance_samples=len(native_distance),
                gap_convex_hull_depth_m=float(reference["gap_convex_hull_depth_m"]),
                recording=False,
            )
            print(json.dumps(dict(stage="geometry", **evidence)), flush=True)
            assert evidence["sampled_source_max_contact_overreach_m"] <= 0.005
            assert evidence["sampled_source_max_missing_distance_m"] < 0.001
            assert evidence["maximum_native_boundary_distance_m"] < 1e-6
            assert distance_error < 1e-6, evidence
            for role, expected_contact in (("gap_center", False), ("contact_center", True)):
                data.mocap_pos[0] = (
                    data.xpos[body] + data.xmat[body].reshape(3, 3) @ reference[role]
                )
                mujoco.mj_forward(model, data)
                contacts = [i for i, c in enumerate(data.contact) if set(c.geom) == {geom, probe}]
                assert bool(contacts) == expected_contact, (role, contacts)
                force = 0.0
                for index in contacts:
                    contact_force = np.zeros(6)
                    mujoco.mj_contactForce(model, data, index, contact_force)
                    force += max(0, float(contact_force[0]))
                if expected_contact:
                    assert force > 0.01, force
                evidence[role + "_contacts"] = len(contacts)
                evidence[role + "_normal_force_N"] = force
            before_copy = distances(geom, reference["probe_points"])
            copied = copy.copy(data)
            del data
            gc.collect()
            data = copied
            np.testing.assert_array_equal(before_copy, distances(geom, reference["probe_points"]))
        assets.append(evidence)
    data.mocap_pos[0] = [0, 0, 2]
    mujoco.mj_forward(model, data)
    floor_started = time.monotonic()
    for _ in range(1000):
        mujoco.mj_step(model, data)
        assert np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all()
        assert not any(w.number for w in data.warning)
        assert not data.xfrc_applied.any() and not data.qfrc_applied.any()
    for body_name, _ in PILLOWS:
        body = model.body(body_name).id
        contacts = [c for c in data.contact if (model.geom_bodyid[c.geom] == body).any()]
        assert contacts and data.xipos[body, 2] > 0.1
    np.testing.assert_array_equal(model.mesh_vert, model_mesh)
    np.testing.assert_array_equal(model.body_inertia, model_inertia)
    receipt = dict(
        passed=True,
        mujoco=mujoco.__version__,
        assets=assets,
        asset_manifest_sha256=manifests,
        independent_native_data_copy=True,
        native_model_arrays_unchanged=True,
        native_plugin_build_sha256=hashlib.sha256(
            (
                Path(__file__).resolve().parents[1]
                / "runs/sdf-plugin"
                / ("mujoco-" + mujoco.__version__ + "-exact-v1")
                / "build.json"
            ).read_bytes()
        ).hexdigest(),
        diagnostic_source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        floor_native_seconds=2.0,
        floor_wall_seconds=time.monotonic() - floor_started,
        wall_seconds=time.monotonic() - started,
        scope="Rigid source pillow SDF geometry, concavity contacts, state copying and floor support; no room interaction, fabric or robot grasp qualification.",
        recording=False,
    )
    (args.output / "qualification.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
