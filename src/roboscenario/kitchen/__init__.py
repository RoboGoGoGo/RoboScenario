"""Mobile manipulation in furnished RoboAssets kitchens."""

DT = 0.004


def action_info(station, q):
    """Report how the robot was controlled and the measured chassis displacement."""
    drive = getattr(station, "drive", None)
    distance = float(drive.travel(q[-1] - q[0])) if drive else 0.0
    return dict(action_mode="arm_and_base" if drive else "arm_only", base_travel_m=distance)


def action_columns(mode, joints):
    """Map active outputs into the native joint order, without importing a simulator."""
    groups = dict(
        base=["left_wheel", "right_wheel"],
        torso=["torso"],
        arm=[f"joint{i}" for i in range(1, 8)],
        gripper=["finger_joint1", "finger_joint2"],
    )
    if mode not in ("arm_only", "arm_and_base") or sorted(joints) != sorted(
        name for group in groups.values() for name in group
    ):
        raise ValueError("Unexpected Mobile Panda actuation or joint list")
    # A parked wheel can have a holding torque. Use the control mode, never
    # a nonzero-effort threshold, to decide whether a wheel is an active output.
    active = [j for j in joints if mode == "arm_and_base" or j not in groups["base"]]
    indices = [joints.index(j) for j in active]
    return dict(action_groups=groups, active_joints=active, active_indices=indices)
