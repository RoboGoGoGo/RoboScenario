#!/usr/bin/env python3
"""Compare batched interaction with exact original native frame prefixes."""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.bedroom_interaction_batch import BatchedPBRBedroom
from roboscenario.bedroom_pbr_manual import PBRManualBedroom


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    reference,candidate = None,None
    try:
        reference,candidate = PBRManualBedroom(),BatchedPBRBedroom()
        assert reference.identity==candidate.identity
        signature = mujoco.mjtState.mjSTATE_INTEGRATION

        def state(room):
            value=np.empty(mujoco.mj_stateSize(room.model,signature))
            mujoco.mj_getState(room.model,room.data,value,signature)
            return value

        rows=[]
        for command in (dict(focus="bedroom-phone"),dict(action="pick"),dict(nudge=[.1,0]),
            dict(action="drop"),dict(focus="wardrobe-left"),dict(fixture="wardrobe-left",open=True),
            dict(action="frame"),dict(action="frame")):
            start=time.monotonic()
            actual=candidate.command(command)
            candidate_wall=time.monotonic()-start
            count=actual["interaction_batch"]["frame_evaluations"]
            start=time.monotonic()
            expected=reference.command(command)
            for _ in range(count-1):
                expected=reference.command(dict(action="frame"))
            reference_wall=time.monotonic()-start
            np.testing.assert_array_equal(state(candidate),state(reference))
            for field in ("qacc","qacc_warmstart","efc_force","qfrc_constraint"):
                np.testing.assert_array_equal(getattr(candidate.data,field),getattr(reference.data,field))
            assert actual["image"]==expected["image"] and actual["pin"]==expected["pin"]
            assert actual["pbr_pose"]==expected["pbr_pose"]
            assert actual["pbr_projections"]==expected["pbr_projections"]
            rows.append(dict(command=command,original_frame_evaluations=count,time_s=float(candidate.data.time),
                candidate_wall_s=candidate_wall,original_equivalent_prefix_wall_s=reference_wall))
            print(json.dumps(rows[-1]),flush=True)
        helper=Path(__file__).resolve().parents[1]/"src/roboscenario/bedroom_interaction_batch.py"
        shutil.copy2(helper,args.output/helper.name)
        shutil.copy2(__file__,args.output/Path(__file__).name)
        result=dict(passed=True,native_model_sha256=candidate.identity,scene_sha256=candidate.scene_identity["sha256"],
            source_sha256=hashlib.sha256(helper.read_bytes()).hexdigest(),rows=rows,
            complete_native_integration_state_and_solver_caches_bit_exact=True,
            original_native_final_image_and_pin_bit_exact=True,final_native_pose_and_projection_identical=True,
            request_to_time_mapping_changed=True,physics_parameters_unchanged=True,
            current_room_promoted=False,recording=False,generated_episodes=0)
        (args.output/"qualification.json").write_text(json.dumps(result,indent=2)+"\n")
    except Exception as error:
        (args.output/"failure.json").write_text(json.dumps(dict(passed=False,error=repr(error)),indent=2)+"\n")
        raise
    finally:
        for room in (reference,candidate):
            if room is not None:
                room.close()


if __name__=="__main__":
    main()
