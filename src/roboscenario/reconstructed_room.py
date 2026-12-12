"""Executable reconstructed room candidates with explicit native actuator inputs."""

import copy
import hashlib
import json
from pathlib import Path
from threading import RLock

import numpy as np

from .room_observation_export import write_observation_bundle
from .room_observations import RoomObservationRenderer
from .room_reconstruction_native import verify_surface
from .room_rgbd_capture import local_file, sha256


class ReconstructedRoom:
    def __init__(self, directory, *, width=256, height=192, samples=16, denoise=True):
        import mujoco

        self.folder = Path(directory).resolve()
        self.qualification = json.loads((self.folder / "qualification.json").read_text())
        q = self.qualification
        if not q.get("passed") or not q.get("candidate_files_sha256"):
            raise ValueError("Open an independently checked reconstructed native candidate")
        if q["native_contact_probe"]["native_backend"] != "mujoco-" + mujoco.__version__:
            raise ValueError("Open the reconstructed room with its matching native runtime")
        for name, expected in q["candidate_files_sha256"].items():
            if sha256(local_file(self.folder, name)) != expected:
                raise ValueError("Reconstructed native candidate identity changed")
        for name, expected in q["source_resources_sha256"].items():
            if sha256(Path(name)) != expected:
                raise ValueError("A reconstructed room source resource changed")
        surface = verify_surface(q["surface_directory"])
        if (
            sha256(Path(q["surface_directory"]) / "surface.json")
            != q["reconstructed_surface_sha256"]
        ):
            raise ValueError("Reconstructed surface qualification changed")
        xml = (self.folder / "hybrid.xml").read_text()
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.data = mujoco.MjData(self.model)
        with np.load(self.folder / "hybrid-state.npz", allow_pickle=False) as saved:
            state = saved["integration_state"]
        if len(state) != mujoco.mj_stateSize(self.model, mujoco.mjtState.mjSTATE_INTEGRATION):
            raise ValueError("Reconstructed native state dimensions changed")
        mujoco.mj_setState(self.model, self.data, state, mujoco.mjtState.mjSTATE_INTEGRATION)
        mujoco.mj_forward(self.model, self.data)
        self.identity = hashlib.sha256(xml.encode()).hexdigest()
        self.room = q["room"]
        lock = dict(
            schema="roboscenario-reconstructed-room-lock-v1",
            room=self.room,
            native_model_sha256=self.identity,
            source_scene_sha256=q["scene_sha256"],
            reconstructed_surface_sha256=q["reconstructed_surface_sha256"],
        )
        lock["scene_sha256"] = hashlib.sha256(json.dumps(lock, sort_keys=True).encode()).hexdigest()
        self.scene_lock = lock
        self.renderer = RoomObservationRenderer(
            self.model,
            width=width,
            height=height,
            hidden_groups=(0, 3) if self.room == "living-room" else (3,),
        )
        self.samples, self.denoise = samples, denoise
        self.cameras = ("overview", "rover_front", "robot0_eye_in_hand")
        self.lock = RLock()
        self.closed = False
        self.surface = surface

    @property
    def control_spec(self):
        return dict(
            type="native-actuator-controls",
            dimension=self.model.nu,
            timestep_s=float(self.model.opt.timestep),
            actuators=[
                dict(
                    name=self.model.actuator(i).name,
                    limited=bool(self.model.actuator_ctrllimited[i]),
                    range=self.model.actuator_ctrlrange[i].tolist(),
                )
                for i in range(self.model.nu)
            ],
            note="Native actuator units and order; not a shared Cartesian policy action space",
        )

    def observe(self):
        with self.lock:
            if self.closed:
                raise ValueError("The reconstructed room is closed")
            views, state, receipt = self.renderer.capture(
                self.data, self.cameras, samples=self.samples, denoise=self.denoise
            )
            receipt.update(
                room=self.room,
                native_model_sha256=self.identity,
                reconstructed_static_layer=True,
                reconstructed_surface_sha256=self.qualification["reconstructed_surface_sha256"],
                control_spec=self.control_spec,
                full_task_policy_qualified=False,
            )
            return dict(observations=views, integration_state=state, receipt=receipt)

    def step(self, controls, *, steps=10):
        import mujoco

        with self.lock:
            if self.closed:
                raise ValueError("The reconstructed room is closed")
            controls = np.asarray(controls, dtype=float)
            limited = self.model.actuator_ctrllimited.astype(bool)
            if (
                controls.shape != (self.model.nu,)
                or not np.isfinite(controls).all()
                or (
                    (controls[limited] < self.model.actuator_ctrlrange[limited, 0]).any()
                    or (controls[limited] > self.model.actuator_ctrlrange[limited, 1]).any()
                )
            ):
                raise ValueError("Use finite controls within the declared native actuator bounds")
            if type(steps) is not int or not 1 <= steps <= 100:
                raise ValueError("Use 1–100 native steps per request")
            self.data.ctrl[:] = controls
            mujoco.mj_step(self.model, self.data, nstep=steps)
            if not np.isfinite(self.data.qpos).all() or self.data.warning.number.any():
                raise RuntimeError(
                    "The reconstructed candidate encountered invalid native dynamics"
                )
            return self.observe()

    def close(self):
        with self.lock:
            self.closed = True
            self.renderer = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def exercise_reconstructed_room(directory, output, *, width=256, height=192, samples=16):
    import mujoco

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    with ReconstructedRoom(directory, width=width, height=height, samples=samples) as room:
        before = room.observe()
        baseline = copy.copy(room.data)
        controls = room.data.ctrl.copy()
        choices = [
            i
            for i in range(room.model.nu)
            if any(s in (room.model.actuator(i).name or "") for s in ("gripper", "finger"))
        ]
        if not choices:
            raise ValueError("Qualify a native actuator before exercising this reconstructed room")
        actuator = choices[0]
        low, high = room.model.actuator_ctrlrange[actuator]
        if not room.model.actuator_ctrllimited[actuator]:
            raise ValueError("Choose a bounded native actuator for the reconstruction check")
        controls[actuator] = (
            low if abs(controls[actuator] - low) > abs(controls[actuator] - high) else high
        )
        after = room.step(controls, steps=20)
        mujoco.mj_step(room.model, baseline, nstep=20)
        effect = float(np.max(np.abs(room.data.qpos - baseline.qpos)))
        changed = float(np.max(np.abs(after["integration_state"] - before["integration_state"])))
        assert effect > 1e-10, "The native actuator command had no measured effect"
        write_observation_bundle(
            output / "before",
            before["observations"],
            before["integration_state"],
            before["receipt"],
            room=room.room,
            scene_lock=room.scene_lock,
            native_model_sha256=room.identity,
        )
        write_observation_bundle(
            output / "after",
            after["observations"],
            after["integration_state"],
            after["receipt"],
            room=room.room,
            scene_lock=room.scene_lock,
            native_model_sha256=room.identity,
        )
        result = dict(
            passed=True,
            room=room.room,
            model_sha256=room.identity,
            native_actuator=room.model.actuator(actuator).name,
            qpos_effect_against_unchanged_control=effect,
            maximum_integration_state_change=changed,
            before_time_s=before["receipt"]["time_s"],
            after_time_s=after["receipt"]["time_s"],
            camera_names=list(room.cameras),
            samples=samples,
            width=width,
            height=height,
            full_task_policy_qualified=False,
            current_rooms_promoted=False,
        )
    (output / "execution.json").write_text(json.dumps(result, indent=2) + "\n")
    return result
