"""Calibrated, named views attached to a world frame or a moving robot frame.

Distances are metres. A local target fixes the lens orientation relative to its
parent. Nothing in the camera model needs the instruction or the payload pose.
"""

from dataclasses import asdict, dataclass
from math import isfinite
from re import fullmatch

import numpy as np
from robophysics.camera import Pinhole

from .panda_physics import camera_settings
from .room_rgbd_capture import validate_calibration


def _rigid(pose):
    matrix = np.asarray(pose, dtype=float)
    if (
        matrix.shape != (4, 4)
        or not np.isfinite(matrix).all()
        or not np.allclose(matrix[3], [0, 0, 0, 1], atol=1e-9, rtol=0)
        or not np.allclose(matrix[:3, :3].T @ matrix[:3, :3], np.eye(3), atol=1e-7, rtol=0)
        or np.linalg.det(matrix[:3, :3]) < 0
    ):
        raise ValueError("Expected a rigid, right-handed parent pose in metres")
    return matrix


def asset_site_pose(robot, site_name, *, positions=None, root=None):
    """Use the RoboAssets site origin and its moving part axes in world coordinates.

    A site alone defines a position. The view definition supplies the optical
    axis, roll and lens offset in the owning part's axes. Joint values are
    displacements from the asset's displayed rest pose.
    """
    site = next((s for s in robot.asset.sites if s.name == site_name), None)
    if site is None:
        raise ValueError(f"Unknown RoboAssets site {site_name!r}")
    frame = robot.part_poses(positions)[site.part].copy()
    frame[:3, 3] = robot.interaction_points(positions)[site_name]
    return frame if root is None else _rigid(root) @ frame


def _vector(values):
    v = np.asarray(values)
    if v.shape != (3,) or v.dtype.kind not in "iuf" or not np.isfinite(v).all():
        raise ValueError("Expected three finite camera coordinates")
    return tuple(float(x) for x in v)


@dataclass(frozen=True)
class View:
    """One pinhole described in its parent frame. World views stay fixed."""

    name: str
    parent: str
    eye_m: tuple
    target_m: tuple
    up: tuple
    fovy_deg: float
    near_m: float = 0.005

    def __post_init__(self):
        if not isinstance(self.name, str) or not fullmatch("[a-z][a-z0-9_]*", self.name):
            raise ValueError("Expected a lowercase camera name")
        if not isinstance(self.parent, str) or not self.parent.strip():
            raise ValueError("Expected a camera parent frame name")
        for key in ("eye_m", "target_m", "up"):
            object.__setattr__(self, key, _vector(getattr(self, key)))
        for key in ("fovy_deg", "near_m"):
            value = getattr(self, key)
            if type(value) not in (float, int) or not isfinite(value):
                raise ValueError("Expected finite camera intrinsics")
        # Check field of view, near plane and degenerate look-at axes up front.
        self._local(16)

    def _local(self, size):
        return Pinhole(
            size, size, self.eye_m, self.target_m, up=self.up, fovy=self.fovy_deg, near=self.near_m
        )

    def camera(self, size, parent_to_world=None):
        if self.parent == "world":
            if parent_to_world is not None:
                raise ValueError("World cameras cannot follow a robot")
            return self._local(size)
        if parent_to_world is None:
            raise ValueError(f"Missing parent pose for {self.parent!r}")
        pose = _rigid(parent_to_world)
        rotation, xyz = pose[:3, :3], pose[:3, 3]
        return Pinhole(
            size,
            size,
            xyz + rotation @ self.eye_m,
            xyz + rotation @ self.target_m,
            up=rotation @ self.up,
            fovy=self.fovy_deg,
            near=self.near_m,
        )

    def description(self, size):
        """JSON metadata with integer pixel centers and a constant local pose."""
        camera = self._local(size)
        f, (cx, cy) = camera.focal, camera.center
        metadata = {
            "width": size,
            "height": size,
            "K": [[f, 0, cx], [0, f, cy], [0, 0, 1]],
            "camera_to_parent_cv": camera_pose(camera).tolist(),
            "mount": asdict(self),
        }
        validate_calibration(
            {
                **metadata,
                "camera_to_world_cv": metadata["camera_to_parent_cv"],
                "near_clip_m": camera.near,
            }
        )
        return metadata


def camera_pose(camera):
    """Map right, down, forward camera coordinates into the pinhole's parent."""
    pose = np.eye(4)
    pose[:3, :3] = camera.basis.T
    pose[:3, 3] = camera.eye
    return pose


def panda_views(size):
    """Keep the existing observer and add a virtual, rigid hand-mounted camera."""
    cfg = camera_settings(size)
    return (
        View("front", "world", cfg["eye"], cfg["target"], cfg["up"], cfg["fovy"], cfg["near"]),
        View("wrist", "right_hand", (0.082, 0, 0.035), (0, 0, 0.132), (-1, 0, 0), 86),
    )


class PandaRig:
    """Render several views of the same observation. Construct after each reset."""

    def __init__(self, env, targets, size, views=None):
        from robophysics.panda_camera import PandaCamera

        self.env = env
        self.size = size
        self.views = panda_views(size) if views is None else tuple(views)
        if not self.views or len({v.name for v in self.views}) != len(self.views):
            raise ValueError("Expected at least one camera and unique camera names")
        names = env.articulation.body_names
        self.links = {}
        self.renderers = {}
        self.targets = targets
        for view in self.views:
            view.description(size)
            moving = view.parent != "world"
            if moving:
                if view.parent not in names:
                    raise ValueError(f"Unknown Panda camera parent {view.parent!r}")
                self.links[view.parent] = names.index(view.parent)
            renderer = PandaCamera(env, camera=view._local(size))
            if not moving or env.scene is None:
                renderer.configure(targets)
            self.renderers[view.name] = renderer

    def capture(self, observation):
        """Return arrays ordered by view, before advancing any physics step."""
        parents = {}
        if self.links:
            from robophysics.arm import dynamics

            _, _, pos, rot = dynamics(self.env.arm, observation["q"], observation["v"])
            for name, link in self.links.items():
                pose = np.eye(4)
                pose[:3, 3], pose[:3, :3] = pos[link], rot[link]
                parents[name] = pose
        images, poses = [], []
        for view in self.views:
            renderer = self.renderers[view.name]
            if view.parent != "world":
                renderer.camera = view.camera(self.size, parents[view.parent])
                # PandaCamera bakes a finite bench into a pose-dependent depth
                # buffer. Rebuild it after moving the lens to avoid stale pixels.
                if self.env.scene is not None:
                    renderer.configure(self.targets)
            images.append(renderer.capture(observation))
            poses.append(camera_pose(renderer.camera))
        return {
            "rgb": np.stack([image.rgb for image in images]),
            "depth_m": np.stack([image.depth for image in images]),
            "instance": np.stack([image.instance for image in images]),
            "camera_to_world_cv": np.stack(poses),
        }
