"""Private CAD tap / finite native DFSPH inlet experiment.

The inlet is a declared boundary condition driven by measured native valve
position. Internal pipe pressure, calibrated tap flow and room integration
remain unqualified. Already emitted water is never recycled or repositioned.
"""

import hashlib
import importlib.metadata
import os
from pathlib import Path

import numpy as np

from .cad_joint_dynamics import bind_cad_joint_dynamics, native_joint_efforts
from .cad_urdf import source_mesh_urdf
from .finite_liquid_inlet import FiniteLiquidInlet
from .liquid_properties import WATER_20C
from .liquid_quality import liquid_solver_metrics

ROOT = Path(__file__).resolve().parents[2]


def outlet_frame():
    """End tangent of the declared CAD spout arc, in the sink asset frame."""
    start, middle, end = np.array([[0.3, 1.06], [0.21, 1.22], [0.1, 1.16]])
    center = np.linalg.solve(
        2 * np.array([middle - start, end - start]),
        [middle @ middle - start @ start, end @ end - start @ start],
    )
    radial = end - center
    tangent = np.array([-radial[1], radial[0]])
    if tangent @ (end - middle) < 0:
        tangent = -tangent
    tangent /= np.linalg.norm(tangent)
    return np.array([0.12, *end]), np.array([0, *tangent])


