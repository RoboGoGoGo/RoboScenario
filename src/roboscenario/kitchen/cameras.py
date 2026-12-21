"""Fixed front and flange cameras shared across all kitchen commands."""


def capture(source, output):
    from ..sensor_capture import capture as record

    views = [
        dict(
            kind="rgbd",
            instance="@world",
            name="front",
            site="world",
            eye_m=[0.45, -0.74, 1.53],
            target_m=[0.20, 0.0, 0.82],
            up=[0, 0, 1],
            fovy_deg=41,
        ),
        dict(
            kind="rgbd",
            name="wrist",
            site="flange",
            eye_m=[0, -0.07, 0.018],
            target_m=[0, 0, -0.09],
            up=[0, 1, 0],
            fovy_deg=85,
        ),
    ]
    return record(source, output, rate=10, extra=views, policy_size=[224, 160])
