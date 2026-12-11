"""Unrecorded scanned elastic-body compression fixture for material inspection."""

import base64
import io
import time
from pathlib import Path

from .soft_scan_scene import SoftScanScene


class SoftToyScene(SoftScanScene):
    mode = "soft-toy"
    solver = "Reduced-coordinate volumetric elasticity"
    press_target = 0.20

    def __init__(self, *, folder=None, cells=(2, 2, 2)):
        source = (
            folder
            or Path(__file__).resolve().parents[2]
            / "runs/asset-candidates/teddy-soft-regular-grid-v1"
        )
        super().__init__(folder=source, cells=cells)
        self.camera_mode = "scene"
        self.reset_controls()

    def reset_controls(self):
        self.phase, self.plan, self.phase_tick = "idle", [], 0
        self.phase_start, self.target, self.step_seconds = 0.0, 0.0, 0.0
        self.reference_height = None
        self.peak_force = 0.0
        self.minimum_volume_ratio = 1.0
        self.minimum_native_tet_volume_ratio = self.maximum_native_tet_volume_ratio = 1.0

    def queue(self, plan):
        self.plan = list(plan)
        self.phase = self.plan[0][0]
        self.phase_tick = 0
        self.phase_start = float(self.data.ctrl[0])

    def command(self, value):
        if value == {"action": "detail"}:
            return self.detailed_snapshot()
        if value == {"action": "reset"}:
            self.mj.mj_resetData(self.model, self.data)
            self.mj.mj_forward(self.model, self.data)
            self.reset_controls()
        elif value == {"action": "grip"}:
            if self.phase != "idle":
                raise ValueError("Reset the compression fixture before starting another cycle.")
            self.queue(
                [
                    ("settling", 100, 0),
                    ("compressing", 100, self.press_target),
                    ("holding", 50, self.press_target),
                    ("held", None, self.press_target),
                ]
            )
        elif value == {"action": "release"}:
            if self.phase != "held":
                raise ValueError("Finish the compression hold before releasing the platen.")
            self.queue(
                [
                    ("retracting", 70, 0),
                    ("recovering", 100, 0),
                    ("released", None, 0),
                ]
            )
        elif set(value) == {"camera"}:
            if value["camera"] not in ("scene", "material"):
                raise ValueError("Choose the scene camera or material close-up.")
            self.camera_mode = value["camera"]
        elif set(value) == {"steps"}:
            self.advance(value["steps"])
        elif value != {"action": "frame"}:
            raise ValueError("Choose compression, release, reset or a camera.")
        return self.frame()

    def advance(self, n):
        if type(n) is not int or not 1 <= n <= 10:
            raise ValueError("Choose one to ten native material steps.")
        started = time.monotonic()
        completed = 0
        for _ in range(n):
            if self.plan:
                _, ticks, target = self.plan[0]
                self.phase_tick += 1
                weight = 1 if ticks is None else min(1, self.phase_tick / ticks)
                self.data.ctrl[0] = self.phase_start + (target - self.phase_start) * weight
            batches = round(0.01 / (10 * self.timestep))
            if batches < 1 or abs(batches * 10 * self.timestep - 0.01) > 1e-10:
                raise ValueError("The material controller requires exact 10 ms control ticks.")
            for _ in range(batches):
                metrics = self.step(10)
            if (
                not metrics["finite"]
                or metrics["inverted_tetrahedra"]
                or metrics["native_warnings"]
            ):
                raise RuntimeError(
                    "The elastic-body candidate became invalid; reopen the material view."
                )
            self.peak_force = max(self.peak_force, metrics["platen_contact_force_N"])
            self.minimum_volume_ratio = min(
                self.minimum_volume_ratio, metrics["minimum_tet_volume_ratio"]
            )
            completed += 1
            if self.plan and ticks is not None and self.phase_tick >= ticks:
                if self.phase == "settling":
                    self.set_reference(metrics)
                self.queue(self.plan[1:])
                if self.plan[0][1] is None:
                    break
        self.step_seconds = (time.monotonic() - started) / completed

    def set_reference(self, metrics):
        self.reference_height = metrics["central_height_m"]

    def frame(self):
        from PIL import Image

        from .native_snapshot import detailed_rendering_available

        metrics = self.metrics()
        if not metrics["finite"] or metrics["inverted_tetrahedra"] or metrics["native_warnings"]:
            raise RuntimeError("The elastic-body candidate is invalid; reopen the material view.")
        metrics.update(
            particles=int(self.model.flex_vertnum[0]),
            retained_particle_count=int(self.model.flex_vertnum[0]) == len(self.nodes),
            compression_m=max(
                0,
                (self.reference_height or metrics["central_height_m"])
                - metrics["central_height_m"],
            ),
            peak_platen_force_N=self.peak_force,
            minimum_tet_volume_ratio_global=self.minimum_native_tet_volume_ratio,
            maximum_tet_volume_ratio_global=self.maximum_native_tet_volume_ratio,
        )
        stream = io.BytesIO()
        Image.fromarray(self.render(self.camera_mode)).save(stream, format="JPEG", quality=90)
        return dict(
            mode=self.mode,
            recording=False,
            camera=self.camera_mode,
            detailed_rendering=detailed_rendering_available(),
            backend=f"MuJoCo {self.mj.__version__} · CPU",
            solver=self.solver,
            topology="nodes",
            time_s=float(self.data.time),
            step_wall_seconds=self.step_seconds,
            real_time_factor=0.01 / self.step_seconds if self.step_seconds else None,
            target=0.0,
            metrics=metrics,
            grip=dict(phase=self.phase),
            image=base64.b64encode(stream.getvalue()).decode(),
            scope="Reduced elastic volume under a driven platen; textile/foam layers and robot grasping remain unqualified.",
        )

    def detailed_snapshot(self):
        from .native_snapshot import render_native_snapshot

        frame = self.frame()
        frame.update(render_native_snapshot(self.model, self.data, self.renderer))
        return frame
