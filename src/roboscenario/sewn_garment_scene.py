"""Native sewn-garment material workbench: bounded manual hem forces, no recording."""

import base64
import hashlib
import io
import json
import time
from pathlib import Path

import numpy as np

from .garment_ramped_grip import RampedGarmentHemGrip
from .sewn_garment import ROOT, read_garment

RUNTIME = ROOT / "runs/asset-candidates/sewn-cotton-tee-runtime-v1"


def checked_runtime():
    receipt = json.loads((RUNTIME / "manifest.json").read_text())
    if (
        receipt.get("format") != "roboscenario-sewn-garment-runtime-v1"
        or receipt.get("native_backend") != "mujoco-4.1.0"
        or receipt.get("initial_state_bit_exact") is not True
    ):
        raise ValueError("Prepare the checked native sewn-garment reset artifact")
    for name, expected in receipt["files"].items():
        path = (RUNTIME / name).resolve()
        if (
            not path.is_relative_to(RUNTIME.resolve())
            or hashlib.sha256(path.read_bytes()).hexdigest() != expected
        ):
            raise ValueError("The sewn-garment runtime artifact changed")
    for name, expected in receipt["source_sha256"].items():
        if hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() != expected:
            raise ValueError("The sewn-garment physics implementation changed")
    return receipt


