"""Mobile manipulation in furnished RoboAssets kitchens."""

DT = 0.004


def action_info(station, q):
    """Report how the robot was controlled and the measured chassis displacement."""
    drive = getattr(station, "drive", None)
    distance = float(drive.travel(q[-1] - q[0])) if drive else 0.0
    return dict(action_mode="arm_and_base" if drive else "arm_only", base_travel_m=distance)
