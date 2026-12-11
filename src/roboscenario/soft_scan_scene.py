"""Experimental volumetric elasticity with the complete original scanned skin.

Separate from the qualified rigid room profile. Material constants are authored
and uncalibrated. A driven platen tests deformation; it is not a robot grasp.
"""

import hashlib
import itertools
import json
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from .tetra_geometry import signed_tet_determinants


def numbers(values):
    return " ".join(format(float(x), ".17g") for x in np.asarray(values).ravel())


class SoftScanScene:
    def __init__(self, folder=None, *, dof="trilinear", cells=(1, 1, 1), timestep=0.001):
        import mujoco

        if mujoco.__version__ != "4.1.0":
            raise ValueError(
                "This experimental elastic scan uses the isolated MuJoCo 4.1.0 runtime."
            )
        if dof not in ("full", "trilinear", "quadratic"):
            raise ValueError("Choose full, trilinear or quadratic native elastic coordinates.")
        if len(cells) != 3 or any(type(n) is not int or not 1 <= n <= 6 for n in cells):
            raise ValueError("Choose one to six interpolation cells per axis.")
        if timestep not in (0.001, 0.0005, 0.00025):
            raise ValueError("Choose a declared 1, 0.5 or 0.25 ms native timestep.")
        self.cells, self.timestep = tuple(cells), timestep
        self.mj = mujoco
        self.folder = Path(
            folder
            or Path(__file__).resolve().parents[2] / "runs/asset-candidates/teddy-soft-volume-v3"
        )
        self.manifest = manifest = json.loads((self.folder / "manifest.json").read_text())
        for name, expected in manifest["files"].items():
            if (
                Path(name).name != name
                or hashlib.sha256((self.folder / name).read_bytes()).hexdigest() != expected
            ):
                raise ValueError("Elastic scan candidate bytes changed: " + name)
        with np.load(self.folder / "physics.npz", allow_pickle=False) as physical:
            self.nodes, self.elements = physical["nodes"].copy(), physical["elements"].copy()
        with np.load(self.folder / "skin.npz", allow_pickle=False) as skin:
            self.skin = {key: skin[key].copy() for key in skin.files}
        source = Path(manifest["source_folder"])
        if (
            hashlib.sha256((source / "manifest.json").read_bytes()).hexdigest()
            != manifest["source_manifest_sha256"]
        ):
            raise ValueError("The original scanned material identity changed.")
        original = json.loads((source / "manifest.json").read_text())
        if (
            hashlib.sha256((source / "texture.png").read_bytes()).hexdigest()
            != original["files"]["texture.png"]
        ):
            raise ValueError("The original 4K scan texture changed.")
        self.offset = np.array([0, 0, 0.85])
        self.dof = dof
        xml = self.build(source)
        started = time.monotonic()
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.data = mujoco.MjData(self.model)
        mujoco.mj_forward(self.model, self.data)
        self.compile_seconds = time.monotonic() - started
        self.model_xml = xml
        self.rest = self.nodes[self.elements]
        self.rest_determinants = np.linalg.det(
            np.transpose(self.rest[:, :3] - self.rest[:, 3, None], (0, 2, 1))
        )
        self.minimum_native_tet_volume_ratio = 1.0
        self.maximum_native_tet_volume_ratio = 1.0
        self.renderer = None

    def build(self, source):
        root = ET.fromstring("""<mujoco model="Original scanned elastic body candidate">
          <option timestep=".001" integrator="discrete" iterations="100" tolerance="1e-8" jacobian="sparse"/>
          <size memory="512M"/>
          <visual><global offwidth="768" offheight="512"/><headlight ambient=".3 .3 .3" diffuse=".7 .7 .7"/></visual>
          <asset/><worldbody>
            <light pos=".5 -.5 2" dir="-.2 .2 -1" diffuse=".9 .9 .9"/>
            <geom name="floor" type="plane" size="2 2 .1" rgba=".5 .48 .43 1"/>
            <geom name="worktop" type="box" pos="0 0 .77" size=".4 .4 .05" rgba=".42 .30 .20 1" friction=".7 .01 .001"/>
            <body name="platen" pos="0 0 1.12">
              <joint name="press" type="slide" axis="0 0 -1" range="0 .25" damping="2"/>
              <geom name="compression_pad" type="box" size=".08 .10 .01" mass=".25" rgba=".2 .26 .28 .55" friction=".7 .01 .001"/>
            </body>
          </worldbody><actuator><position joint="press" kp="500" kv="12" ctrlrange="0 .25" forcerange="-5 5"/></actuator>
          <deformable/></mujoco>""")
        assets, world = root.find("asset"), root.find("worldbody")
        root.find("option").set("timestep", str(self.timestep))
        ET.SubElement(
            assets, "texture", name="original_scan", type="2d", file=str(source / "texture.png")
        )
        ET.SubElement(
            assets, "material", name="original_scan", texture="original_scan", specular=".05"
        )
        flex = ET.SubElement(
            world,
            "flexcomp",
            name="soft_scan",
            type="direct",
            dim="3",
            dof=self.dof,
            point=numbers(self.nodes),
            element=" ".join(map(str, self.elements.ravel())),
            pos=numbers(self.offset),
            radius=".0015",
            mass=".24",
            rgba=".6 .6 .6 0",
        )
        ET.SubElement(flex, "elasticity", young="10000", poisson=".25", damping=".01")
        ET.SubElement(
            flex,
            "contact",
            selfcollide="auto",
            condim="3",
            friction=".7 .01 .001",
            solref=".004 1",
            solimp=".99 .999 .0001",
        )
        if self.dof == "quadratic":
            flex.set("cellcount", " ".join(map(str, self.cells)))
            provisional = self.mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
            native = self.mj.MjData(provisional)
            self.mj.mj_forward(provisional, native)
            bodies = sorted(set(int(b) for b in provisional.flex_nodebodyid if b > 0))
            positions = native.xpos[bodies].copy()
            original = native.qpos.copy()
            rest = native.flexvert_xpos.copy()
            basis = []
            for body in bodies:
                joint = int(provisional.body_jntadr[body])
                if not np.array_equal(provisional.jnt_axis[joint], [1, 0, 0]):
                    raise ValueError("Skin binding expects native world-axis flex translations.")
                native.qpos[:] = original
                native.qpos[provisional.jnt_qposadr[joint]] += 0.001
                self.mj.mj_kinematics(provisional, native)
                self.mj.mj_flex(provisional, native)
                response = (native.flexvert_xpos - rest) / 0.001
                if np.max(abs(response[:, 1:])) > 1e-8:
                    raise ValueError("The native flex translation has unexpected axis coupling.")
                basis.append(response[:, 0])
            basis = np.asarray(basis).T
            if np.max(abs(basis.sum(1) - 1)) > 1e-7:
                raise ValueError("The quadratic volume includes a world-bound physical influence.")
            weights = np.einsum("vkn,vk->vn", basis[self.skin["node_ids"]], self.skin["weights"])
            weights[abs(weights) < 1e-12] = 0
            weights /= weights.sum(1, keepdims=True)
            bindings = np.broadcast_to(np.arange(len(bodies)), weights.shape)
            bone_names = [provisional.body(b).name for b in bodies]
            self.grid_reweighted_vertices = 0
        elif self.dof == "trilinear":
            flex.set("cellcount", " ".join(map(str, self.cells)))
            provisional = self.mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
            native = self.mj.MjData(provisional)
            self.mj.mj_forward(provisional, native)
            bodies = [
                b
                for b in range(provisional.nbody)
                if (provisional.body(b).name or "").startswith("soft_scan_")
            ]
            positions = native.xpos[bodies].copy()
            axes = [np.unique(np.round(positions[:, k], 10)) for k in range(3)]
            if [len(a) for a in axes] != [n + 1 for n in self.cells]:
                raise ValueError("Unexpected native trilinear interpolation grid.")
            lookup = {tuple(np.round(p, 10)): i for i, p in enumerate(positions)}
            points = self.skin["vertices"] + self.offset
            lower, fractions = [], []
            for k, axis in enumerate(axes):
                index = np.clip(np.searchsorted(axis, points[:, k]) - 1, 0, len(axis) - 2)
                lower.append(index)
                fractions.append(
                    np.clip((points[:, k] - axis[index]) / (axis[index + 1] - axis[index]), 0, 1)
                )
            bindings, weights = [], []
            for corner in itertools.product((0, 1), repeat=3):
                coordinates = np.column_stack([axes[k][lower[k] + corner[k]] for k in range(3)])
                bindings.append([lookup.get(tuple(row), -1) for row in coordinates])
                weights.append(
                    np.prod(
                        [fractions[k] if corner[k] else 1 - fractions[k] for k in range(3)], axis=0
                    )
                )
            bindings, weights = np.asarray(bindings).T, np.asarray(weights).T
            weights[bindings < 0] = 0
            totals = weights.sum(1)
            self.grid_reweighted_vertices = int(np.sum(totals < 1 - 1e-8))
            unsupported = totals < 1e-12
            if np.any(unsupported):
                from scipy.spatial import cKDTree

                distance, ids = cKDTree(positions).query(points[unsupported], k=4)
                nearby = 1 / np.maximum(distance, 1e-8) ** 2
                nearby /= nearby.sum(1, keepdims=True)
                bindings[unsupported, :4] = ids
                weights[unsupported] = 0
                weights[unsupported, :4] = nearby
                totals[unsupported] = 1
            weights /= totals[:, None]
            bone_names = [provisional.body(b).name for b in bodies]
        else:
            self.grid_reweighted_vertices = 0
            bindings, weights = self.skin["node_ids"], self.skin["weights"]
            positions = self.nodes + self.offset
            bone_names = [f"soft_scan_{n}" for n in range(len(self.nodes))]
        uv = self.skin["uv"].copy()
        # Trimesh's OBJ UV arrays use image-top coordinates; MuJoCo's native
        # skin uses OpenGL V. This conversion matches the direct OBJ importer.
        uv[:, 1] = 1 - uv[:, 1]
        skin = ET.SubElement(
            root.find("deformable"),
            "skin",
            name="original_scan_skin",
            material="original_scan",
            vertex=numbers(self.skin["vertices"] + self.offset),
            texcoord=numbers(uv),
            face=" ".join(map(str, self.skin["faces"].ravel())),
            rgba="1 1 1 1",
            group="1",
        )
        for node, name in enumerate(bone_names):
            vertices, corners = np.nonzero((bindings == node) & (weights != 0))
            if not len(vertices):
                continue
            ET.SubElement(
                skin,
                "bone",
                body=name,
                bindpos=numbers(positions[node]),
                bindquat="1 0 0 0",
                vertid=" ".join(map(str, vertices)),
                vertweight=numbers(weights[vertices, corners]),
            )
        for name, eye, target in (
            ("scene", [0.65, -0.75, 1.3], [0, 0, 0.89]),
            ("material", [0.32, -0.4, 1.16], [0, 0, 0.9]),
        ):
            z = np.asarray(eye) - target
            z /= np.linalg.norm(z)
            x = np.cross([0, 0, 1], z)
            x /= np.linalg.norm(x)
            y = np.cross(z, x)
            ET.SubElement(
                world, "camera", name=name, pos=numbers(eye), xyaxes=numbers(np.r_[x, y]), fovy="45"
            )
        return ET.tostring(root, encoding="unicode")

    def metrics(self):
        tetra = self.data.flexvert_xpos[self.elements]
        determinants = signed_tet_determinants(tetra)
        ratios = determinants / self.rest_determinants
        points = self.data.flexvert_xpos
        center = (abs(self.nodes[:, 0]) < 0.07) & (abs(self.nodes[:, 1]) < 0.09)
        pad = self.model.geom("compression_pad").id
        press_force = 0.0
        nodes = self.model.flex_nodebodyid if self.dof != "full" else self.model.flex_vertbodyid
        movable = np.unique(nodes[nodes > 0])
        force = np.empty(6)
        for index, contact in enumerate(self.data.contact[: self.data.ncon]):
            if pad in contact.geom and np.any(contact.flex >= 0):
                self.mj.mj_contactForce(self.model, self.data, index, force)
                press_force += max(0.0, float(force[0]))
        return dict(
            time_s=float(self.data.time),
            runtime=self.mj.__version__,
            dof=self.dof,
            interpolation_cells=list(self.cells) if self.dof != "full" else None,
            timestep_s=self.timestep,
            physical_nodes=len(self.nodes),
            native_body_mass_kg=float(self.model.body_mass[movable].sum()),
            dynamic_dofs=int(self.model.nv - 1),
            visual_grid_reweighted_vertices=self.grid_reweighted_vertices,
            tetrahedra=len(self.elements),
            full_visual_triangles=len(self.skin["faces"]),
            texture_size=self.manifest["texture_size"],
            height_m=float(np.ptp(points[:, 2])),
            central_height_m=float(np.ptp(points[center, 2])),
            platen_contact_force_N=press_force,
            minimum_height_m=float(points[:, 2].min()),
            minimum_tet_volume_ratio=float(ratios.min()),
            maximum_tet_volume_ratio=float(ratios.max()),
            inverted_tetrahedra=int(np.sum(ratios <= 0)),
            native_warnings=[
                self.mj.mjtWarning(i).name
                for i, warning in enumerate(self.data.warning)
                if warning.number
            ],
            finite=bool(
                np.isfinite(self.data.qpos).all()
                and np.isfinite(self.data.qvel).all()
                and np.isfinite(self.data.ctrl).all()
                and np.isfinite(ratios).all()
            ),
            pinned_nodes=int(np.sum(nodes == 0)),
            object_assistance=bool(self.data.xfrc_applied.any() or self.data.qfrc_applied.any()),
            physical_calibration=False,
            recording=False,
        )

    def step(self, n=1):
        if type(n) is not int or not 1 <= n <= 10:
            raise ValueError("Choose one to ten native steps.")
        for _ in range(n):
            self.mj.mj_step(self.model, self.data)
            if self.data.xfrc_applied.any() or self.data.qfrc_applied.any():
                raise RuntimeError("Object assistance is not permitted.")
            metrics = self.metrics()
            self.minimum_native_tet_volume_ratio = min(
                self.minimum_native_tet_volume_ratio, metrics["minimum_tet_volume_ratio"]
            )
            self.maximum_native_tet_volume_ratio = max(
                self.maximum_native_tet_volume_ratio, metrics["maximum_tet_volume_ratio"]
            )
            if (
                not metrics["finite"]
                or metrics["native_warnings"]
                or metrics["inverted_tetrahedra"]
            ):
                raise RuntimeError("The elastic volume became invalid during a native substep.")
        return metrics

    def render(self, camera="material"):
        if self.renderer is None:
            self.renderer = self.mj.Renderer(self.model, height=512, width=768)
        self.renderer.update_scene(self.data, camera=camera)
        return self.renderer.render().copy()

    def close(self):
        if self.renderer is not None:
            self.renderer.close()
