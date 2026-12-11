"""Export original pantry packages and check their mass, support and response to sliding."""

import argparse
from dataclasses import asdict
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_pantry import package_scene, pantry_packages


def bench(spec, xml, files, yaw):
    model = mujoco.MjModel.from_xml_string(xml, files)
    data = mujoco.MjData(model)
    body = model.body(spec.name).id
    data.qpos[3:7] = (np.cos(yaw/2),0.,0.,np.sin(yaw/2))
    for _ in range(375):
        mujoco.mj_step(model,data)
    before = data.xpos[body].copy()
    for _ in range(100):
        # Apply a repeatable low side push rather than a tipping moment at the COM.
        force = 11.0*spec.mass
        data.xfrc_applied[body,0] = force
        data.xfrc_applied[body,4] = (.009-spec.size[2]/2)*force
        mujoco.mj_step(model,data)
    data.xfrc_applied[body] = 0
    for _ in range(500):
        mujoco.mj_step(model,data)
    contacts = [{model.geom(c.geom1).name,model.geom(c.geom2).name} for c in data.contact[:data.ncon]]
    move = float(data.xpos[body,0]-before[0])
    speed = float(np.linalg.norm(data.qvel[:3]))
    tilt = float(data.xmat[body].reshape(3,3)[2,2])
    supported = {"bench","package_contact"} in contacts
    mass = float(model.body_mass[body])
    return {"yaw_rad":yaw,"slide_m":move,"settled_speed_m_per_s":speed,"vertical_alignment":tilt,
            "physical_support":supported,"mass_kg":mass,
            "passed": bool(abs(mass-spec.mass)<1e-8 and .015<move<.30 and speed<.01 and tilt>.998 and supported)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    rows = []
    for asset in pantry_packages().values():
        folder = args.output/asset.name
        folder.mkdir()
        for name,native in (("standalone",False),("native",True)):
            source = folder/name
            source.mkdir()
            xml,files = package_scene(asset,native=native)
            (source/"model.xml").write_text(xml)
            for mesh,payload in files.items():
                (source/mesh).write_bytes(payload)
            if not native:
                tests = [bench(asset,xml,files,angle) for angle in (0.,np.pi/5)]
        row = {"design":asdict(asset),"tests":tests,"passed":all(test["passed"] for test in tests),
               "native_assets":{path.name:file_hash(path) for path in sorted((folder/"native").iterdir())}}
        rows.append(row)
        write_json(folder/"asset-receipt.json",row)
        print(asset.name,row["passed"],flush=True)
    accepted = sum(row["passed"] for row in rows)
    write_json(args.output/"summary.json",{"scope":"Original visual assets and standalone contact physics",
                                         "authored":len(rows),"accepted":accepted,"results":rows})
    return int(accepted!=len(rows))


if __name__=="__main__":
    raise SystemExit(main())
