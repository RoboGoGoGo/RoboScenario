"""Kinematic pose checks on scratch data; the live robot still uses native actions."""

import numpy as np


def rotation_error(target, actual):
    """Shortest axis-angle residual between two native rotation matrices."""
    import mujoco

    quaternion, error = np.empty(4), np.empty(3)
    mujoco.mju_mat2Quat(quaternion, (target @ actual.T).ravel())
    mujoco.mju_quat2Vel(error, quaternion, 1.0)
    return error


def pose_cost(
    env, position, orientation, *, iterations=100, joint_positions=None, return_details=False
):
    robot = env.robots[0]
    model, actual = env.sim.model._model, env.sim.data._data
    qpos = actual.qpos.copy()
    for name, value in (joint_positions or {}).items():
        qpos[model.joint(name).qposadr[0]] = value
    qpos_indices = robot._ref_joint_pos_indexes
    dof_indices = robot._ref_joint_vel_indexes
    joint_ids = [model.joint(name).id for name in robot.robot_model.joints]
    limits = model.jnt_range[joint_ids]
    site = robot.eef_site_id["right"]
    result = solve_pose(
        model,
        qpos,
        qpos_indices,
        dof_indices,
        limits,
        site,
        position,
        orientation,
        iterations=iterations,
    )
    return result if return_details else result["cost"]


def solve_pose(
    model,
    qpos,
    qpos_indices,
    dof_indices,
    limits,
    site,
    position,
    orientation,
    *,
    iterations=100,
    scratch=None,
):
    """Solve on scratch data, returning residuals and a proposed configuration."""
    import mujoco

    scratch = mujoco.MjData(model) if scratch is None else scratch
    scratch.qpos[:] = qpos
    jacobian_p, jacobian_r = np.zeros((3, model.nv)), np.zeros((3, model.nv))
    initial = qpos[qpos_indices].copy()
    for _ in range(iterations):
        mujoco.mj_kinematics(model, scratch)
        mujoco.mj_comPos(model, scratch)
        rot_error = rotation_error(orientation, scratch.site_xmat[site].reshape(3, 3))
        pos_error = position - scratch.site_xpos[site]
        if np.linalg.norm(pos_error) < 0.004 and np.linalg.norm(rot_error) < 0.04:
            break
        mujoco.mj_jacSite(model, scratch, jacobian_p, jacobian_r, site)
        jac = np.r_[jacobian_p[:, dof_indices], 0.25 * jacobian_r[:, dof_indices]]
        error = np.r_[pos_error, 0.25 * rot_error]
        delta = jac.T @ np.linalg.solve(jac @ jac.T + 0.001 * np.eye(6), error)
        scratch.qpos[qpos_indices] = np.clip(
            scratch.qpos[qpos_indices] + np.clip(delta, -0.12, 0.12),
            limits[:, 0] + 0.015,
            limits[:, 1] - 0.015,
        )
    q = scratch.qpos[qpos_indices]
    margin = np.minimum(q - limits[:, 0], limits[:, 1] - q)
    mujoco.mj_kinematics(model, scratch)
    pos_error = position - scratch.site_xpos[site]
    rot_error = rotation_error(orientation, scratch.site_xmat[site].reshape(3, 3))
    mujoco.mj_collision(model, scratch)
    collision_cost = 0.0
    collisions = []
    for contact in scratch.contact[: scratch.ncon]:
        names = [model.geom(g).name or "" for g in (contact.geom1, contact.geom2)]
        robot = [name.startswith(("robot0_", "gripper0_")) for name in names]
        if sum(robot) == 1 and contact.dist < -0.002:
            collision_cost += min(5.0, -float(contact.dist) * 200)
            collisions.append(dict(geoms=names, penetration_m=-float(contact.dist)))
    cost = float(
        10 * np.linalg.norm(pos_error)
        + np.linalg.norm(rot_error)
        + 0.015 * np.linalg.norm(q - initial)
        + 0.02 / max(0.02, float(margin.min()))
        + collision_cost
    )
    return dict(
        cost=cost,
        position_error_m=float(np.linalg.norm(pos_error)),
        orientation_error_rad=float(np.linalg.norm(rot_error)),
        min_joint_margin_rad=float(margin.min()),
        joints_rad=q.tolist(),
        collision_cost=collision_cost,
        collisions=collisions,
    )
