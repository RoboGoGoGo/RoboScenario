"""Private finite flow using full bowl/spout surfaces and authored CAD contacts.

All visuals and CAD link inertias remain intact. Contact primitives replace
full mesh contacts only for the cabinet and handle parts. This is a new native
contact qualification, not inherited acceptance from the full-mesh experiment.
"""

import importlib.metadata
import os
from pathlib import Path

import numpy as np

from .cad_contact_urdf import cad_contact_urdf
from .cad_joint_dynamics import bind_cad_joint_dynamics
from .finite_liquid_inlet import FiniteLiquidInlet
from .liquid_properties import WATER_20C
from .utility_sink_flow import ROOT, UtilitySinkFlow, outlet_frame


class UtilitySinkCadFlow(UtilitySinkFlow):
    def __init__(self, output, *, particle_size=0.004, substep=0.0005):
        import genesis as gs
        import trimesh

        if importlib.metadata.version("genesis-world") != "1.5.0":
            raise ValueError("Use the isolated Genesis 1.5.0 contact qualification worker")
        if particle_size not in (0.001, 0.002, 0.004) or substep not in (0.00025, 0.0005):
            raise ValueError("Choose a declared native water resolution and substep")
        self.gs, self.output = gs, Path(output)
        self.folder = ROOT / "runs/asset-candidates/cad-utility-sink-v2"
        xml, self.asset, self.contact_recipe = cad_contact_urdf(
            self.folder,
            efforts={"sink-door": 14.0, "sink-tap": 1.2},
            speeds={"sink-door": 0.5, "sink-tap": 0.8},
            full_surface_parts=("sink-rounded-bowl", "sink-curved-spout"),
        )
        self.model_path = self.output / "source-sink.urdf"
        self.model_path.write_text(xml + "\n")
        self.position, self.direction = outlet_frame()
        self.contact_meshes = []
        for name in ("sink-rounded-bowl", "sink-curved-spout"):
            part = next(p for p in self.asset["parts"] if p["name"] == name)
            mesh = trimesh.load(self.folder / part["mesh"], force="mesh", process=False)
            mesh.merge_vertices(merge_tex=True, merge_norm=True)
            if not mesh.is_watertight:
                raise ValueError("Liquid source contacts require closed CAD solids")
            self.contact_meshes.append(mesh)
        self.particle_size, self.dt = particle_size, 0.01
        self.substeps = round(self.dt / substep)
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
            max_particles=4096 * round((0.004 / self.particle_size) ** 3),
            material=gs.materials.SPH.Liquid(**self.liquid.genesis_sph_parameters()),
            surface=gs.surfaces.Default(color=(0.12, 0.47, 0.65), smooth=True),
        )
        self.scene.build()
        self.native_contact_triangles = sum(len(geom.trimesh.faces) for geom in self.fixture.geoms)
        self.native_visual_triangles = sum(len(geom.trimesh.faces) for geom in self.fixture.vgeoms)
        if self.native_visual_triangles != self.contact_recipe["source_visual_triangles"]:
            raise ValueError("Native CAD contact profile changed full source visuals")
        if self.native_contact_triangles < self.contact_recipe["full_surface_triangles"]:
            raise ValueError("Full bowl/spout contact triangles were removed during native import")
        masses = self.fixture.get_links_mass().detach().cpu().numpy().reshape(-1)
        for link in self.asset["links"]:
            index = int(self.fixture.get_link(link["name"]).idx_local)
            if not np.isclose(masses[index], link["mass_kg"], rtol=1e-5):
                raise ValueError("Native CAD contact profile changed link mass")
        if self.fixture.n_dofs != 2:
            raise ValueError("Retain the cabinet and valve native hinges")
        self.tap = self.fixture.get_joint("sink-tap_joint").dofs_idx_local[0]
        self.door = self.fixture.get_joint("sink-door_joint").dofs_idx_local[0]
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
        self.viscosity_timestep_limit = (
            0.01 * self.solver._support_radius**2 / self.liquid.kinematic_viscosity_m2_s
        )
        if self.solver.substep_dt > self.viscosity_timestep_limit:
            raise ValueError("Native substep exceeds the solver viscosity limit")
        self.water = self.emitter._entity
        self.goal = self.target = 0.0
        self.maximum = next(link for link in self.asset["links"] if link["name"] == "sink-tap")[
            "joint"
        ]["range"][1]
        self.ticks, self.peak_control_effort, self.peak_transmitted_effort = 0, 0.0, 0.0
        self.emitted_particles = 0

    def provenance(self):
        return {
            **super().provenance(),
            "contact_representation": self.contact_recipe["contact_policy"],
            "contact_recipe": self.contact_recipe,
            "native_visual_triangles": self.native_visual_triangles,
            "qualification_inherited_from_full_mesh": False,
        }
