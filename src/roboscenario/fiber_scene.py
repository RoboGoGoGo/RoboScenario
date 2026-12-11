"""A physical elastic cord held in an actuated clamp, with native contact."""

import base64
import io
import math
import time


class FiberScene:
    mode = "fiber"
    solver = "Discrete elastic rod"

    def __init__(self):
        xml = """<mujoco model="Elastic cord fixture">
          <compiler autolimits="true"/><option timestep=".002" integrator="discrete" iterations="100" tolerance="1e-10"/>
          <visual><global offwidth="768" offheight="512"/><quality shadowsize="2048"/></visual>
          <asset><material name="wood" rgba=".49 .34 .22 1"/><material name="cabinet" rgba=".30 .43 .38 1"/></asset>
          <worldbody>
            <light pos="1 -2 4" dir="-.2 .3 -1" diffuse=".8 .8 .8"/>
            <geom name="floor" type="plane" size="3 3 .1" rgba=".60 .57 .51 1"/>
            <geom type="box" pos="0 0 .77" size=".55 .425 .05" material="wood"/>
            <geom type="box" pos="0 .25 .38" size=".51 .15 .37" material="cabinet"/>
            <geom type="box" pos="-.3 .05 .96" size=".04 .04 .14" rgba=".25 .28 .29 1"/>
            <body name="clamp" pos="-.3 0 .98">
              <joint name="clamp_slide" type="slide" axis="0 0 1" range="0 .24" damping="4"/>
              <geom name="clamp_body" type="box" pos="0 0 0" size=".025 .035 .02" mass=".5" rgba=".25 .28 .29 1"/>
              <flexcomp name="cord" type="grid" dim="1" count="81 1 1" spacing=".0075 .0075 .0075" pos=".3 0 0" radius=".0034" mass=".03" rgba=".29 .44 .34 1">
                <edge equality="true" solref=".004 1" solimp=".9999 .9999 .0001"/>
                <elasticity young="2e8" poisson=".3" damping=".002"/>
                <contact selfcollide="auto" friction=".6 .01 .001"/>
                <pin id="0 1"/>
              </flexcomp>
            </body>
          </worldbody>
          <actuator><position joint="clamp_slide" kp="1200" kv="70" ctrlrange="0 .24"/></actuator>
        </mujoco>"""
        self.initialize(xml)

    def initialize(self, xml):
        import mujoco
        import numpy as np

        self.mj, self.np = mujoco, np
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.data = mujoco.MjData(self.model)
        mujoco.mj_forward(self.model, self.data)
        self.initial = self.data.flexvert_xpos.copy()
        self.edges = self.model.flex_edge.copy()
        self.lengths = np.linalg.norm(
            self.initial[self.edges[:, 0]] - self.initial[self.edges[:, 1]], axis=1
        )
        self.substeps = round(0.01 / self.model.opt.timestep)
        self.target, self.drive_target, self.step_seconds = 0.0, 0.0, 0.0
        self.renderer = mujoco.Renderer(self.model, height=512, width=768)
        self.camera = mujoco.MjvCamera()
        self.camera.lookat[:] = [0, 0, 0.98]
        self.camera.distance, self.camera.azimuth, self.camera.elevation = 2.1, -60, -22
        self.camera_mode = "scene"

    def command(self, value):
        if value == {"action": "detail"}:
            return self.detailed_snapshot()
        if set(value) == {"camera"}:
            if value["camera"] not in ("scene", "material"):
                raise ValueError("Choose the scene camera or material close-up.")
            self.camera_mode = value["camera"]
            if self.camera_mode == "scene":
                self.camera.lookat[:] = [0, 0, 0.98]
                self.camera.distance, self.camera.azimuth, self.camera.elevation = 2.1, -60, -22
            return self.frame()
        if value == {"action": "reset"}:
            self.mj.mj_resetData(self.model, self.data)
            self.mj.mj_forward(self.model, self.data)
            self.target, self.drive_target, self.step_seconds = 0.0, 0.0, 0.0
        elif set(value) == {"target"}:
            v = value["target"]
            if type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 0.24:
                raise ValueError("Choose a lift between 0 and 24 cm.")
            self.target = float(v)
        elif set(value) == {"steps"}:
            self.advance(value["steps"])
        elif value != {"action": "frame"}:
            raise ValueError("Choose a material fixture control.")
        return self.frame()

    def advance(self, n):
        if type(n) is not int or not 1 <= n <= 10:
            raise ValueError("Choose one to ten native steps.")
        start = time.monotonic()
        for _ in range(n):
            self.drive_target += max(-0.0012, min(0.0012, self.target - self.drive_target))
            self.data.ctrl[0] = self.drive_target
            self.mj.mj_step(self.model, self.data, nstep=self.substeps)
        self.step_seconds = (time.monotonic() - start) / n

    def metrics(self):
        np, p = self.np, self.data.flexvert_xpos
        lengths = np.linalg.norm(p[self.edges[:, 0]] - p[self.edges[:, 1]], axis=1)
        return dict(
            particles=len(p),
            finite=bool(
                np.isfinite(self.data.qpos).all() and not any(w.number for w in self.data.warning)
            ),
            retained_particle_count=len(p) == len(self.initial),
            lowest_point_m=float(p[:, 2].min()),
            fixture_position=float(self.data.qpos[0]),
            actuator_reference=self.drive_target,
            vertical_extent_m=float(np.ptp(p[:, 2])),
            max_edge_strain=float(np.max(abs(lengths / self.lengths - 1))),
            displacement_m=float(np.linalg.norm(p - self.initial, axis=1).mean()),
        )

    def update_camera(self):
        if self.camera_mode == "material":
            self.camera.lookat[:] = self.data.flexvert_xpos.mean(0)
            self.camera.distance, self.camera.azimuth, self.camera.elevation = 0.65, -35, -15

    def frame(self):
        from PIL import Image

        from .native_snapshot import detailed_rendering_available

        metrics = self.metrics()
        if not metrics["finite"]:
            raise RuntimeError("Material physics became invalid. Reset the material view.")
        self.update_camera()
        self.renderer.update_scene(self.data, camera=self.camera)
        stream = io.BytesIO()
        Image.fromarray(self.renderer.render()).save(stream, format="JPEG", quality=90)
        return dict(
            mode=self.mode,
            recording=False,
            camera=self.camera_mode,
            detailed_rendering=(
                self.mode in ("cloth", "cloth-grip", "fiber", "panda-cloth", "laundry-cloth")
                and detailed_rendering_available()
            ),
            backend=f"MuJoCo {self.mj.__version__} · CPU",
            solver=self.solver,
            topology="nodes",
            time_s=float(self.data.time),
            step_wall_seconds=self.step_seconds,
            real_time_factor=0.01 / self.step_seconds if self.step_seconds else None,
            target=self.target,
            metrics=metrics,
            image=base64.b64encode(stream.getvalue()).decode(),
        )

    def detailed_snapshot(self):
        from .native_snapshot import render_native_snapshot

        if self.mode not in ("cloth", "cloth-grip", "fiber", "panda-cloth", "laundry-cloth"):
            raise ValueError("Detailed material snapshots support cloth and circular cord views.")
        result = self.frame()
        result.update(
            render_native_snapshot(
                self.model, self.data, self.renderer, circular_rods=self.mode == "fiber"
            )
        )
        return result

    def close(self):
        self.renderer.close()
