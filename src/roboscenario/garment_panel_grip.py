"""Bind the existing bounded hem-force law to unique physical seam bodies."""

import numpy as np

from .garment_ramped_grip import RampedGarmentHemGrip


class NativePanelHemGrip(RampedGarmentHemGrip):
    """Use current-qpos source vertices across one or multiple native flexes.

    Panel seams can repeat a physical vertex in multiple flex arrays. Bind
    source vertex IDs by their original native body names, avoiding duplicate
    forces or assumptions about flattened flex-array ordering. Kinematics run
    on scratch data and never modify the executing integration state/caches.
    The original ramp, seven-node selection and 3 N force limit are retained.
    """

    def __init__(self,model,data,mesh,*,maximum_force_n=3.0):
        import mujoco

        self.native_model,self.native_data = model,data
        count = len(mesh["vertices_m"])
        ids = np.array([model.body("cotton_tee_"+str(i)).id for i in range(count)])
        if len(set(ids)) != count or not np.all(model.body_dofnum[ids] == 3):
            raise ValueError("Native garment vertices must have unique unpinned XYZ bodies")
        for identity in ids:
            joints = slice(int(model.body_jntadr[identity]),int(model.body_jntadr[identity])+3)
            np.testing.assert_array_equal(model.jnt_type[joints],mujoco.mjtJoint.mjJNT_SLIDE)
            np.testing.assert_array_equal(model.jnt_axis[joints],np.eye(3))
        self.source_body_ids = ids
        self.observer = mujoco.MjData(model)
        owner = self

        class ModelBinding:
            flex_vertbodyid = ids

            def __getattr__(self,name):
                return getattr(model,name)

        class DataBinding:
            @property
            def flexvert_xpos(self):
                owner.observer.qpos[:] = data.qpos
                mujoco.mj_kinematics(model,owner.observer)
                return owner.observer.xpos[ids].copy()

            def __getattr__(self,name):
                return getattr(data,name)

        super().__init__(ModelBinding(),DataBinding(),mesh,maximum_force_n=maximum_force_n)