class UtilitySinkFlow:
    def __init__(self, output):
        import genesis as gs

        if importlib.metadata.version("genesis-world") != "1.5.0":
            raise ValueError("The finite sink inlet requires isolated Genesis 1.5.0")
        self.gs, self.output = gs, Path(output)
        self.folder = ROOT / "runs/asset-candidates/cad-utility-sink-v2"
        xml, self.asset = source_mesh_urdf(
            self.folder,
            efforts={"sink-door": 14.0, "sink-tap": 1.2},
            speeds={"sink-door": 0.5, "sink-tap": 0.8},
        )
        self.model_path = self.output / "source-sink.urdf"
        self.model_path.write_text(xml + "\n")
        self.position, self.direction = outlet_frame()
        import trimesh

        self.contact_meshes = []
        for name in ("sink-rounded-bowl", "sink-curved-spout"):
            part = next(p for p in self.asset["parts"] if p["name"] == name)
            mesh = trimesh.load(self.folder / part["mesh"], force="mesh", process=False)
            mesh.merge_vertices(merge_tex=True, merge_norm=True)
            if not mesh.is_watertight:
                raise ValueError("The native flow boundary needs closed source solid meshes")
            self.contact_meshes.append(mesh)
        self.particle_size, self.dt, self.substeps = 0.004, 0.01, 20
        self.liquid = WATER_20C
        gs.init(
            backend=gs.cpu,
            logging_level="warning",
            seed=37,
            performance_mode=os.environ.get("ROBOSCENARIO_MATERIAL_PERFORMANCE") == "1",
        )
        self.scene = gs.Scene(
            sim_options=gs.options.SimOptions(dt=self.dt, substeps=self.substeps),
            sph_options=gs.options.SPHOptions(
                particle_size=self.particle_size,
                max_density_error_percent=0.1,
                lower_bound=(-0.6, -0.6, -0.1),
                upper_bound=(0.6, 0.6, 1.6),
            ),
            show_viewer=False,
        )
        rigid = gs.materials.Rigid(
            coup_friction=0.1, coup_softness=0.001, sdf_cell_size=0.002, sdf_max_res=512
        )
        self.fixture = self.scene.add_entity(
            gs.morphs.URDF(
                file=str(self.model_path.resolve()),
                fixed=True,
                convexify=False,
                decimate=False,
                watertighten=None,
            ),
            material=rigid,
        )
        self.scene.add_entity(
            gs.morphs.Cylinder(pos=(0, 0, 0.794), radius=0.032, height=0.016, fixed=True),
            material=rigid,
            surface=gs.surfaces.Default(color=(0.12, 0.12, 0.12)),
        )
        self.emitter = self.scene.add_emitter(
            max_particles=4096,
            material=gs.materials.SPH.Liquid(**self.liquid.genesis_sph_parameters()),
            surface=gs.surfaces.Default(color=(0.12, 0.47, 0.65), smooth=True),
        )
        self.scene.build()
        self.native_contact_triangles = sum(len(geom.trimesh.faces) for geom in self.fixture.geoms)
        expected_triangles = sum(part["faces"] for part in self.asset["parts"])
        if self.native_contact_triangles != expected_triangles:
            raise ValueError("Native sink contact import changed the full source triangle count")
        masses = self.fixture.get_links_mass().detach().cpu().numpy().reshape(-1)
        for link in self.asset["links"]:
            index = int(self.fixture.get_link(link["name"]).idx_local)
            if not np.isclose(masses[index], link["mass_kg"], rtol=1e-5):
                raise ValueError("Native sink link mass differs from the source CAD assembly")
        if self.fixture.n_dofs != 2:
            raise ValueError("Retain the sink cabinet and valve native hinges")
        self.tap = int(self.fixture.get_joint("sink-tap_joint").dof_idx_local)
        self.door = int(self.fixture.get_joint("sink-door_joint").dof_idx_local)
        self.kp, self.kv = np.zeros(2), np.zeros(2)
        self.kp[self.door], self.kv[self.door] = 90, 18
        self.kp[self.tap], self.kv[self.tap] = 2, 0.2
        self.fixture.set_dofs_kp(self.kp)
        self.fixture.set_dofs_kv(self.kv)
        limits = np.zeros(2)
        limits[self.door], limits[self.tap] = 14, 1.2
        self.fixture.set_dofs_force_range(-limits, limits)
        self.joint_dynamics = bind_cad_joint_dynamics(self.fixture, self.asset)
        self.inlet = FiniteLiquidInlet(
            self.emitter,
            diameter=0.028,
            particle_size=self.particle_size,
            dt=self.dt,
            max_speed=0.12,
        )
        self.solver = self.scene.sim.sph_solver
        viscosity = self.liquid.kinematic_viscosity_m2_s
        self.viscosity_timestep_limit = 0.01 * self.solver._support_radius**2 / viscosity
        if self.solver.substep_dt > self.viscosity_timestep_limit:
            raise ValueError("Native liquid substep exceeds the pinned solver's viscosity limit")
        self.water = self.emitter._entity
        self.goal = self.target = 0.0
        self.maximum = next(link for link in self.asset["links"] if link["name"] == "sink-tap")[
            "joint"
        ]["range"][1]
        self.ticks, self.peak_control_effort, self.peak_transmitted_effort = 0, 0.0, 0.0
        self.emitted_particles = 0

    def valve_fraction(self):
        q = float(self.fixture.get_dofs_position().detach().cpu().numpy().reshape(-1)[self.tap])
        return float(np.clip(q / self.maximum, 0, 1))

    def set_open(self, opened):
        if type(opened) is not bool:
            raise ValueError("Choose a native valve open/close target")
        self.goal = 0.97 * self.maximum if opened else 0.0

    def advance(self, ticks=1):
        for _ in range(ticks):
            self.target += float(np.clip(self.goal - self.target, -0.8 * self.dt, 0.8 * self.dt))
            targets = np.zeros(2)
            targets[self.tap] = self.target
            self.fixture.control_dofs_position(targets)
            fraction = self.valve_fraction()
            produced = self.inlet.emit(
                speed=0.12 * fraction if fraction > 0.02 else 0.0,
                position=(self.position + self.direction * self.particle_size / 2).tolist(),
                direction=self.direction.tolist(),
            )
            self.emitted_particles += produced
            self.scene.step()
            control, transmitted = native_joint_efforts(self.fixture)
            self.peak_control_effort = max(self.peak_control_effort, float(abs(control[self.tap])))
            self.peak_transmitted_effort = max(
                self.peak_transmitted_effort, float(abs(transmitted[self.tap]))
            )
            if abs(control[self.tap]) > 1.20001:
                raise RuntimeError("Native valve controller exceeded its authored torque limit")
            self.ticks += 1

    def particles(self):
        active = self.solver.sph_state.particles.is_active.to_numpy().reshape(-1).astype(bool)
        points = self.water.get_particles_pos().detach().cpu().numpy().reshape(-1, 3)
        masses = self.solver.sph_info.particles.mass.to_numpy().reshape(-1)
        return points[active], masses[active]

    def metrics(self, *, exact_surface=False):
        points, masses = self.particles()
        finite = bool(np.isfinite(points).all() and np.isfinite(masses).all())
        inflight = points[:, 2] > 0.92
        contained = (
            (abs(points[:, 0]) <= 0.24 + 1e-6)
            & (abs(points[:, 1]) <= 0.28 + 1e-6)
            & (points[:, 2] >= 0.797)
            & ~inflight
        )
        spilled = ~inflight & ~contained
        result = dict(
            time_s=self.ticks * self.dt,
            valve_fraction=self.valve_fraction(),
            target_rad=self.target,
            peak_valve_control_effort_nm=self.peak_control_effort,
            peak_valve_transmitted_effort_nm=self.peak_transmitted_effort,
            emitted_particles=self.emitted_particles,
            active_particles=len(points),
            active_mass_kg=float(masses.sum()),
            nominal_emitted_mass_kg=self.emitted_particles
            * self.particle_size**3
            * self.liquid.density_kg_m3,
            contained_mass_kg=float(masses[contained].sum()),
            inflight_mass_kg=float(masses[inflight].sum()),
            spilled_mass_kg=float(masses[spilled].sum()),
            inlet_exhausted=self.inlet.exhausted,
            inlet_cursor=self.inlet.used_particles,
            finite=finite,
            below_bowl_solid=int((points[:, 2] < 0.775).sum()),
            solver_quality=liquid_solver_metrics(self.solver, self.ticks * self.dt)
            if len(points)
            else None,
        )
        if exact_surface and len(points):
            from .mesh_penetration import maximum_source_penetration

            result["independent_source_penetration_m"] = [
                maximum_source_penetration(mesh, points) for mesh in self.contact_meshes
            ]
        return result

    def provenance(self):
        return dict(
            source_sink_manifest_sha256=hashlib.sha256(
                (self.folder / "manifest.json").read_bytes()
            ).hexdigest(),
            source_urdf_sha256=hashlib.sha256(self.model_path.read_bytes()).hexdigest(),
            source_visual_triangles=sum(p["faces"] for p in self.asset["parts"]),
            native_joint_dynamics=self.joint_dynamics,
            torque_limit_quantity="Clamped native controller output; transmitted effort also includes passive and armature loads",
            geometry_decimated=False,
            automatic_watertight_wrapping=False,
            native_contact_triangles=self.native_contact_triangles,
            contact_representation="Full source CAD meshes; independent Genesis qualification required",
            particle_size_m=self.particle_size,
            native_substep_s=self.dt / self.substeps,
            liquid_si_properties=self.liquid.describe(),
            viscosity_timestep_limit_s=self.viscosity_timestep_limit,
            outlet_position_m=self.position.tolist(),
            outlet_direction=self.direction.tolist(),
            maximum_inlet_speed_m_s=0.12,
            flow_law="Authored inlet speed scaled by measured valve fraction above 2%; internal pipe pressure is not simulated",
            native_particle_recycling=False,
            scope="Private standalone CAD sink actuation and finite native inlet. No current-room, calibrated flow or robot pouring qualification.",
            generated_episodes=0,
            recording=False,
        )
