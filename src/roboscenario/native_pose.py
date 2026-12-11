"""Read-only native observation for full-detail rendering across room profiles."""

import numpy as np

from .native_visual_surface import shell_normals


class NativePoseObserver:
    def __init__(self, model, manifest):
        import mujoco

        self.mj,self.model = mujoco,model
        self.observer = mujoco.MjData(model)
        self.bodies = np.asarray(list(map(int,manifest["body_nodes"])),dtype=int)
        if self.bodies.min()<0 or self.bodies.max()>=model.nbody:
            raise ValueError("Visual body bindings differ from the native model")
        if not np.isin(model.flex_dim,[1,2]).all():
            raise ValueError("Qualify native volume rendering separately")

    def snapshot(self, executing):
        m,mj,d = self.model,self.mj,self.observer
        signature = mj.mjtState.mjSTATE_INTEGRATION
        state = np.empty(mj.mj_stateSize(m,signature))
        mj.mj_getState(m,executing,state,signature)
        caches = {field:getattr(executing,field).copy() for field in ("qacc","qacc_warmstart","efc_force","qfrc_constraint")}
        mj.mj_setState(m,d,state,signature)
        mj.mj_kinematics(m,d)
        mj.mj_comPos(m,d)
        mj.mj_flex(m,d)
        mj.mj_camlight(m,d)
        positions,normals = [],[]
        for f in range(m.nflex):
            first,count = int(m.flex_vertadr[f]),int(m.flex_vertnum[f])
            points = d.flexvert_xpos[first:first+count]
            positions.append(points.tolist())
            if m.flex_dim[f] == 2:
                start,count = int(m.flex_elemdataadr[f]),int(m.flex_elemnum[f])
                faces = m.flex_elem[start:start+count*3].reshape(-1,3)
                normals.append(shell_normals(points,faces).tolist())
            else:
                normals.append(None)
        result = dict(
            time_s=float(executing.time),body_ids=self.bodies.tolist(),
            body_positions_m=d.xpos[self.bodies].tolist(),
            body_quaternions_wxyz=d.xquat[self.bodies].tolist(),
            flex_dimensions=m.flex_dim.tolist(),flex_positions_m=positions,flex_normals=normals,
            cameras=[dict(name=m.camera(c).name,position_m=d.cam_xpos[c].tolist(),rotation_matrix=d.cam_xmat[c].reshape(3,3).tolist(),yfov_rad=float(np.deg2rad(m.cam_fovy[c])),near_clip_m=float(m.vis.map.znear*m.stat.extent),far_clip_m=float(m.vis.map.zfar*m.stat.extent)) for c in range(m.ncam)],
            snapshot_preserves_executing_state=True,
            recording=False,generated_episodes=0,
        )
        after = np.empty_like(state)
        mj.mj_getState(m,executing,after,signature)
        np.testing.assert_array_equal(after,state)
        for field,before in caches.items():
            np.testing.assert_array_equal(getattr(executing,field),before)
        return result
