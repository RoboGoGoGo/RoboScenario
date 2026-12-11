"""Scratch Cartesian planning for native rigid/flex material rooms.

Plans never modify executing data. Rigid and flex contacts are named separately;
negative flex geom IDs must never index the last rigid geom in a room.
"""

import numpy as np

from .material_collision_geometry import flex_contact_name, update_collision_geometry

ROBOT_PREFIXES = ("robot0_", "gripper0_", "mobilebase0_", "rover_")


def rotation_error(target, actual):
    import mujoco

    quaternion, error = np.empty(4), np.empty(3)
    mujoco.mju_mat2Quat(quaternion, np.ascontiguousarray(target @ actual.T).ravel())
    mujoco.mju_quat2Vel(error, quaternion, 1.0)
    return error


def rotation_increment(vector):
    vector = np.asarray(vector, dtype=float)
    angle = np.linalg.norm(vector)
    if angle < 1e-12:
        return np.eye(3)
    x, y, z = vector / angle
    skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(angle) * skew + (1 - np.cos(angle)) * (skew @ skew)


def robot_overlaps(model, data, *, tolerance=0.002):
    """Include self collisions and native flex contacts; ignore only support floor."""
    rows = []
    for contact in data.contact[: data.ncon]:
        if contact.dist >= -tolerance:
            continue
        names, robot = [], []
        for side in range(2):
            geom = int(contact.geom[side])
            if geom >= 0:
                name = model.geom(geom).name or f"geom:{geom}"
                names.append(name)
                robot.append(name.startswith(ROBOT_PREFIXES))
            else:
                flex = int(contact.flex[side])
                names.append(flex_contact_name(model, flex))
                robot.append(False)
        if any(robot) and "floor" not in names:
            rows.append(dict(geoms=names, overlap_m=-float(contact.dist)))
    return rows


def solve_cartesian(model, qpos, joints, site, position, orientation, *, iterations=80):
    """Return a bounded six-joint proposal after checking its interpolated path."""
    import mujoco

    position, orientation = np.asarray(position, float), np.asarray(orientation, float)
    if (
        position.shape != (3,)
        or orientation.shape != (3, 3)
        or not np.isfinite(position).all()
        or not np.isfinite(orientation).all()
        or not np.allclose(orientation.T @ orientation, np.eye(3), atol=1e-7)
        or not np.isclose(np.linalg.det(orientation), 1, atol=1e-7)
    ):
        raise ValueError("Choose a finite Cartesian position and proper rotation")
    ids = [model.joint(name).id for name in joints]
    if len(ids) != 6 or any(model.jnt_type[j] != mujoco.mjtJoint.mjJNT_HINGE for j in ids):
        raise ValueError("Choose six native arm hinge joints")
    qids, dofs = model.jnt_qposadr[ids], model.jnt_dofadr[ids]
    limits = model.jnt_range[ids]
    scratch = mujoco.MjData(model)
    scratch.qpos[:] = qpos
    initial = scratch.qpos[qids].copy()
    jp, jr = np.zeros((3, model.nv)), np.zeros((3, model.nv))
    for _ in range(iterations):
        mujoco.mj_kinematics(model, scratch)
        mujoco.mj_comPos(model, scratch)
        ep = position - scratch.site_xpos[site]
        er = rotation_error(orientation, scratch.site_xmat[site].reshape(3, 3))
        if np.linalg.norm(ep) < 0.0003 and np.linalg.norm(er) < 0.003:
            break
        mujoco.mj_jacSite(model, scratch, jp, jr, site)
        jac = np.r_[jp[:, dofs], 0.25 * jr[:, dofs]]
        residual = np.r_[ep, 0.25 * er]
        delta = jac.T @ np.linalg.solve(jac @ jac.T + 1e-5 * np.eye(6), residual)
        scratch.qpos[qids] = np.clip(
            scratch.qpos[qids] + np.clip(delta, -0.06, 0.06),
            limits[:, 0] + 0.015,
            limits[:, 1] - 0.015,
        )
    mujoco.mj_kinematics(model, scratch)
    proposal = scratch.qpos[qids].copy()
    ep = float(np.linalg.norm(position - scratch.site_xpos[site]))
    er = float(np.linalg.norm(rotation_error(orientation, scratch.site_xmat[site].reshape(3, 3))))
    collisions = []
    for fraction in np.linspace(0, 1, 9):
        scratch.qpos[qids] = initial + fraction * (proposal - initial)
        update_collision_geometry(model, scratch)
        collisions.extend(robot_overlaps(model, scratch))
    return dict(
        accepted=ep < 0.001 and er < 0.01 and not collisions,
        joints_rad=proposal.tolist(),
        position_error_m=ep,
        orientation_error_rad=er,
        collisions=collisions,
        path_samples=9,
    )
