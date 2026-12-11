"""Interactive cloth and liquid qualification fixtures. No episode recording.

Fixtures use native joint actuators. Cloth and liquid remain independent solver
state; there are no particle pins, imposed particle trajectories or attachments.
"""

import argparse
import base64
import contextlib
import io
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path
from xml.etree import ElementTree as ET


def cloth_mesh(path, n=33, width=0.40):
    with path.open("w") as f:
        for j in range(n):
            for i in range(n):
                f.write(f"v {(i / (n - 1) - 0.5) * width} {(j / (n - 1) - 0.5) * width} 0\n")
                f.write(f"vt {i / (n - 1)} {j / (n - 1)}\n")
        for j in range(n - 1):
            for i in range(n - 1):
                a = j * n + i + 1
                for face in ((a, a + 1, a + n + 1), (a, a + n + 1, a + n)):
                    f.write("f " + " ".join(f"{v}/{v}" for v in face) + "\n")


def vessel_mesh(path, radius, height, thickness=0.012, n=128):
    """Closed wall volume with an open interior, for non-convex liquid contact."""
    rings = (
        (radius, 0),
        (radius, height),
        (radius - thickness, height),
        (radius - thickness, thickness),
    )
    with path.open("w") as f:
        for r, z in rings:
            for i in range(n):
                angle = 2 * math.pi * i / n
                f.write(f"v {r * math.cos(angle)} {r * math.sin(angle)} {z}\n")
        for ring in range(3):
            for i in range(n):
                a = ring * n + i + 1
                b = ring * n + (i + 1) % n + 1
                f.write(f"f {a} {b} {b + n}\nf {a} {b + n} {a + n}\n")
        f.write(f"v 0 0 0\nv 0 0 {thickness}\n")
        for i in range(n):
            a = i + 1
            b = (i + 1) % n + 1
            f.write(f"f {4 * n + 1} {b} {a}\nf {4 * n + 2} {a + 3 * n} {b + 3 * n}\n")


def fixture_urdf(path, *, liquid, vessel=None):
    root = ET.Element("robot", name="material_fixture")
    base = ET.SubElement(root, "link", name="base")
    # Visible fixture structure makes the constrained support mechanically
    # explicit. It participates in native rigid/material contact.
    supports = (
        [
            ((-0.18, 0.18, 0.97), 0.015, 0.30, (0, 0, 0)),
            ((-0.18, 0.1325, 1.12), 0.012, 0.095, (math.pi / 2, 0, 0)),
        ]
        if liquid
        else [((0, y, 1.11), 0.012, 0.58, (0, 0, 0)) for y in (-0.30, 0.30)]
    )
    for xyz, radius, length, rpy in supports:
        for tag in ("visual", "collision"):
            element = ET.SubElement(base, tag)
            ET.SubElement(
                element, "origin", xyz=" ".join(map(str, xyz)), rpy=" ".join(map(str, rpy))
            )
            geometry = ET.SubElement(element, "geometry")
            ET.SubElement(geometry, "cylinder", radius=str(radius), length=str(length))
    body = ET.SubElement(root, "link", name="support")
    inertia = ET.SubElement(body, "inertial")
    ET.SubElement(inertia, "mass", value="1.0")
    ET.SubElement(inertia, "inertia", ixx="0.02", iyy="0.02", izz="0.02", ixy="0", ixz="0", iyz="0")
    for tag in ("visual", "collision"):
        element = ET.SubElement(body, tag)
        ET.SubElement(
            element,
            "origin",
            xyz="0 0 -0.10" if liquid else "0 0 0",
            rpy="0 0 0" if liquid else "1.57079632679 0 0",
        )
        geometry = ET.SubElement(element, "geometry")
        if liquid:
            ET.SubElement(geometry, "mesh", filename=str(vessel))
        else:
            ET.SubElement(geometry, "cylinder", radius="0.025", length="0.5")
    joint = ET.SubElement(
        root, "joint", name="fixture_drive", type="revolute" if liquid else "prismatic"
    )
    ET.SubElement(joint, "parent", link="base")
    ET.SubElement(joint, "child", link="support")
    ET.SubElement(joint, "origin", xyz="-0.18 0 1.12" if liquid else "0 0 1.0")
    ET.SubElement(joint, "axis", xyz="0 1 0" if liquid else "0 0 1")
    ET.SubElement(
        joint, "limit", lower="0", upper="2.2" if liquid else ".25", effort="100", velocity="1"
    )
    ET.SubElement(joint, "dynamics", damping="0.2")
    path.write_text(ET.tostring(root, encoding="unicode"))


