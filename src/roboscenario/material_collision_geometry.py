"""Position-only native geometry updates for scratch robot contact queries.

Uses MuJoCo's kinematics, CoM, flex and collision stages. It does not construct
or solve dynamics constraints, advance time or update an executing state.
"""


def update_collision_geometry(model, scratch):
    import mujoco

    mujoco.mj_kinematics(model, scratch)
    mujoco.mj_comPos(model, scratch)
    mujoco.mj_flex(model, scratch)
    mujoco.mj_collision(model, scratch)


def flex_contact_name(model, identity):
    import mujoco

    if identity < 0:
        return "unknown-contact"
    name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_FLEX, identity)
    return "flex:" + (name or str(identity))
