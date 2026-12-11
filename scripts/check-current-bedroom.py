"""Native wardrobe/bedroom checks. Diagnostics only; no episodes or datasets."""

import hashlib
import json
from pathlib import Path

import mujoco
import numpy as np

from roboscenario import cad_room
from roboscenario import current_bedroom as bedroom
from roboscenario.cad_assembly import read_asset


def mass_properties(model):
    rows = []
    for folder in (cad_room.FOLDER, bedroom.WARDROBE):
        asset = read_asset(folder)
        for link in asset["links"]:
            body = model.body(link["name"])
            rotation = np.empty(9)
            mujoco.mju_quat2Mat(rotation, body.iquat)
            rotation = rotation.reshape(3, 3)
            inertia = rotation @ np.diag(body.inertia) @ rotation.T
            assert np.isclose(body.mass[0], link["mass_kg"], rtol=1e-12)
            assert np.allclose(body.ipos, link["center_of_mass_m"], atol=1e-12)
            assert np.allclose(inertia, link["inertia_kg_m2"], atol=1e-10)
            rows.append(dict(body=link["name"], mass_kg=float(body.mass[0])))
    return rows


def door_sweep(model, actual):
    """Native CCD plus conservative AABB separation, including the fixed carcass."""
    data = mujoco.MjData(model)
    data.qpos[:] = actual.qpos
    doors = ["wardrobe-left", "wardrobe-right"]
    ids = {model.body(name).id for name in doors}
    physical = [g for g in range(model.ngeom) if model.geom_contype[g] or model.geom_conaffinity[g]]
    moving = [g for g in physical if int(model.geom_bodyid[g]) in ids]
    checks = []
    cache = {}

    def bounds(g):
        if g in cache:
            return cache[g]
        rotation = data.geom_xmat[g].reshape(3, 3)
        if model.geom_type[g] == mujoco.mjtGeom.mjGEOM_BOX:
            half = abs(rotation) @ model.geom_size[g]
        elif model.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
            mesh = model.geom_dataid[g]
            start, count = model.mesh_vertadr[mesh], model.mesh_vertnum[mesh]
            points = model.mesh_vert[start : start + count] @ rotation.T + data.geom_xpos[g]
            cache[g] = points.min(0), points.max(0)
            return cache[g]
        else:
            half = np.full(3, model.geom_rbound[g])
        cache[g] = data.geom_xpos[g] - half, data.geom_xpos[g] + half
        return cache[g]

    poses = [(name, fraction) for name in doors for fraction in np.linspace(0, 1, 37)] + [
        ("both", 1)
    ]
    for name, fraction in poses:
        data.qpos[:] = actual.qpos
        for door in doors:
            joint = model.joint(door + "_joint")
            data.qpos[int(joint.qposadr[0])] = (
                joint.range[1] * fraction if name in (door, "both") else 0
            )
        mujoco.mj_forward(model, data)
        cache.clear()
        closest, pair, certificates = 0.02, None, 0
        for g in moving:
            low, high = bounds(g)
            for other in physical:
                if int(model.geom_bodyid[g]) == int(model.geom_bodyid[other]):
                    continue
                if (
                    np.linalg.norm(data.geom_xpos[g] - data.geom_xpos[other])
                    > model.geom_rbound[g] + model.geom_rbound[other] + 0.02
                ):
                    continue
                lo, hi = bounds(other)
                gap = float(np.max(np.maximum(low - hi, lo - high)))
                if gap >= -1e-8:
                    distance = max(0, gap)
                    certificates += 1
                else:
                    distance = float(mujoco.mj_geomDistance(model, data, g, other, 0.02, None))
                if distance < closest:
                    closest, pair = distance, [model.geom(g).name, model.geom(other).name]
        row = dict(
            door=name,
            fraction=float(fraction),
            separation_lower_bound_m=closest,
            nearest_pair=pair,
            separating_plane_certificates=certificates,
        )
        assert closest >= -0.001, row
        checks.append(row)
    return dict(
        passed=True,
        configurations=len(checks),
        checks=checks,
        scope="37 sampled poses per door plus both fully open; actual contact geometry against fixed carcass, other door and room. Conservative separating planes; native CCD for unresolved overlap. Independent diagnostic data; no live pose changes.",
    )


