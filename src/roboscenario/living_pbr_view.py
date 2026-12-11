"""Staged full-detail observations from the original living-room worker."""

import base64
import hashlib
import io
import json
import time
from pathlib import Path

import mujoco
from PIL import Image

from .household_cameras import FRONT_CAMERA
from .household_live import HouseholdRobotView
from .native_pose import NativePoseObserver
from .native_projection_331 import NativeProjection331
from .room_detail import keep_camera_below_ceiling
from .storage_scene import LAYOUT

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = ROOT/"runs/native-pbr-living-architecture-tangent-v1/scene"


class PBRLivingView(HouseholdRobotView):
    def __init__(self, seed=4101, *, current=False):
        if current:
            from .living_pbr_release import verify

            verify()
        manifest_path = ARTIFACT/"manifest.json"
        self.pbr_manifest = json.loads(manifest_path.read_text())
        qualification = json.loads((ARTIFACT.parent/"qualification.json").read_text())
        validation = json.loads((ARTIFACT/"khronos-validation.json").read_text())
        if qualification.get("passed") is not True or validation["issues"]["numErrors"] or validation["issues"]["numWarnings"]:
            raise ValueError("Use the independently checked full-detail living-room artifact")
        for name, expected in self.pbr_manifest["files_sha256"].items():
            target = (ARTIFACT/name).resolve()
            if not target.is_relative_to(ARTIFACT.resolve()) or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
                raise ValueError("The detailed living-room resource changed")
        self.pbr_identity = dict(artifact_manifest_sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            native_model_sha256=qualification["native_model_sha256"],
            implementation_sha256={name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                for name in ("living_pbr_view.py", "native_pose.py", "native_projection_331.py")}, current=current)
        self.pbr_cached = None
        super().__init__(seed, assets="scanned", source_pillows=True, layout=LAYOUT)
        if self.native_model_sha256 != qualification["native_model_sha256"] or self.scene_identity["sha256"] != qualification["scene_sha256"]:
            self.close()
            raise ValueError("Detailed living-room assets and executing model differ")

    def render_loop(self):
        """Retain native timing/control; observe the same private camera snapshot."""
        renderer = None
        try:
            renderer = mujoco.Renderer(self.model, height=512, width=768)
            snapshot = mujoco.MjData(self.model)
            pose = NativePoseObserver(self.model, self.pbr_manifest)
            projection = NativeProjection331(self.model, self.options)
            while not self.stop_event.is_set():
                next_frame = time.monotonic()+.25
                with self.lock:
                    snapshot.qpos[:] = self.data.qpos
                    snapshot.qvel[:] = self.data.qvel
                    snapshot.time = self.data.time
                    sample_time, epoch = float(self.data.time), self.render_epoch
                    scene, primary = self.scene_camera, self.primary_camera
                    if not isinstance(scene, str):
                        keep_camera_below_ceiling(scene)
                        copied = mujoco.MjvCamera()
                        copied.lookat[:] = scene.lookat
                        copied.distance, copied.azimuth, copied.elevation = scene.distance, scene.azimuth, scene.elevation
                        scene = copied
                mujoco.mj_forward(self.model, snapshot)
                main = ("front", "Front camera", FRONT_CAMERA) if primary == "front" else ("scene", "Scene camera", scene)
                images, projections = {}, {}
                for key, name, camera in (main, ("wrist", "Wrist camera", "robot0_eye_in_hand")):
                    renderer.update_scene(snapshot, camera=camera, scene_option=self.options)
                    stream = io.BytesIO()
                    Image.fromarray(renderer.render().copy()).save(stream, format="JPEG", quality=90)
                    images[key] = dict(name=name, native_camera=camera if isinstance(camera, str) else "free scene camera",
                        image=base64.b64encode(stream.getvalue()).decode())
                    if isinstance(camera, str):
                        index = self.model.camera(camera).id
                        images[key]["mount_body"] = self.model.body(self.model.cam_bodyid[index]).name
                    projections["main" if key == main[0] else "wrist"] = projection.snapshot(snapshot, camera)
                packet = dict(pbr_pose=pose.snapshot(snapshot), pbr_projections=projections,
                    pbr_primary_key="main", pbr_identity=self.pbr_identity)
                assert packet["pbr_pose"]["time_s"] == sample_time
                with self.lock:
                    if epoch == self.render_epoch:
                        self.cached_cameras, self.camera_time = images, sample_time
                        self.pbr_cached = packet
                        self.pbr_native_observation = dict(qpos=snapshot.qpos.copy(),
                            qvel=snapshot.qvel.copy(), time=sample_time, main_camera=main[2])
                        self.render_wall_time = time.monotonic()
                        self.ready.set()
                self.render_event.wait(max(.01, next_frame-time.monotonic()))
                self.render_event.clear()
        except Exception as error:
            with self.lock:
                self.render_error, self.invalid = str(error), True
                self.message = "Camera renderer stopped. Reopen robot view."
            self.ready.set()
        finally:
            if renderer is not None:
                renderer.close()

    def frame(self):
        with self.lock:
            result = super().frame()
            if self.pbr_cached is not None:
                assert self.pbr_cached["pbr_pose"]["time_s"] == result["camera_time_s"]
                result.update(self.pbr_cached)
            return result
