"""Staged detailed living room through its unchanged native manual controls."""

import hashlib
import json
from pathlib import Path

from .domestic import HEIGHT, WIDTH, DomesticRoom
from .living_pbr_view import ARTIFACT
from .native_named_binding import bind_by_name
from .native_pose import NativePoseObserver
from .native_projection_331 import NativeProjection331
from .storage_scene import LAYOUT


class PBRManualLiving(DomesticRoom):
    def __init__(self, seed=4101, *, current=False):
        if current:
            from .living_pbr_release import verify

            verify()
        qualification = json.loads((ARTIFACT.parent/"qualification.json").read_text())
        manifest = json.loads((ARTIFACT/"manifest.json").read_text())
        validation = json.loads((ARTIFACT/"khronos-validation.json").read_text())
        if qualification.get("passed") is not True or validation["issues"]["numErrors"] or validation["issues"]["numWarnings"]:
            raise ValueError("Use the qualified full-detail living-room artifact")
        for name, expected in manifest["files_sha256"].items():
            target = (ARTIFACT/name).resolve()
            if not target.is_relative_to(ARTIFACT.resolve()) or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
                raise ValueError("The detailed living-room resource changed")
        super().__init__("living-room", seed, toys="scanned", source_pillows=True, layout=LAYOUT)
        if self.scene_identity["sha256"] != qualification["scene_sha256"]:
            self.close()
            raise ValueError("Detailed living room and native manual scene differ")
        bound, binding = bind_by_name(self.model, ARTIFACT)
        self.pbr_pose = NativePoseObserver(self.model, bound)
        option = self.mj.MjvOption()
        option.geomgroup[3] = 0
        self.pbr_projection = NativeProjection331(self.model, option, aspect=WIDTH/HEIGHT)
        self.pbr_identity = dict(native_model_sha256=self.identity,
            artifact_manifest_sha256=hashlib.sha256((ARTIFACT/"manifest.json").read_bytes()).hexdigest(),
            native_visual_bindings=binding,
            implementation_sha256={name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                for name in ("living_pbr_manual.py", "native_named_binding.py", "native_pose.py", "native_projection_331.py")},
            current=current)

    def image(self):
        self.pbr_latest_pose = self.pbr_pose.snapshot(self.data)
        executing = self.data
        self.data = self.pbr_pose.observer
        try:
            return super().image()
        finally:
            self.data = executing

    def frame(self):
        result = super().frame()
        result.update(pbr_pose=self.pbr_latest_pose, pbr_identity=self.pbr_identity,
            pbr_primary_key="main", pbr_projections=dict(main=self.pbr_projection.snapshot(
                self.pbr_pose.observer, self.orbit or self.view)))
        return result