class MotionAudit:
    def __init__(self, room):
        self.room = room
        self.max_torque = 0.0
        self.max_penetration = 0.0
        self.steps = 0
        self.enabled = False
        self.doors = {room.model.body(name).id for name in ("wardrobe-left", "wardrobe-right")}
        self.dofs = [
            int(room.model.joint(name + "_joint").dofadr[0])
            for name in ("wardrobe-left", "wardrobe-right")
        ]

    def __getattr__(self, name):
        return getattr(mujoco, name)

    def mj_step(self, model, data, *args, **kwargs):
        mujoco.mj_step(model, data, *args, **kwargs)
        if self.enabled:
            self.steps += 1
            self.max_torque = max(self.max_torque, float(np.max(abs(data.qfrc_applied[self.dofs]))))
            for contact in data.contact:
                if any(int(model.geom_bodyid[g]) in self.doors for g in contact.geom):
                    self.max_penetration = max(self.max_penetration, -float(contact.dist))


def main():
    room = bedroom.Bedroom(5101)
    print(json.dumps(dict(stage="compiled", model_sha256=room.identity)), flush=True)
    rows = []
    try:
        properties = mass_properties(room.model)
        sweep = door_sweep(room.model, room.data)
        print(
            json.dumps(dict(stage="door sweep", configurations=sweep["configurations"])), flush=True
        )
        audit = MotionAudit(room)
        room.mj = audit
        for seed in (5101, 5113, 5129):
            room.reset(seed)
            assert all(p["supported"] for p in room.state()["assets"])
            for name in ("wardrobe-linen", "wardrobe-jumper"):
                room.hands.select(name)
                try:
                    room.hands.pick()
                except ValueError as error:
                    assert "Open" in str(error)
                else:
                    raise AssertionError("Closed wardrobe did not block retrieval")
            cycles = []
            for key, spec in room.fixtures.items():
                if not spec.get("joint"):
                    continue
                audit.enabled = key.startswith("wardrobe-")
                room.move_fixture(key, True)
                opened = room.fraction(key)
                assert opened > 0.90, (key, opened)
                assert all(p["supported"] for p in room.state()["assets"])
                room.move_fixture(key, False)
                closed = room.fraction(key)
                assert closed < 0.04, (key, closed)
                cycles.append(dict(fixture=key, opened=opened, closed=closed))
            audit.enabled = False
            room.move_fixture("wardrobe-left", True)
            retrieval = []
            for name in ("wardrobe-linen", "wardrobe-jumper"):
                room.hands.select(name)
                body = room.hands.bodies[name]
                start = room.data.xipos[body].copy()
                room.hands.pick()
                travel = float(start[1] - room.data.xipos[body, 1])
                assert room.hands.held == name and travel > 0.35
                room.hands.release(place=True)
                assert room.hands.held is None and room.hands._supported(body)
                retrieval.append(dict(asset=name, forward_travel_m=travel, placed_supported=True))
            room.move_fixture("wardrobe-left", False)
            assert all(p["supported"] for p in room.state()["assets"])
            assert np.isfinite(room.data.qpos).all() and np.isfinite(room.data.qvel).all()
            assert not room.data.warning.number.any(), room.data.warning.number
            assert not room.data.qfrc_applied.any() and not room.data.xfrc_applied.any()
            rows.append(
                dict(
                    seed=seed,
                    cycles=cycles,
                    retrieval=retrieval,
                    all_loose_assets_supported=True,
                    native_warnings=0,
                )
            )
            print(json.dumps(dict(stage="seed passed", seed=seed)), flush=True)
        assert audit.max_torque <= 12.000001
        assert audit.max_penetration < 0.003, audit.max_penetration
        result = dict(
            passed=True,
            model_sha256=room.identity,
            scene_identity=room.scene_identity,
            mujoco_version=mujoco.__version__,
            asset_manifests_sha256={
                folder.name: hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
                for folder in (cad_room.FOLDER, bedroom.WARDROBE)
            },
            implementation_sha256={
                name: hashlib.sha256(
                    Path(bedroom.__file__).with_name(name).read_bytes()
                ).hexdigest()
                for name in bedroom.IMPLEMENTATION
            },
            imported_mass_com_inertia_match=True,
            mass_properties=properties,
            door_sweep_passed=True,
            loaded_shelves_passed=True,
            rows=rows,
            wardrobe_motion=dict(
                sampled_physics_steps=audit.steps,
                maximum_applied_torque_nm=audit.max_torque,
                maximum_contact_penetration_m=audit.max_penetration,
                manual_target_speed_rad_s=0.5,
            ),
            robot_manipulation_qualified=False,
            textiles="rigid folded objects",
            recording=False,
        )
        bedroom.CHECK.mkdir(parents=True, exist_ok=False)
        (bedroom.CHECK / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        (bedroom.CHECK / "door-sweep.json").write_text(json.dumps(sweep, indent=2) + "\n")
        print(json.dumps(result), flush=True)
    finally:
        room.close()


if __name__ == "__main__":
    main()
