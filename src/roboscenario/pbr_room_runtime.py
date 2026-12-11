"""Private pose-only bridge for browser rendering of the qualified rover scene."""

import hashlib
import json
import math
from pathlib import Path

import numpy as np

from .laundry_rover_view import LaundryRoverView
from .native_visual_surface import shell_normals


class PBRLaundry:
    def __init__(self, artifact, *, optics_qualification=None):
        import mujoco

        self.artifact = Path(artifact)
        qualification = json.loads((self.artifact.parent / "qualification.json").read_text())
        if qualification.get("passed") is not True:
            raise ValueError("Use a native geometry/texture/pose parity checked export")
        self.manifest = json.loads((self.artifact / "manifest.json").read_text())
        for name, expected in self.manifest["files_sha256"].items():
            target = (self.artifact / name).resolve()
            if not target.is_relative_to(self.artifact.resolve()) or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
                raise ValueError("Native PBR artifact resource changed")
        validation = json.loads((self.artifact / "khronos-validation.json").read_text())
        if validation["issues"]["numErrors"]:
            raise ValueError("The independent glTF validation did not pass")
        self.view = LaundryRoverView(current=True)
        if self.view.identity != qualification["native_model_sha256"]:
            raise ValueError("The native renderer model and executing robot differ")
        self.geometry_native_model_sha256 = self.view.identity
        if optics_qualification is not None:
            from .rover_optics import install_view_optics

            optics = json.loads(Path(optics_qualification).read_text())
            helper = Path(__file__).with_name("rover_optics.py")
            if (
                optics.get("passed") is not True
                or optics["parent_native_model_sha256"] != self.view.identity
                or optics["source_sha256"]["rover_optics.py"] != hashlib.sha256(helper.read_bytes()).hexdigest()
            ):
                raise ValueError("Use the exact independently qualified native optical correction")
            assert install_view_optics(self.view)["clear"]
            assert self.view.identity == optics["native_model_sha256"]
        self.mj, self.model, self.data = mujoco, self.view.model, self.view.data
        self.observer = mujoco.MjData(self.model)
        self.bodies = np.array(list(map(int, self.manifest["body_nodes"])))

    def snapshot(self):
        m, d, mj = self.model, self.data, self.mj
        signature = mj.mjtState.mjSTATE_INTEGRATION
        state = np.empty(mj.mj_stateSize(m, signature))
        mj.mj_getState(m, d, state, signature)
        caches = {name:getattr(d,name).copy() for name in ("qacc", "qacc_warmstart", "efc_force")}
        mj.mj_setState(m, self.observer, state, signature)
        mj.mj_kinematics(m, self.observer)
        mj.mj_comPos(m, self.observer)
        mj.mj_flex(m, self.observer)
        mj.mj_camlight(m, self.observer)
        flex_points, flex_normals = [], []
        for f in range(m.nflex):
            first, count = int(m.flex_vertadr[f]), int(m.flex_vertnum[f])
            p = self.observer.flexvert_xpos[first:first+count]
            start, count = int(m.flex_elemdataadr[f]), int(m.flex_elemnum[f])
            faces = m.flex_elem[start:start+count*3].reshape(-1,3)
            flex_points.append(p.tolist())
            flex_normals.append(shell_normals(p, faces).tolist())
        frame = dict(
            schema="roboscenario-native-pbr-pose-v1", time_s=float(d.time),
            native_model_sha256=self.view.identity,
            geometry_native_model_sha256=self.geometry_native_model_sha256,
            body_ids=self.bodies.tolist(),
            body_positions_m=self.observer.xpos[self.bodies].tolist(),
            body_quaternions_wxyz=self.observer.xquat[self.bodies].tolist(),
            flex_positions_m=flex_points, flex_normals=flex_normals,
            cameras=[dict(name=m.camera(c).name, position_m=self.observer.cam_xpos[c].tolist(), rotation_matrix=self.observer.cam_xmat[c].reshape(3,3).tolist(), yfov_rad=float(np.deg2rad(m.cam_fovy[c])), near_clip_m=float(m.vis.map.znear*m.stat.extent), far_clip_m=float(m.vis.map.zfar*m.stat.extent)) for c in range(m.ncam)],
            robot_state=dict(base_position_m=self.observer.xpos[self.view.rover.base].tolist(), tool_position_m=self.observer.site_xpos[self.view.rover.site].tolist()),
            last_arm_plan=self.view.rover.last_plan, last_drive_plan=self.view.rover.last_drive,
            native_finger_target_m=self.view.rover.finger_opening,
            native_finger_positions_m=[float(d.qpos[int(m.joint("gripper0_right_finger_joint"+str(i)).qposadr[0])]) for i in (1,2)],
            snapshot_preserves_executing_state=True, current_room_promoted=False,
            recording=False, generated_episodes=0,
        )
        after = np.empty_like(state)
        mj.mj_getState(m, d, after, signature)
        np.testing.assert_array_equal(after, state)
        for name, old in caches.items():
            np.testing.assert_array_equal(getattr(d,name), old)
        return frame

    def command(self, value):
        if value == {"action":"frame"}:
            return self.snapshot()
        if not isinstance(value, dict) or set(value) != {"drive", "arm", "gripper"}:
            raise ValueError("Choose a native rover command")
        for name, count in (("drive",3), ("arm",6)):
            if not isinstance(value[name],list) or len(value[name]) != count or not all(type(v) in (int,float) and math.isfinite(v) and abs(v)<=1 for v in value[name]):
                raise ValueError("Choose finite bounded native control axes")
        if type(value["gripper"]) not in (int,float) or value["gripper"] not in (-1,1):
            raise ValueError("Choose open or close gripper")
        self.view.rover.command(drive=(np.asarray(value["drive"])*0.15).tolist(), arm=value["arm"], gripper=value["gripper"])
        return self.snapshot()

    def close(self):
        self.view.close()
