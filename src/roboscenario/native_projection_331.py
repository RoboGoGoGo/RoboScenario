"""Pinhole native camera observation for the existing MuJoCo 3.3.1 worker."""

import numpy as np


class NativeProjection331:
    def __init__(self, model, options, *, aspect=1.5):
        import mujoco

        if mujoco.__version__ != "3.3.1":
            raise ValueError("Use the existing living-room MuJoCo 3.3.1 runtime")
        self.mj, self.model, self.options = mujoco, model, options
        self.scene = mujoco.MjvScene(model, maxgeom=max(10000, model.ngeom+100))
        self.aspect = aspect

    def snapshot(self, data, camera):
        mj, model = self.mj, self.model
        if isinstance(camera, str):
            index = mj.mj_name2id(model, mj.mjtObj.mjOBJ_CAMERA, camera)
            if index < 0:
                raise ValueError("Choose a camera in the native living room")
            camera = mj.MjvCamera()
            camera.type, camera.fixedcamid = mj.mjtCamera.mjCAMERA_FIXED, index
        mj.mjv_updateScene(model, data, self.options, None, camera, mj.mjtCatBit.mjCAT_ALL, self.scene)
        actual = mj.mjv_averageCamera(self.scene.camera[0], self.scene.camera[1])
        if actual.orthographic or actual.frustum_width:
            raise ValueError("Qualify orthographic or explicit-width cameras separately")
        forward, up = np.asarray(actual.forward, dtype=float), np.asarray(actual.up, dtype=float)
        forward /= np.linalg.norm(forward)
        right = np.cross(forward, up)
        right /= np.linalg.norm(right)
        up = np.cross(right, forward)
        width = (actual.frustum_top-actual.frustum_bottom)*self.aspect
        return dict(position_m=actual.pos.tolist(),
            rotation_matrix=np.column_stack([right, up, -forward]).tolist(),
            near_clip_m=float(actual.frustum_near), far_clip_m=float(actual.frustum_far),
            frustum_m=dict(left=float(actual.frustum_center-width/2), right=float(actual.frustum_center+width/2),
                bottom=float(actual.frustum_bottom), top=float(actual.frustum_top)),
            native_mono_camera_averaged=True, aspect=self.aspect)
