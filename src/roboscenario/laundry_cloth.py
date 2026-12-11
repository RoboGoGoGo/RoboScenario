"""Native unpinned textile shells and read-only contact/strain measurements."""

from xml.etree import ElementTree as ET

import numpy as np

from .material_appearance import cloth_surface


def install(root, config):
    world = root.find("worldbody")
    for entry in config.get("object_placements", []):
        body = world.find("body[@name='" + entry["id"] + "']")
        if body is None:
            raise ValueError("Missing laundry object: " + entry["id"])
        body.set("pos", " ".join(map(str, entry["position_m"])))
    if not config.get("cloth"):
        return
    surface = cloth_surface()
    assets, world = root.find("asset"), root.find("worldbody")
    ET.SubElement(assets, "texture", name="laundry_terry", type="2d", file=str(surface["texture"]))
    ET.SubElement(
        assets,
        "material",
        name="laundry_terry",
        texture="laundry_terry",
        rgba="1 1 1 1",
        texrepeat=" ".join(map(str, surface["repeat"])),
        specular=".04",
    )
    for entry in config["cloth"]:
        old = world.find("body[@name='" + entry["id"] + "']")
        if old is None:
            raise ValueError("Missing textile placement: " + entry["id"])
        world.remove(old)
        body = ET.SubElement(
            world, "body", name=entry["id"], pos=" ".join(map(str, entry["position_m"]))
        )
        n = entry.get("grid", 25)
        width, depth = entry["size_m"]
        uv = " ".join(f"{i / (n - 1)} {j / (n - 1)}" for i in range(n) for j in range(n))
        flex = ET.SubElement(
            body,
            "flexcomp",
            name=entry["id"],
            type="grid",
            dim="2",
            count=f"{n} {n} 1",
            spacing=f"{width / (n - 1)} {depth / (n - 1)} .01",
            radius=".0025",
            mass=str(entry["mass_kg"]),
            material="laundry_terry",
            texcoord=uv,
        )
        ET.SubElement(
            flex,
            "elasticity",
            young="2e6",
            poisson=".3",
            thickness=".0006",
            elastic2d="bend",
            damping=".03",
        )
        ET.SubElement(
            flex, "edge", equality="true", solref="-100000000 -20000", solimp=".9999 .9999 .0001"
        )
        ET.SubElement(
            flex,
            "contact",
            selfcollide="auto",
            passive="true",
            condim="3",
            friction=".7 .01 .001",
            solref=".004 1",
            solimp=".99 .999 .0001",
        )


class Textiles:
    def __init__(self, model, data, config):
        import mujoco

        self.model, self.data = model, data
        self.records = {}
        for entry in config.get("cloth", []):
            fid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_FLEX, entry["id"])
            if fid < 0:
                raise ValueError("Missing native textile: " + entry["id"])
            first, count = int(model.flex_vertadr[fid]), int(model.flex_vertnum[fid])
            edge, count_e = int(model.flex_edgeadr[fid]), int(model.flex_edgenum[fid])
            edges = model.flex_edge[edge : edge + count_e].copy()
            if edges.max() < count:
                edges += first
            faces_start, faces_count = (
                int(model.flex_elemdataadr[fid]),
                int(model.flex_elemnum[fid]),
            )
            faces = (
                model.flex_elem[faces_start : faces_start + 3 * faces_count].reshape(-1, 3).copy()
            )
            if faces.max() < count:
                faces += first
            points = data.flexvert_xpos
            rest = np.linalg.norm(points[edges[:, 0]] - points[edges[:, 1]], axis=1)
            self.records[entry["id"]] = dict(
                entry=entry,
                fid=fid,
                first=first,
                count=count,
                edges=edges,
                rest=rest,
                faces=faces,
                body_ids=model.flex_vertbodyid[first : first + count].copy(),
            )
            bodies = self.records[entry["id"]]["body_ids"]
            if not np.all(model.body_dofnum[bodies] == 3):
                raise ValueError("Textile support accounting requires unpinned XYZ slide nodes")
            self.records[entry["id"]]["dofs"] = model.body_dofadr[bodies, None] + np.arange(3)

    def points(self, name):
        record = self.records[name]
        return self.data.flexvert_xpos[record["first"] : record["first"] + record["count"]]

    def supported(self, name, mj):
        fid = self.records[name]["fid"]
        force = np.empty(6)
        upward = 0.0
        upward_contact = False
        for index, contact in enumerate(self.data.contact):
            a, b = map(int, contact.flex)
            if (a == fid) == (b == fid):
                continue
            upward_contact |= bool(
                contact.dist <= 0 and contact.frame[2] * (-1 if a == fid else 1) > 0.2
            )
            mj.mj_contactForce(self.model, self.data, index, force)
            # Sum distributed nodal contacts; a single textile node carries
            # much less load than the old rigid-object threshold.
            upward += max(0.0, force[0] * contact.frame[2] * (-1 if a == fid else 1))
        if self.model.flex_passive[fid] and upward_contact:
            # MuJoCo 4.1 passive contacts bypass mj_contactForce. For this
            # unpinned shell, internal bend forces cancel under translation;
            # the summed XYZ passive nodal force measures external support.
            upward += max(0.0, float(self.data.qfrc_passive[self.records[name]["dofs"]].sum(0)[2]))
        return bool(upward > self.records[name]["entry"]["mass_kg"] * 9.81 * 0.05)

    def metrics(self, mj):
        result = {}
        for name, record in self.records.items():
            points = self.points(name)
            edges = record["edges"]
            lengths = np.linalg.norm(
                self.data.flexvert_xpos[edges[:, 0]] - self.data.flexvert_xpos[edges[:, 1]], axis=1
            )
            result[name] = dict(
                vertices=record["count"],
                mass_kg=record["entry"]["mass_kg"],
                finite=bool(np.isfinite(points).all()),
                maximum_edge_strain=float(np.max(abs(lengths / record["rest"] - 1))),
                vertical_extent_m=float(np.ptp(points[:, 2])),
                lowest_point_m=float(points[:, 2].min()),
                position_m=points.mean(0).tolist(),
                supported=self.supported(name, mj),
                mechanics="Native shell bending, edge constraints, passive penalty contact and regularized sliding friction",
                robot_grasp_qualified=False,
            )
        return result
