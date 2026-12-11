"""Qualify independent drawer geometry, slide travel, payload support and no hidden actuator."""

import argparse
from dataclasses import asdict
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_drawer_assets import drawer_cartridges, drawer_scene


def exercise(spec, offset):
    model = mujoco.MjModel.from_xml_string(drawer_scene(spec,bench=True))
    data = mujoco.MjData(model)
    before = model.jnt_qposadr[model.joint("payload_joint").id]
    data.qpos[before:before+2] = offset
    slide = model.jnt_qposadr[model.joint("drawer_slide").id]
    speed = model.jnt_dofadr[model.joint("drawer_slide").id]
    item,drawer = (model.body(n).id for n in ("payload","drawer"))
    track = []
    for target in (0.,spec.stroke_m*.94,.005,spec.stroke_m*.91):
        previous = float(data.ctrl[0])
        for r in np.linspace(0.,1.,640):
            data.ctrl[0] = previous+(target-previous)*r*r*(3.-2.*r)
            mujoco.mj_step(model,data)
        data.ctrl[0] = target
        for _ in range(1600):
            mujoco.mj_step(model,data)
        local = data.xmat[drawer].reshape(3,3).T@(data.xpos[item]-data.xpos[drawer])
        touch = [x for x in data.contact[:data.ncon] if {model.geom(x.geom1).name,model.geom(x.geom2).name}
                 =={"drawer_floor","payload_contact"}]
        contact_errors = [float(x.dist) for x in data.contact[:data.ncon]
            if any(model.geom(g).name.startswith("frame_") for g in (x.geom1,x.geom2))
            and drawer in {model.geom_bodyid[g] for g in (x.geom1,x.geom2)} and x.dist<-.0025]
        radius = float(model.geom("payload_contact").size[0])
        edge_pad = .0015  # Allow MuJoCo contact softness where a supported load touches an inside wall.
        right,back,front = (model.geom(name) for name in ("bin_side_1","bin_back","bin_inner_front"))
        inside = (abs(local[0])<=right.pos[0]-right.size[0]-radius+edge_pad
                  and front.pos[1]+front.size[1]+radius-edge_pad<=local[1]<=back.pos[1]-back.size[1]-radius+edge_pad
                  and .018<local[2]<spec.wall_height_m)
        held = bool(touch and inside)
        reached = abs(data.qpos[slide]-target)<.008 and abs(data.qvel[speed])<.018
        track.append({"target_m":target,"actual_m":float(data.qpos[slide]),"payload_local_m":local.tolist(),
                      "slide_speed_m_per_s":float(data.qvel[speed]),
                      "floor_contact":bool(touch),"inside_bin":bool(inside),"supported":held,
                      "frame_penetrations_m":contact_errors,"passed":bool(held and reached and not contact_errors)})
    return {"offset_m":offset,"stops":track,"passed":all(r["passed"] for r in track)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    rows = []
    for spec in drawer_cartridges():
        path = args.output/f"{spec.name}.xml"
        path.write_text(drawer_scene(spec))
        physical = mujoco.MjModel.from_xml_path(str(path))
        if physical.nu or physical.njnt!=1:
            raise ValueError("The independent native cartridge must have one passive joint and no actuator")
        experiments = [exercise(spec,offset) for offset in ((0.,0.),(-spec.width_m*.22,spec.depth_m*.18))]
        receipt = {"design":asdict(spec),"native_sha256":file_hash(path),"passive_native_slide":True,
                   "tested_motion":experiments,"passed":all(case["passed"] for case in experiments)}
        rows.append(receipt)
        print(spec.name,receipt["passed"],flush=True)
    accepted = sum(row["passed"] for row in rows)
    write_json(args.output/"summary.json",{"scope":"Independent native MuJoCo fixture cartridges, motor only in the bench",
                                         "designs":len(rows),"accepted":accepted,"results":rows})
    return int(accepted!=len(rows))


if __name__=="__main__":
    raise SystemExit(main())
