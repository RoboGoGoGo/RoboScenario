"""Private DFSPH contact trial using the current CAD utility sink's full bowl.

This is a static asset-coupling experiment, not flowing tap water, a replacement
room, two-engine coupling or qualified robot pouring. No episodes are recorded.
"""

import hashlib
import importlib.metadata
import os
from pathlib import Path

import numpy as np

from .cad_assembly import read_asset
from .liquid_quality import liquid_solver_metrics

ROOT = Path(__file__).resolve().parents[2]


class UtilitySinkLiquid:
    def __init__(self, *, particle_size=0.012, substep=0.002, fill="pool"):
        if particle_size not in (0.008, 0.012) or substep not in (0.001, 0.002):
            raise ValueError("Choose a declared sink contact resolution and timestep")
        if fill not in ("pool", "drop-block"):
            raise ValueError("Choose static pool containment or the retained splash trial")
        self.fill = fill
        self.fill_position = (0, 0, 0.8275) if fill == "pool" else (0, 0, 0.99)
        self.fill_size = (0.384, 0.432, 0.048) if fill == "pool" else (0.192, 0.192, 0.144)
        import genesis as gs
        import trimesh

        if importlib.metadata.version("genesis-world") != "1.5.0":
            raise ValueError("The sink trial requires the isolated Genesis 1.5.0 profile")
        self.gs = gs
        self.folder = ROOT / "runs/asset-candidates/cad-utility-sink-v2"
        self.asset = read_asset(self.folder)
        part = next(p for p in self.asset["parts"] if p["name"] == "sink-rounded-bowl")
        self.mesh_path = self.folder / part["mesh"]
        self.mesh = trimesh.load(self.mesh_path, force="mesh", process=False)
        # CAD OBJ exports duplicate coincident vertices at face seams. Weld
        # those indices for independent inside/outside queries, preserving
        # every triangle and the full source geometry consumed by Genesis.
        self.mesh.merge_vertices(merge_tex=True, merge_norm=True)
        if not self.mesh.is_watertight or not np.allclose(
            self.mesh.extents[:2], [0.6, 0.72], atol=0.002
        ):
            raise ValueError("Keep the checked closed enamel solid and open bowl cavity in metres")
        gs.init(
            backend=gs.cpu,
            logging_level="warning",
            seed=37,
            performance_mode=os.environ.get("ROBOSCENARIO_MATERIAL_PERFORMANCE") == "1",
        )
        self.scene = gs.Scene(
            sim_options=gs.options.SimOptions(dt=0.01, substeps=round(0.01 / substep)),
            sph_options=gs.options.SPHOptions(
                particle_size=particle_size,
                max_density_error_percent=0.1,
                lower_bound=(-0.6, -0.6, -0.1),
                upper_bound=(0.6, 0.6, 1.6),
            ),
            show_viewer=False,
        )
        self.sink = self.scene.add_entity(
            gs.morphs.Mesh(file=str(self.mesh_path), fixed=True, convexify=False, decimate=False),
            material=gs.materials.Rigid(
                coup_friction=0.1, coup_softness=0.001, sdf_cell_size=0.004, sdf_max_res=256
            ),
            surface=gs.surfaces.Default(color=(0.9, 0.9, 0.85), smooth=True),
        )
        # The CAD bowl has a real 28 mm radius drain opening. A declared
        # physical stopper, rather than an invisible fluid boundary, seals
        # this static closed-drain containment experiment.
        self.scene.add_entity(
            gs.morphs.Cylinder(pos=(0, 0, 0.794), radius=0.032, height=0.016, fixed=True),
            material=gs.materials.Rigid(coup_friction=0.1, coup_softness=0.001),
            surface=gs.surfaces.Default(color=(0.12, 0.12, 0.12)),
        )
        self.water = self.scene.add_entity(
            gs.morphs.Box(pos=self.fill_position, size=self.fill_size),
            material=gs.materials.SPH.Liquid(mu=0.001),
            surface=gs.surfaces.Default(color=(0.12, 0.47, 0.65), smooth=True),
        )
        self.scene.build()
        self.solver = self.scene.sim.sph_solver
        self.ticks = 0
        self.particle_size, self.substep = particle_size, substep
        self.initial_count = len(self.points())
        self.initial_mass = self.mass()

    def points(self):
        return self.water.get_particles_pos().detach().cpu().numpy().reshape(-1, 3)

    def mass(self):
        active = self.solver.sph_state.particles.is_active.to_numpy().reshape(-1).astype(bool)
        mass = self.solver.sph_info.particles.mass.to_numpy().reshape(-1)
        return float(mass[active].sum())

    def advance(self, ticks=10):
        for _ in range(ticks):
            self.scene.step()
            self.ticks += 1

    def metrics(self, *, exact_surface=False):
        points = self.points()
        finite = bool(np.isfinite(points).all())
        result = dict(
            time_s=self.ticks * 0.01,
            finite=finite,
            particles=len(points),
            active_mass_kg=self.mass(),
            initial_mass_kg=self.initial_mass,
            bounds_m=[points.min(0).tolist(), points.max(0).tolist()],
            below_bowl_floor=int((points[:, 2] < 0.775).sum()),
            outside_bowl_footprint=int(
                ((abs(points[:, 0]) > 0.3) | (abs(points[:, 1]) > 0.36)).sum()
            ),
            solver_quality=liquid_solver_metrics(self.solver, self.ticks * 0.01),
        )
        if exact_surface:
            import trimesh

            # Independent triangle-surface query at current advected poses;
            # positive distance means inside the watertight enamel solid.
            distance = trimesh.proximity.signed_distance(self.mesh, points)
            radial = np.linalg.norm(points[:, :2], axis=1) - 0.032
            vertical = abs(points[:, 2] - 0.794) - 0.008
            q = np.column_stack((radial, vertical))
            stopper = -(np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0))
            result["independent_surface_check"] = dict(
                max_inside_enamel_m=float(max(0, distance.max())),
                max_inside_stopper_m=float(max(0, stopper.max())),
                particles_inside_enamel=int((distance > 0).sum()),
                sample_phase="current_advected_particle_positions",
                finite=bool(np.isfinite(distance).all()),
            )
        return result

    def provenance(self):
        return dict(
            sink_manifest_sha256=hashlib.sha256(
                (self.folder / "manifest.json").read_bytes()
            ).hexdigest(),
            full_bowl_mesh_sha256=hashlib.sha256(self.mesh_path.read_bytes()).hexdigest(),
            visual_decimation=False,
            contact_convexification=False,
            particle_size_m=self.particle_size,
            substep_s=self.substep,
            sdf_cell_size_m=0.004,
            sdf_max_res=256,
            coupling_softness_m=0.001,
            physical_drain_stopper=dict(
                position_m=[0, 0, 0.794], radius_m=0.032, height_m=0.016, fixed=True
            ),
            fill=self.fill,
            source_fill_position_m=list(self.fill_position),
            source_fill_size_m=list(self.fill_size),
            source_fill_volume_m3=float(np.prod(self.fill_size)),
            scope="Static full CAD bowl with native DFSPH liquid contact. Drain is closed. No faucet emission, room integration, cloth coupling or robot pouring qualification.",
            generated_episodes=0,
            recording=False,
        )
