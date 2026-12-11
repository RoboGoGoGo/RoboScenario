"""Write original tray assets and check cavity contact and load retention."""

import argparse
from dataclasses import asdict
from pathlib import Path

import mujoco
import numpy as np

from roboscenario.kitchen import file_hash, write_json
from roboscenario.kitchen_serveware import serving_trays, tray_model


def qualify(tray, offset):
    xml, assets = tray_model(tray, payload_offset=offset)
    model = mujoco.MjModel.from_xml_string(xml, assets)
    state = mujoco.MjData(model)
    for _ in range(2000):
        mujoco.mj_step(model, state)
    item, payload = model.body(tray.name).id, model.body("payload").id
    rotation = state.xmat[item].reshape(3, 3)
    local = rotation.T @ (state.xpos[payload] - state.xpos[item])
    contact = any({int(model.geom_bodyid[x.geom1]), int(model.geom_bodyid[x.geom2])} == {item, payload}
                  for x in state.contact[:state.ncon])
    radius = .007
    curved = np.maximum(np.abs(local[:2]) - np.array(
        [tray.length_m / 2 - tray.corner_m, tray.width_m / 2 - tray.corner_m]), 0.)
    inside = (np.linalg.norm(curved) + tray.wall_m + radius <= tray.corner_m
              and tray.wall_m < local[2] < tray.height_m - radius)
    rest = np.linalg.norm(state.qvel) < 0.015
    upright = rotation[2, 2] >= 0.995
    return {"started_offset_m": list(offset), "final_payload_m": local.tolist(), "contact": contact,
            "inside": bool(inside), "upright": bool(upright), "settled": bool(rest),
            "passed": bool(contact and inside and upright and rest)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    results = []
    for tray in serving_trays():
        folder = args.output / tray.name
        folder.mkdir()
        xml, mesh = tray_model(tray, native=True)
        model = mujoco.MjModel.from_xml_string(xml, mesh)
        assert model.nmesh == 1
        (folder / "model.xml").write_text(xml + "\n")
        (folder / "tray.obj").write_bytes(mesh["tray.obj"])
        rows = [qualify(tray, center) for center in (
            (0., 0.), (.39 * tray.length_m, .35 * tray.width_m),
            (-.35 * tray.length_m, -.38 * tray.width_m),
        )]
        passed = all(row["passed"] for row in rows)
        result = {"design": asdict(tray), "checks": rows, "passed": passed,
                  "mesh_sha256": file_hash(folder / "tray.obj"),
                  "object_sha256": file_hash(folder / "model.xml")}
        write_json(folder / "asset-receipt.json", result)
        results.append(result)
        print(tray.name, passed, flush=True)
    write_json(args.output / "summary.json", {
        "scope": "Native MuJoCo contact and geometrically separate tray assets, no robot trials",
        "authored_assets": len(results), "accepted_assets": sum(row["passed"] for row in results),
        "checks": sum(len(row["checks"]) for row in results), "results": results,
    })
    return int(not all(row["passed"] for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
