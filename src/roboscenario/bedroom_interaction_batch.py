"""Private request batching of unchanged native bedroom interaction steps."""

import hashlib
from pathlib import Path

from .bedroom_pbr_manual import PBRManualBedroom


class BatchedPBRBedroom(PBRManualBedroom):
    """Coalesce idle-frame requests while retaining each native state boundary.

    Every intermediate evaluation reproduces the original 50-step active
    advance and state calculation. Only the final frame renders images. This
    changes request-to-time mapping and is not selected by current room routes.
    """

    def __init__(self, seed=5101, *, current=False):
        if current:
            raise ValueError("The batched bedroom interaction remains private")
        super().__init__(seed,current=False)
        self.batch_source_sha256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

    def frame(self):
        evaluations = 1
        for _ in range(3):
            if not (self.hands.held or self.fixture_drives.goals):
                break
            self.mj.mj_step(self.model,self.data,nstep=50)
            self.state()
            evaluations += 1
        result = super().frame()
        result["interaction_batch"] = dict(maximum_frame_evaluations=4,
            frame_evaluations=evaluations,source_sha256=self.batch_source_sha256,
            original_native_steps_per_active_evaluation=50,current=False)
        return result
