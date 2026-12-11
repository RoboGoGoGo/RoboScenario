"""Check full-source rigid pillows through existing native room interactions.

This checks the room's explicitly assisted inspection hand, not a robot grasp.
No robot episode or Workspace job is created.
"""

import argparse
import hashlib
import json
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from roboscenario.domestic import DomesticRoom
from roboscenario.pillow_room_detail import PILLOWS, import_pillow_sdf_assets
from roboscenario.source_pillow_detail import candidate_asset_root as convex_asset_root
from roboscenario.source_pillow_detail import import_source_pillows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("runs/source-pillows-room-contact-v1"))
    parser.add_argument("--contact", choices=("sdf", "convex"), default="sdf")
    parser.add_argument("--assets", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)

    def process(xml):
        importer = import_source_pillows if args.contact == "convex" else import_pillow_sdf_assets
        return ET.tostring(importer(ET.fromstring(xml),asset_root=args.assets), encoding="unicode")

    scene = DomesticRoom("living-room", 4101, detail_processor=process)
    results = []
    try:
        for seed in scene.spec["seeds"]:
            for name, _ in PILLOWS:
                scene.reset(seed)
                before = scene.data.qpos.copy()
                body = scene.hands.bodies[name]
                start = scene.data.xipos[body].copy()
                assert scene.hands._supported(body), (name, "initial support")
                started = time.monotonic()
                scene.hands.select(name)
                scene.hands.pick()
                held = scene.data.xipos[body].copy()
                assert held[2] - start[2] > 0.12 and scene.hands.held == name
                assert not scene.hands._supported(body), (name, "pick clearance")
                scene.hands._move(held + [0.12, -0.12, 0.03])
                moved = scene.data.xipos[body].copy()
                assert np.linalg.norm((moved - held)[:2]) > 0.12
                scene.hands.release(place=True)
                assert scene.hands.held is None and scene.hands._supported(body)
                velocity = scene.hands._velocity(body)
                assert np.linalg.norm(velocity[:3]) < .15 and np.linalg.norm(velocity[3:]) < .03, dict(asset=name,phase="placed",velocity=velocity.tolist())
                assert not scene.data.xfrc_applied.any() and not scene.data.qfrc_applied.any()
                placed = scene.data.xipos[body].copy()
                scene.hands.select(name)
                scene.hands.pick()
                lifted = scene.data.xipos[body, 2]
                scene.hands.release(place=False)
                assert scene.hands.held is None and scene.hands._supported(body)
                velocity = scene.hands._velocity(body)
                assert np.linalg.norm(velocity[:3]) < .15 and np.linalg.norm(velocity[3:]) < .03, dict(asset=name,phase="dropped",velocity=velocity.tolist())
                assert lifted - scene.data.xipos[body, 2] > 0.1
                assert not scene.data.xfrc_applied.any() and not scene.data.qfrc_applied.any()
                assert np.isfinite(scene.data.qpos).all() and np.isfinite(scene.data.qvel).all()
                assert not any(w.number for w in scene.data.warning)
                scene.reset(seed)
                np.testing.assert_array_equal(before, scene.data.qpos)
                result = dict(
                    seed=seed,
                    asset=name,
                    lift_m=float(held[2] - start[2]),
                    moved_m=float(np.linalg.norm((moved - held)[:2])),
                    placed_position_m=placed.tolist(),
                    wall_seconds=time.monotonic() - started,
                    exact_reset=True,
                    recording=False,
                )
                print(json.dumps(result), flush=True)
                results.append(result)
        receipt = dict(
            passed=True,
            mujoco=scene.mj.__version__,
            results=results,
            original_visuals_retained=True,
            model_sha256=scene.identity,
            contact_profile=args.contact,
            asset_manifest_sha256={slug:hashlib.sha256(((args.assets or convex_asset_root())/slug/"manifest.json").read_bytes()).hexdigest() for _,slug in PILLOWS} if args.contact=="convex" else {},
            source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            scope="Existing assisted native room pick/move/place/drop and reset for two rigid source pillows across all listed seeds; no fabric or robot grasp qualification.",
            recording=False,
        )
        (args.output / "qualification.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(json.dumps(receipt), flush=True)
    finally:
        if scene.renderer is not None:
            scene.renderer.close()


if __name__ == "__main__":
    main()