class MaterialScene:
    def __init__(self, mode, *, liquid_particle_size=0.012, liquid_fill="cylinder"):
        if mode not in ("cloth", "liquid"):
            raise ValueError("Choose cloth or liquid physics.")
        if liquid_particle_size not in (0.008, 0.012):
            raise ValueError("Choose the 8 mm candidate or 12 mm liquid profile.")
        if liquid_fill not in ("cylinder", "matched-block"):
            raise ValueError("Choose the existing cylinder or matched-volume diagnostic fill.")
        import genesis as gs
        import numpy as np

        self.gs, self.np, self.mode = gs, np, mode
        self.liquid_particle_size = liquid_particle_size
        self.camera_mode = "scene"
        self.temp = tempfile.TemporaryDirectory(prefix="roboscenario-material-geometry-")
        folder = Path(self.temp.name)
        self.target, self.drive_target, self.ticks, self.step_seconds = 0.0, 0.0, 0, 0.0
        self.receiver_center = (0.035, 0.0, 0.82)
        self.receiver_height = 0.18
        gs.init(
            backend=gs.cpu,
            logging_level="warning",
            seed=37,
            performance_mode=os.environ.get("ROBOSCENARIO_MATERIAL_PERFORMANCE") == "1",
        )
        self.scene = gs.Scene(
            sim_options=gs.options.SimOptions(dt=0.01, substeps=5),
            pbd_options=gs.options.PBDOptions(
                particle_size=0.012,
                lower_bound=(-1, -1, -0.1),
                upper_bound=(1, 1, 2),
                max_stretch_solver_iterations=12,
                max_bending_solver_iterations=6,
            ),
            sph_options=gs.options.SPHOptions(
                particle_size=liquid_particle_size,
                max_density_error_percent=0.1,
                lower_bound=(-1, -1, -0.1),
                upper_bound=(1, 1, 2),
                vis=gs.options.ParticleVisOptions(recon_backend="splashsurf"),
            ),
            show_viewer=False,
        )
        rigid = gs.materials.Rigid(coup_friction=0.65, coup_softness=0.001)
        self.scene.add_entity(
            gs.morphs.Plane(), material=rigid, surface=gs.surfaces.Default(color=(0.60, 0.57, 0.51))
        )
        self.scene.add_entity(
            gs.morphs.Box(pos=(0, 0.0, 0.77), size=(1.1, 0.85, 0.10), fixed=True),
            material=rigid,
            surface=gs.surfaces.Default(color=(0.52, 0.37, 0.24)),
        )
        self.scene.add_entity(
            gs.morphs.Box(pos=(0, 0.25, 0.38), size=(1.02, 0.30, 0.74), fixed=True),
            material=rigid,
            surface=gs.surfaces.Default(color=(0.30, 0.43, 0.38)),
        )
        fixture = folder / "fixture.urdf"
        if mode == "cloth":
            fixture_urdf(fixture, liquid=False)
            obj = folder / "towel.obj"
            cloth_mesh(obj)
            fabric = Path(__file__).with_name("textures") / "linen-weave.png"
            self.material = self.scene.add_entity(
                gs.morphs.Mesh(file=str(obj), pos=(0, 0, 1.10), decimate=False, convexify=False),
                material=gs.materials.PBD.Cloth(
                    rho=0.4, static_friction=0.7, kinetic_friction=0.5, air_resistance=1e-5
                ),
                surface=gs.surfaces.Default(
                    diffuse_texture=gs.textures.ImageTexture(image_path=str(fabric)),
                    double_sided=True,
                    smooth=True,
                ),
            )
            self.fixture = self.scene.add_entity(
                gs.morphs.URDF(file=str(fixture), fixed=True),
                material=rigid,
                surface=gs.surfaces.Default(color=(0.24, 0.27, 0.28)),
            )
        else:
            source = folder / "jug.obj"
            vessel_mesh(source, 0.085, 0.20)
            fixture_urdf(fixture, liquid=True, vessel=source)
            self.fixture = self.scene.add_entity(
                gs.morphs.URDF(file=str(fixture), fixed=True, convexify=False, decimate=False),
                material=rigid,
                surface=gs.surfaces.Default(color=(0.78, 0.86, 0.87), opacity=0.35, smooth=True),
            )
            receiver = folder / "bowl.obj"
            vessel_mesh(receiver, 0.14, self.receiver_height)
            self.scene.add_entity(
                gs.morphs.Mesh(
                    file=str(receiver),
                    pos=self.receiver_center,
                    fixed=True,
                    convexify=False,
                    decimate=False,
                ),
                material=rigid,
                surface=gs.surfaces.Default(color=(0.89, 0.88, 0.82), opacity=0.55, smooth=True),
            )
            fill = (
                gs.morphs.Box(pos=(-0.18, 0, 1.10), size=(0.096, 0.096, 0.12))
                if liquid_fill == "matched-block"
                else gs.morphs.Cylinder(pos=(-0.18, 0, 1.10), radius=0.058, height=0.12)
            )
            self.material = self.scene.add_entity(
                fill,
                material=gs.materials.SPH.Liquid(mu=0.001),
                surface=gs.surfaces.Default(color=(0.12, 0.47, 0.65), smooth=True),
            )
        self.camera = self.scene.add_camera(
            res=(768, 512), pos=(1.4, -1.9, 1.65), lookat=(0, 0, 0.98), fov=40, GUI=False
        )
        print("Building native material scene.", file=sys.stderr, flush=True)
        self.scene.build()
        self.fixture.set_dofs_kp(np.array([1200.0]))
        self.fixture.set_dofs_kv(np.array([70.0]))
        self.initial = self.particles().copy()
        if mode == "cloth":
            faces = np.asarray(self.material.mesh.faces)
            self.edges = np.unique(
                np.sort(
                    np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]])), axis=1
                ),
                axis=0,
            )
            self.lengths = np.linalg.norm(
                self.initial[self.edges[:, 0]] - self.initial[self.edges[:, 1]], axis=1
            )

    def particles(self):
        return self.material.get_particles_pos().detach().cpu().numpy().reshape(-1, 3)

    def command(self, value):
        if value == {"action": "detail"}:
            if self.mode != "liquid":
                raise ValueError("Detailed Genesis snapshots support the liquid workcell.")
            from .genesis_snapshot import render_liquid_snapshot

            result = self.frame()
            try:
                result.update(render_liquid_snapshot(self))
            except Exception as exc:
                raise ValueError("Detailed liquid rendering failed: " + str(exc)) from exc
            return result
        if set(value) == {"camera"}:
            if value["camera"] not in ("scene", "material"):
                raise ValueError("Choose the scene camera or material close-up.")
            self.camera_mode = value["camera"]
            self.camera.set_pose(
                pos=(0.7, -0.9, 1.42) if self.camera_mode == "material" else (1.4, -1.9, 1.65),
                lookat=(-0.05, 0, 1.02) if self.camera_mode == "material" else (0, 0, 0.98),
                up=(0, 0, 1),
            )
            return self.frame()
        if value == {"action": "reset"}:
            self.scene.reset()
            self.target, self.drive_target, self.ticks, self.step_seconds = 0.0, 0.0, 0, 0.0
        elif set(value) == {"target"}:
            target = value["target"]
            limit = 2.1 if self.mode == "liquid" else 0.24
            if (
                type(target) not in (int, float)
                or not math.isfinite(target)
                or not 0 <= target <= limit
            ):
                raise ValueError("Choose a valid fixture position.")
            self.target = float(target)
        elif set(value) == {"steps"}:
            self.advance(value["steps"])
        elif value != {"action": "frame"}:
            raise ValueError("Choose a material scene control.")
        return self.frame()

    def advance(self, steps):
        """Use the same bounded actuator path for live controls and diagnostics."""
        if type(steps) is not int or not 1 <= steps <= 10:
            raise ValueError("Choose one to ten native steps.")
        start = time.monotonic()
        for _ in range(steps):
            # Limit the actuator reference, never the particle state. An
            # abrupt slider change must not fling material out of a vessel
            # or kick the unpinned towel off its support.
            speed = 0.8 if self.mode == "liquid" else 0.12
            delta = max(-speed * 0.01, min(speed * 0.01, self.target - self.drive_target))
            self.drive_target += delta
            self.fixture.control_dofs_position(self.np.array([self.drive_target]))
            self.scene.step()
            self.ticks += 1
        self.step_seconds = (time.monotonic() - start) / steps

    def metrics(self):
        np = self.np
        p = self.particles()
        result = dict(
            particles=len(p),
            finite=bool(np.isfinite(p).all()),
            lowest_point_m=float(p[:, 2].min()),
            fixture_position=float(
                self.fixture.get_dofs_position().detach().cpu().numpy().reshape(-1)[0]
            ),
            actuator_reference=self.drive_target,
            retained_particle_count=bool(len(p) == len(self.initial)),
        )
        if self.mode == "cloth":
            lengths = np.linalg.norm(p[self.edges[:, 0]] - p[self.edges[:, 1]], axis=1)
            result.update(
                vertical_extent_m=float(np.ptp(p[:, 2])),
                max_edge_strain=float(np.max(abs(lengths / self.lengths - 1))),
                displacement_m=float(np.linalg.norm(p - self.initial, axis=1).mean()),
            )
        else:
            active = (
                self.material.get_particles_active().detach().cpu().numpy().reshape(-1).astype(bool)
            )
            result["active_particles"] = int(active.sum())
            result["retained_particle_count"] = bool(active.sum() == len(self.initial))
            angle = result["fixture_position"]
            c, s = math.cos(angle), math.sin(angle)
            rotation = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
            local = (p - [-0.18, 0, 1.12]) @ rotation
            source = (
                (np.linalg.norm(local[:, :2], axis=1) < 0.073)
                & (local[:, 2] > -0.088)
                & (local[:, 2] < 0.10)
            )
            inside = (
                (np.linalg.norm(p[:, :2] - self.receiver_center[:2], axis=1) < 0.128)
                & (p[:, 2] > self.receiver_center[2] + 0.012)
                & (p[:, 2] < self.receiver_center[2] + self.receiver_height)
            )
            volume = self.scene.sim.sph_solver.particle_volume * 1e6
            result.update(
                particle_spacing_m=self.liquid_particle_size,
                source_ml=float((source & active).sum() * volume),
                received_ml=float((inside & ~source & active).sum() * volume),
                outside_ml=float((~(source | inside) & active).sum() * volume),
                total_ml=float(active.sum() * volume),
            )
            if self.ticks:
                from .liquid_quality import liquid_solver_metrics

                result["solver_quality"] = liquid_solver_metrics(
                    self.scene.sim.sph_solver, self.ticks * 0.01
                )
                result["finite"] &= result["solver_quality"]["finite"]
        return result

    def frame(self):
        from PIL import Image

        from .native_snapshot import detailed_rendering_available

        metrics = self.metrics()
        if not metrics["finite"]:
            raise RuntimeError("Material physics became non-finite. Reset this scene.")
        rgb = self.camera.render(rgb=True)[0]
        stream = io.BytesIO()
        Image.fromarray(rgb).save(stream, format="JPEG", quality=90)
        return dict(
            mode=self.mode,
            camera=self.camera_mode,
            detailed_rendering=self.mode == "liquid" and detailed_rendering_available(),
            recording=False,
            backend="Genesis 1.5.0 · CPU",
            solver="PBD cloth" if self.mode == "cloth" else "DFSPH liquid",
            time_s=self.ticks * 0.01,
            step_wall_seconds=self.step_seconds,
            real_time_factor=0.01 / self.step_seconds if self.step_seconds else None,
            target=self.target,
            metrics=metrics,
            image=base64.b64encode(stream.getvalue()).decode(),
        )

    def close(self):
        self.gs.destroy()
        self.temp.cleanup()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=37)
    parser.parse_args()
    view = None
    try:
        for line in sys.stdin:
            value = json.loads(line)
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    if view is None:
                        if value["mode"] == "sewn-garment":
                            from .garment_profile import make_scene

                            view = make_scene()
                        elif value["mode"] == "soft-toy-local":
                            from .local_soft_toy_scene import LocalSoftToyScene

                            view = LocalSoftToyScene()
                        elif value["mode"] == "soft-toy":
                            from .soft_toy_scene import SoftToyScene

                            view = SoftToyScene()
                        elif value["mode"] == "laundry-cloth":
                            from .laundry_panda_cloth_scene import make_laundry_panda_cloth_scene

                            view = make_laundry_panda_cloth_scene()
                        elif value["mode"] == "panda-cloth":
                            from .panda_material_profile import make_panda_cloth_scene

                            view = make_panda_cloth_scene()
                        elif value["mode"] == "cloth-grip":
                            from .cloth_grip_scene import ClothGripScene

                            view = ClothGripScene()
                        elif value["mode"] == "cloth":
                            from .cloth_scene import ClothScene

                            view = ClothScene()
                        elif value["mode"] == "fiber":
                            from .fiber_scene import FiberScene

                            view = FiberScene()
                        elif value["mode"] == "liquid":
                            view = MaterialScene("liquid", liquid_particle_size=0.008)
                        else:
                            view = MaterialScene(value["mode"])
                        result = view.frame()
                    else:
                        result = view.command(value)
            except (ValueError, KeyError) as exc:
                result = {"error": str(exc)}
            print(json.dumps(result, allow_nan=False), flush=True)
    except Exception as exc:
        print(json.dumps({"unavailable": str(exc)}), flush=True)
    finally:
        if view is not None:
            view.close()


if __name__ == "__main__":
    main()