class SewnGarmentScene:
    mode = "sewn-garment"
    solver = "Native shell bending, edge constraints and passive self-contact"

    def __init__(self):
        import mujoco

        if mujoco.__version__ != "4.1.0":
            raise ValueError("Use the isolated native 4.1 material runtime")
        self.mj = mujoco
        from .garment_appearance import checked_jersey_surface

        checked_jersey_surface()
        self.receipt = checked_runtime()
        self.mesh, self.asset = read_garment()
        xml = (RUNTIME / "model.xml").read_text().strip()
        if hashlib.sha256(xml.encode()).hexdigest() != self.receipt["native_model_sha256"]:
            raise ValueError("The native garment differs from its handling qualification")
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.tick_substeps = round(0.01 / self.model.opt.timestep)
        if abs(self.tick_substeps * self.model.opt.timestep - 0.01) > 1e-12:
            raise ValueError("Use a native timestep that divides the material control tick")
        self.lift_steps = round(4.3 / self.model.opt.timestep)
        self.hold_steps = round(0.3 / self.model.opt.timestep)
        self.release_steps = round(1.2 / self.model.opt.timestep)
        self.data = mujoco.MjData(self.model)
        self.render_data = mujoco.MjData(self.model)
        with np.load(RUNTIME / "initial-state.npz", allow_pickle=False) as saved:
            self.initial_state = saved["state"].copy()
            self.signature = int(saved["signature"])
            self.rest = saved["rest_edge_lengths_m"].copy()
        self.renderer = mujoco.Renderer(self.model, width=960, height=600)
        self.edges = self.model.flex_edge.copy()
        self.camera_mode = "scene"
        self.grip = None
        from .native_snapshot import detailed_rendering_available

        self.detailed_rendering = detailed_rendering_available()
        self.reset()

    def reset(self):
        if self.grip:
            self.grip.release()
        self.mj.mj_resetData(self.model, self.data)
        self.mj.mj_setState(self.model, self.data, self.initial_state, self.signature)
        self.mj.mj_forward(self.model, self.data)
        self.grip = None
        self.phase = "idle"
        self.phase_tick = 0
        self.start_positions = self.data.flexvert_xpos.copy()
        self.peak_strain = 0.0
        self.step_seconds = 0.0
        self.message = "Lift the garment by its hem, then release it."

    def metrics(self, data=None):
        data = self.data if data is None else data
        points = data.flexvert_xpos
        lengths = np.linalg.norm(points[self.edges[:, 0]] - points[self.edges[:, 1]], axis=1)
        strain = float(abs(lengths / self.rest - 1).max())
        self.peak_strain = max(self.peak_strain, strain)
        floor = self.model.geom("floor").id
        contacts = sum(floor in contact.geom and contact.dist <= 0 for contact in data.contact)
        return dict(
            particles=len(points),
            visual_triangles=int(self.model.flex_elemnum[0]),
            mass_kg=self.asset["mass_kg"],
            openings=4,
            pinned_nodes=0,
            vertical_extent_m=float(np.ptp(points[:, 2])),
            max_edge_strain=strain,
            native_step_peak_edge_strain=self.peak_strain,
            displacement_m=float(np.linalg.norm(points - self.start_positions, axis=1).mean()),
            lowest_point_m=float(points[:, 2].min()),
            highest_point_m=float(points[:, 2].max()),
            floor_contacts=int(contacts),
            manual_peak_force_n=self.grip.peak_force_n if self.grip else 0.0,
            finite=bool(np.isfinite(data.qpos).all()),
            native_warnings=self.data.warning.number.tolist(),
        )

    def advance(self, n):
        if type(n) is not int or not 1 <= n <= 10:
            raise ValueError("Choose one to ten native material ticks")
        if self.phase == "failed":
            raise ValueError("Reset after a native garment error")
        started = time.monotonic()
        for _ in range(n):
            for _ in range(self.tick_substeps):
                if self.phase == "lifting":
                    self.grip.target = self.begin + np.array([0, 0, 1.05]) * min(
                        1, (self.phase_tick + 1) / self.lift_steps
                    )
                if self.grip:
                    self.grip.before_step()
                self.mj.mj_step(self.model, self.data)
                metrics = self.metrics()
                if (
                    not metrics["finite"]
                    or any(metrics["native_warnings"])
                    or metrics["max_edge_strain"] >= 0.05
                    or metrics["lowest_point_m"] <= -0.004
                ):
                    self.fail("Native garment check failed. Reset to continue.")
                if self.phase in ("lifting", "settling-hold", "releasing"):
                    self.phase_tick += 1
                    if self.phase == "lifting" and self.phase_tick == self.lift_steps:
                        self.phase, self.phase_tick = "settling-hold", 0
                    elif self.phase == "settling-hold" and self.phase_tick == self.hold_steps:
                        self.mj.mj_forward(self.model, self.data)
                        metrics = self.metrics()
                        if metrics["lowest_point_m"] <= 0.01 or metrics["floor_contacts"]:
                            self.fail("Unsupported hold was not confirmed. Reset to try again.")
                        self.phase, self.phase_tick = "held", 0
                    elif self.phase == "releasing" and self.phase_tick == self.release_steps:
                        self.phase, self.phase_tick = "released", 0
        self.step_seconds = (time.monotonic() - started) / n

    def fail(self, message):
        if self.grip:
            self.grip.release()
        self.phase = "failed"
        self.message = message
        raise ValueError(message)

    def frame(self):
        from PIL import Image

        # Inspect current positions in separate data. Camera refreshes must not
        # change solver caches or dynamics between native handling steps.
        state = np.empty(self.mj.mj_stateSize(self.model, self.signature))
        self.mj.mj_getState(self.model, self.data, state, self.signature)
        self.mj.mj_setState(self.model, self.render_data, state, self.signature)
        self.mj.mj_forward(self.model, self.render_data)
        points = self.render_data.flexvert_xpos
        camera = self.mj.MjvCamera()
        camera.lookat[:] = (points.min(0) + points.max(0)) / 2
        camera.azimuth, camera.elevation = 135, -50
        camera.distance = (
            0.18
            if self.camera_mode == "material"
            else max(1.4, float(np.ptp(points, axis=0).max()) * 1.8)
        )
        self.renderer.update_scene(self.render_data, camera=camera)
        stream = io.BytesIO()
        Image.fromarray(self.renderer.render()).save(stream, format="JPEG", quality=92)
        metrics = self.metrics(self.render_data)
        held = (
            self.phase == "held"
            and metrics["floor_contacts"] == 0
            and metrics["lowest_point_m"] > 0.01
        )
        return dict(
            mode=self.mode,
            recording=False,
            generated_episodes=0,
            backend="MuJoCo 4.1.0 · CPU",
            solver=self.solver,
            topology="nodes",
            time_s=float(self.data.time),
            native_timestep_s=float(self.model.opt.timestep),
            step_wall_seconds=self.step_seconds,
            real_time_factor=0.01 / self.step_seconds if self.step_seconds else None,
            target=0.0,
            camera=self.camera_mode,
            detailed_rendering=self.detailed_rendering,
            metrics=metrics,
            grip=dict(
                phase=self.phase,
                held=held,
                unsupported=metrics["floor_contacts"] == 0,
                lift_m=float(points.mean(0)[2] - self.start_positions.mean(0)[2]),
                manual_hem_force=True,
                robot_grasp_qualified=False,
                message=self.message,
            ),
            image=base64.b64encode(stream.getvalue()).decode(),
            native_model_sha256=self.receipt["native_model_sha256"],
            scope="Two sewn panels and four real openings, original 4K cotton-jersey appearance, area-lumped mass and bounded manual hem forces. No fixed nodes or pose edits during handling. Robot grasping, wet cloth, constitutive calibration and room integration remain unqualified.",
        )

    def command(self, value):
        if value == {"action": "detail"}:
            from .garment_appearance import render_garment_snapshot

            frame = self.frame()
            return {**frame, **render_garment_snapshot(self.model, self.render_data, self.renderer)}
        if value == {"action": "frame"}:
            pass
        elif value == {"action": "reset"}:
            self.reset()
        elif value == {"action": "grip"}:
            if self.phase != "idle":
                raise ValueError("Reset before another hem lift")
            self.grip = RampedGarmentHemGrip(self.model, self.data, self.mesh)
            self.begin = self.grip.target.copy()
            self.phase = "lifting"
            self.phase_tick = 0
        elif value == {"action": "release"}:
            if self.phase != "held":
                raise ValueError("Finish the hem lift before releasing")
            self.grip.release()
            self.phase = "releasing"
            self.phase_tick = 0
        elif set(value) == {"steps"}:
            self.advance(value["steps"])
        elif set(value) == {"camera"} and value["camera"] in ("scene", "material"):
            self.camera_mode = value["camera"]
        else:
            raise ValueError("Choose a garment lift, release, step, reset or camera")
        return self.frame()

    def close(self):
        if self.grip:
            self.grip.release()
        self.renderer.close()
