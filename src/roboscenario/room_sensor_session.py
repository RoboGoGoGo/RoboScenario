"""Current native robot rooms for the shared, request-stepped sensor API."""

from contextlib import contextmanager
from threading import RLock

import numpy as np


@contextmanager
def open_room(room):
    """Reuse prepared room runtimes and qualified geometry without a GL renderer."""
    view = None
    try:
        if room == "living-room":
            from .living_native_pbr import LivingExportView

            view = LivingExportView()
        elif room == "bedroom":
            from .material_rover_view import MaterialRoverView

            view = MaterialRoverView(current=True)
        elif room == "laundry":
            from .rover_optical_view import OpticalLaundryView

            view = OpticalLaundryView(current=True)
        else:
            raise ValueError("Choose living-room, bedroom or laundry")
        yield view
    finally:
        if view is not None:
            view.close()


def sensor_renderer(view, room, *, width=256, height=192, illumination="daylight"):
    import importlib
    from pathlib import Path

    from .room_observations import RoomObservationRenderer
    from .room_sensor_materials import RoomAppearance

    release = importlib.import_module(
        f".{'living' if room == 'living-room' else room}_pbr_release", __package__
    )
    checked = release.verify(view.scene.lock()["scene_sha256"])
    appearance = RoomAppearance(Path(__file__).resolve().parents[2] / checked["artifact"]["path"])

    return RoomObservationRenderer(
        view.model,
        width=width,
        height=height,
        hidden_groups=(0, 3) if room == "living-room" else (3,),
        visible_names=("interior_ceiling",) if room == "living-room" else (),
        illumination=illumination,
        appearance=appearance,
    )


class RoomSensors:
    """A closed observation/control loop; no fabricated reward or success signal.

    The living room uses its native robosuite action vector. Bedroom and laundry
    retain their bounded Cartesian rover commands. ``control_spec`` makes this
    difference explicit rather than pretending the controllers are identical.
    """

    def __init__(
        self,
        room,
        *,
        width=256,
        height=192,
        samples=16,
        denoise=False,
        cameras=("overview", "rover_front", "robot0_eye_in_hand"),
        illumination="daylight",
    ):
        self.room, self.samples, self.denoise = room, samples, denoise
        self.cameras, self.lock = tuple(cameras), RLock()
        self.context = open_room(room)
        self.view = self.context.__enter__()
        self.closed = False
        try:
            self.renderer = sensor_renderer(
                self.view, room, width=width, height=height, illumination=illumination
            )
        except BaseException:
            self.close()
            raise

    @property
    def control_spec(self):
        if self.room == "living-room":
            low, high = self.view.env.action_spec
            return dict(
                type="native-robosuite",
                shape=list(low.shape),
                low=low.tolist(),
                high=high.tolist(),
                note="Native composite controller action order; inspect env robots/controller config",
            )
        return dict(
            type="native-cartesian-rover",
            drive_axes=["forward", "left", "yaw"],
            maximum_drive_input=0.3,
            arm_axes=["forward", "left", "up", "roll", "pitch", "yaw"],
            maximum_arm_input=1.0,
            gripper=dict(open=-1, close=1),
            native_steps=dict(minimum=1, maximum=100),
        )

    def observe(self):
        with self.lock:
            if self.closed:
                raise ValueError("The room sensor session is closed")
            observations, state, receipt = self.renderer.capture(
                self.view.data,
                self.cameras,
                samples=self.samples,
                denoise=self.denoise,
            )
            receipt.update(
                room=self.room,
                native_model_sha256=self.view.identity,
                scene_sha256=self.view.scene.lock()["scene_sha256"],
                control_spec=self.control_spec,
            )
            return dict(observations=observations, integration_state=state, receipt=receipt)

    def step(self, control):
        with self.lock:
            if self.closed:
                raise ValueError("The room sensor session is closed")
            if self.room == "living-room":
                action = np.asarray(control, dtype=float)
                low, high = self.view.env.action_spec
                if (
                    action.shape != low.shape
                    or not np.isfinite(action).all()
                    or ((action < low).any() or (action > high).any())
                ):
                    raise ValueError(
                        "Use a finite action within the native robosuite action bounds"
                    )
                self.view.env.step(action)
            else:
                if not isinstance(control, dict) or set(control) - {
                    "drive",
                    "arm",
                    "gripper",
                    "steps",
                }:
                    raise ValueError("Use a bounded native rover command")
                self.view.rover.command(**control)
            return self.observe()

    def close(self):
        if not self.closed:
            self.closed = True
            self.context.__exit__(None, None, None)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
