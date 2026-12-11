#!/usr/bin/env python3
"""Native camera, cloth picking and detailed rendering diagnostics; no episodes."""

import argparse
import base64
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from roboscenario.bedroom_textiles import BedroomTextiles
from roboscenario.native_snapshot import render_native_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--detail", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    room = BedroomTextiles()
    rows = []

    def save(name):
        frame = room.frame()
        (args.output / (name + ".jpg")).write_bytes(base64.b64decode(frame.pop("image")))
        (args.output / (name + ".json")).write_text(json.dumps(frame, indent=2) + "\n")
        rows.append(dict(view=name, pin=frame["pin"], selected=frame["selected"]))
        return frame

    try:
        for view in room.spec["views"]:
            room.view, room.orbit = view, None
            Image.fromarray(room.image()).save(args.output / (view + ".png"))
        room.move_fixture("wardrobe-left", True)
        while room.fixture_drives.goals:
            room.mj.mj_step(room.model, room.data, nstep=100)
        room.focus("wardrobe-linen")
        frame = save("linen-on-shelf")
        assert frame["pin"] is not None
        room.hands.selected = None
        room.point([frame["pin"]["x"], frame["pin"]["y"]])
        assert room.hands.selected == "wardrobe-linen", "Native shell pixels must select the linen"
        room.hands.pick()
        frame = save("linen-held")
        assert frame["pin"] is not None and frame["held"] == "wardrobe-linen"
        assert not room.textiles.supported("wardrobe-linen", room.mj)
        room.point([min(0.95, frame["pin"]["x"] + 0.04), frame["pin"]["y"]])
        moved = save("linen-moved")
        assert (
            np.linalg.norm(
                np.array(frame["textiles"]["wardrobe-linen"]["position_m"])
                - moved["textiles"]["wardrobe-linen"]["position_m"]
            )
            > 0.005
        )
        if args.detail:
            room.image()
            before = room.data.qpos.copy()
            snapshot = render_native_snapshot(
                room.model, room.data, room.renderer, width=960, height=600, circular_rods=True
            )
            assert np.array_equal(before, room.data.qpos), "Rendering changed physics"
            (args.output / "linen-held-detail.jpg").write_bytes(
                base64.b64decode(snapshot.pop("image"))
            )
            (args.output / "detail.json").write_text(json.dumps(snapshot, indent=2) + "\n")
        room.hands.release(place=True)
        assert room.hands.held is None
        room.focus("bedroom-phone")
        save("phone-on-table")
        room.hands.pick()
        save("phone-held")
        room.hands.release(place=True)
        assert not room.data.warning.number.any()
        result = dict(
            passed=True,
            views=rows,
            scene_identity=room.scene_identity,
            native_model_sha256=room.identity,
            implementation_sha256=room.candidate_scene.provenance[
                "candidate_implementation_sha256"
            ],
            renderer_implementation_sha256={
                name: hashlib.sha256(
                    (Path(__file__).resolve().parents[1] / "src/roboscenario" / name).read_bytes()
                ).hexdigest()
                for name in ("room_pbr.py", "native_snapshot.py")
            },
            native_cloth_pixel_selection=True,
            detailed_rendering=args.detail,
            generated_episodes=0,
            recording=False,
            current_room_promoted=False,
        )
        (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(dict(passed=True, output=str(args.output))), flush=True)
    finally:
        room.close()


if __name__ == "__main__":
    main()
