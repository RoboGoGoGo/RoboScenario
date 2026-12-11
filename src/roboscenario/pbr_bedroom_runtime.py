"""Private full-detail bedroom bridge with actual native linen and cord poses."""

import hashlib
import json
from pathlib import Path

from .material_rover_view import MaterialRoverView
from .native_pose import NativePoseObserver
from .pbr_room_runtime import PBRLaundry


class PBRBedroom(PBRLaundry):
    def __init__(self,artifact,*,pose_qualification):
        self.artifact = Path(artifact).resolve()
        qualification = json.loads((self.artifact.parent / "qualification.json").read_text())
        self.manifest = json.loads((self.artifact / "manifest.json").read_text())
        for name,expected in self.manifest["files_sha256"].items():
            target = (self.artifact / name).resolve()
            if not target.is_relative_to(self.artifact) or hashlib.sha256(target.read_bytes()).hexdigest()!=expected:
                raise ValueError("Native bedroom visual resource changed")
        validation = json.loads((self.artifact / "khronos-validation.json").read_text())
        if qualification.get("passed") is not True or validation["issues"]["numErrors"] or validation["issues"]["numWarnings"]:
            raise ValueError("Use the independently qualified full-detail bedroom artifact")
        pose = json.loads(Path(pose_qualification).read_text())
        helper = Path(__file__).with_name("native_pose.py")
        if (
            pose.get("passed") is not True
            or pose.get("source_sha256") != hashlib.sha256(helper.read_bytes()).hexdigest()
            or pose.get("artifact_manifest_sha256") != hashlib.sha256((self.artifact / "manifest.json").read_bytes()).hexdigest()
            or pose.get("complete_integration_state_and_solver_caches_unchanged") is not True
            or pose.get("independent_current_qpos_forward_parity") is not True
            or pose.get("native_rod_and_shell_positions_preserved") is not True
        ):
            raise ValueError("The bedroom pose bridge differs from its native qualification")
        self.view = MaterialRoverView(current=True)
        if self.view.identity!=qualification["native_model_sha256"] or self.view.identity!=pose["native_model_sha256"] or self.view.scene.lock()["scene_sha256"]!=pose["scene_sha256"]:
            self.view.close()
            raise ValueError("The visual bedroom and executing native robot differ")
        self.model,self.data = self.view.model,self.view.data
        self.geometry_native_model_sha256 = self.view.identity
        self.pose = NativePoseObserver(self.model,self.manifest)

    def snapshot(self):
        m,d = self.model,self.data
        frame = self.pose.snapshot(d)
        observed = self.pose.observer
        frame.update(
            schema="roboscenario-native-pbr-pose-v1",native_model_sha256=self.view.identity,
            geometry_native_model_sha256=self.geometry_native_model_sha256,
            robot_state=dict(base_position_m=observed.xpos[self.view.rover.base].tolist(),tool_position_m=observed.site_xpos[self.view.rover.site].tolist()),
            last_arm_plan=self.view.rover.last_plan,last_drive_plan=self.view.rover.last_drive,
            native_finger_target_m=self.view.rover.finger_opening,
            native_finger_positions_m=[float(d.qpos[int(m.joint("gripper0_right_finger_joint"+str(i)).qposadr[0])]) for i in (1,2)],
            current_room_promoted=False,
        )
        return frame
