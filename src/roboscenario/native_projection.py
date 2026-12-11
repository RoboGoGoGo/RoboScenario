"""Native fixed and orbit camera frusta without opening an OpenGL context."""

import numpy as np


class NativeProjectionObserver:
    def __init__(self,model,options,*,aspect=1.5):
        import mujoco

        self.mj,self.model,self.options = mujoco,model,options
        self.scene = mujoco.MjvScene(model,maxgeom=max(10000,model.ngeom+100))
        self.aspect = aspect

    def snapshot(self,data,camera):
        mj,m = self.mj,self.model
        if isinstance(camera,str):
            identity = mj.mj_name2id(m,mj.mjtObj.mjOBJ_CAMERA,camera)
            if identity<0:
                raise ValueError("Choose a camera present in the native scene")
            camera = mj.MjvCamera()
            camera.type = mj.mjtCamera.mjCAMERA_FIXED
            camera.fixedcamid = identity
        if not isinstance(camera,mj.MjvCamera):
            raise ValueError("Use a named native camera or native orbit camera")
        mj.mjv_updateScene(m,data,self.options,None,camera,mj.mjtCatBit.mjCAT_ALL,self.scene)
        actual = mj.mjv_averageCamera(self.scene.camera[0],self.scene.camera[1])
        if actual.orthographic or actual.projection or np.any(actual.distortion) or actual.frustum_width:
            raise ValueError("Qualify orthographic, distorted or explicit-width cameras separately")
        forward,up = np.asarray(actual.forward,dtype=float),np.asarray(actual.up,dtype=float)
        forward /= np.linalg.norm(forward)
        right = np.cross(forward,up)
        right /= np.linalg.norm(right)
        up = np.cross(right,forward)
        height = actual.frustum_top-actual.frustum_bottom
        width = height*self.aspect
        return dict(
            position_m=actual.pos.tolist(),rotation_matrix=np.column_stack([right,up,-forward]).tolist(),
            near_clip_m=float(actual.frustum_near),far_clip_m=float(actual.frustum_far),
            frustum_m=dict(left=float(actual.frustum_center-width/2),right=float(actual.frustum_center+width/2),bottom=float(actual.frustum_bottom),top=float(actual.frustum_top)),
            native_mono_camera_averaged=True,aspect=self.aspect,
        )
