"""Privileged training annotations aligned to public native observations."""

from math import radians, tan

import numpy as np

from .kitchen_tasks import (
    STATION_BREADBOX_TASK,
    STATION_CLOSE_TASK,
    STATION_MUG_TASK,
    STATION_OPEN_TASK,
    STATION_PANTRY_TASK,
)


def project_target(point, eye, rotation, vertical_fov, size):
    """Return a top-left-origin pixel coordinate and optical depth, not visibility."""
    height, width = size
    x, y, z = rotation.T @ (point - eye)
    depth = float(-z)
    if depth <= 1e-6:
        return {"uv_px": None, "depth_m": depth, "in_frame": False}
    focal = 0.5 * height / tan(radians(vertical_fov) * 0.5)
    u = float(width / 2 + focal * x / depth)
    v = float(height / 2 - focal * y / depth)
    return {"uv_px": [u, v], "depth_m": depth, "in_frame": 0 <= u < width and 0 <= v < height}


class AffordanceLabels:
    """The target can be occluded, so projection alone never labels it visible."""

    def __init__(self, adapter):
        self.adapter = adapter
        native = adapter.env
        config = adapter.spec.config
        self.sim = native.sim
        self.object_id = None
        self.site_id = None
        self.handle_body = None
        self.package = None
        if config.task == "TurnOnMicrowave":
            self.fixture = native.microwave
            self.target = f"{self.fixture.name}_start_button"
        elif config.task in ("OpenDrawer", "CloseDrawer", STATION_CLOSE_TASK, STATION_OPEN_TASK):
            self.fixture = native.drawer
            self.target = f"{self.fixture.name}_door_handle_reg_main"
        elif config.task == STATION_MUG_TASK:
            vessel = native.objects["obj"]
            self.object_id = native.obj_body_id["obj"]
            self.target = f"{vessel.naming_prefix}{native.mug_preset}_handle_grasp_center"
            self.site_id = self.sim.model.site_name2id(self.target)
        elif config.task == STATION_BREADBOX_TASK:
            box = native.objects["obj"]
            self.handle_body = box.naming_prefix + "lid"
            self.target = box.naming_prefix + "grip_center"
            self.site_id = self.sim.model.site_name2id(self.target)
        elif config.task == STATION_PANTRY_TASK:
            package = native.objects["obj"]
            self.object_id = native.obj_body_id["obj"]
            self.target = package.naming_prefix + "package_contact"
            self.package = native.package
        else:
            raise ValueError(f"No verified affordance for {config.task}")
        if self.site_id is None:
            self.target_id = self.sim.model.geom_name2id(self.target)
        self.controller = native.robots[0].part_controllers["right"]
        self.cameras = {name: self.sim.model.camera_name2id(name) for name in config.cameras}
        self.size = config.camera_size

    def target_pose(self):
        sim = self.sim
        if self.site_id is None:
            position = sim.data.geom_xpos[self.target_id].copy()
            if self.package is not None:
                frame = sim.data.geom_xmat[self.target_id].reshape(3,3)
                front = frame[:,1].copy()
                position += frame[:,2]*self.package.size[2]*.12
            else:
                front = -sim.data.get_body_xmat(self.fixture.root_body)[:, 1]
        else:
            position = sim.data.site_xpos[self.site_id].copy()
            front = (position - sim.data.body_xpos[self.object_id] if self.handle_body is None
                     else sim.data.get_body_xmat(self.handle_body)[:, 2].copy())
            front /= max(1e-6, np.linalg.norm(front))
        return position, front

    def frame(self, tick):
        sim = self.sim
        position, front = self.target_pose()
        ctrl = self.controller
        to_base = ctrl.origin_ori.T
        cameras = {
            name: project_target(position, sim.data.cam_xpos[i], sim.data.cam_xmat[i].reshape(3, 3),
                                 sim.model.cam_fovy[i], self.size)
            for name, i in self.cameras.items()
        }
        return {"observation_index": tick, "target_xyz_base_m": (to_base @ (position - ctrl.origin_pos)).tolist(),
                "target_outward_base": (to_base @ front).tolist(),
                "target_displacement_from_tool_base_m": (to_base @ (position - ctrl.ref_pos)).tolist(),
                "projections": cameras}
