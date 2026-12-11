"""Thread-free export of the exact current living-room robot model."""

import hashlib

from .native_gltf import NativeGLTF


class LivingExportView:
    """Build the live model with its original runtime, without starting workers."""

    def __init__(self):
        import mujoco

        from .household_cameras import install_front_camera
        from .household_mobile_env import make_native
        from .scanned_room_detail import verify_scanned_toy_assets
        from .storage_scene import LAYOUT, process_room_xml, resolve_room

        if mujoco.__version__ != "3.3.1":
            raise ValueError("Export the living room with its existing MuJoCo 3.3.1 runtime")
        verify_scanned_toy_assets()
        self.scene = resolve_room(toys="scanned", source_pillows=True, layout=LAYOUT)
        self.env = make_native(asset="toy-car", seed=4101, has_renderer=False,
            has_offscreen_renderer=False, use_camera_obs=False, control_freq=20,
            horizon=1000000, ignore_done=True, load_model_on_init=False)
        try:
            self.env.set_xml_processor(install_front_camera)
            self.env.set_xml_processor(lambda xml: process_room_xml(xml, self.scene.profile))
            self.env.reset()
            self.model, self.data = self.env.sim.model._model, self.env.sim.data._data
            self.identity = hashlib.sha256(self.env.sim.model.get_xml().encode()).hexdigest()
            self.visible_groups = (False, True, True, False, True, True)
            self.force_visible_names = ("interior_ceiling",)
        except Exception:
            self.env.close()
            raise

    def close(self):
        self.env.close()


class LivingGLTF(NativeGLTF):
    """Respect the live renderer's visibility mask, retaining all visible meshes."""

    def add_geom(self, geom):
        if int(self.model.geom_group[geom]) in (0, 3) and self.model.geom(geom).name != "interior_ceiling":
            return
        super().add_geom(geom)

    def export(self):
        import json

        result = super().export()
        result["native_visibility_policy"] = dict(hidden_groups=[0,3],
            explicit_visible_names=["interior_ceiling"],
            reason="Retain the physical room ceiling for shared manual/robot presentation; original native robot images hide group zero.",
            executing_model_changed=False)
        (self.output/"manifest.json").write_text(json.dumps(result,indent=2)+"\n")
        return result
