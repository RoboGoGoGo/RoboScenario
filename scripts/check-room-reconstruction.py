#!/usr/bin/env python3
"""Verify all saved three-room evidence before selecting a local inspector release."""

import argparse
import json
from pathlib import Path

from roboscenario.room_observation_export import verify_observation_bundle
from roboscenario.room_reconstruction_campaign import ROOMS
from roboscenario.room_reconstruction_native import verify_surface
from roboscenario.room_rgbd_capture import local_file, read_capture, sha256
from roboscenario.room_visual_localization import VisualLandmarkMap


def verify_campaign(folder):
    folder = Path(folder).resolve()
    campaign = json.loads((folder / "campaign.json").read_text())
    assert campaign["schema"] == "roboscenario-reconstruction-campaign-v1"
    assert campaign["completed"] and campaign["passed"]
    assert [row["room"] for row in campaign["rooms"]] == list(ROOMS)
    checked_resources = {}
    rooms = []
    for row in campaign["rooms"]:
        room = row["room"]
        root = folder / room
        assert row["passed"]
        evidence = dict(
            reconstruction="reconstruction/reconstruction.json",
            native="native/qualification.json",
            execution="execution/execution.json",
        )
        for stage, relative in evidence.items():
            stage_result = row["stages"][stage]
            assert stage_result["passed"] and stage_result["returncode"] == 0
            assert sha256(root / relative) == stage_result["evidence_sha256"]
        capture = Path(row["capture_directory"])
        assert sha256(capture / "capture.json") == row["capture_sha256"]
        metadata, _ = read_capture(capture, split="mapping")
        mapping_ids = [frame["id"] for frame in metadata["frames"] if frame["split"] == "mapping"]
        reconstruction = json.loads((root / evidence["reconstruction"]).read_text())
        assert reconstruction["passed"] and reconstruction["heldout_evaluated"]
        assert reconstruction["input_capture_sha256"] == row["capture_sha256"]
        assert not reconstruction["used_native_geometry_for_fusion"]
        assert not reconstruction["used_query_pose_for_localization"]
        for name, expected in reconstruction["implementation_sha256"].items():
            assert (
                sha256(Path(__file__).resolve().parents[1] / "src/roboscenario" / name) == expected
            ), name
        assert all(
            q["geometry"]["passed"] and q["localization_passed"] for q in reconstruction["queries"]
        )
        fresh = [q for q in reconstruction["queries"] if q["split"] == "heldout"]
        assert fresh
        surface = verify_surface(root / "reconstruction/surface")
        assert surface["mapping_frame_ids"] == mapping_ids
        visual = VisualLandmarkMap.load(root / "reconstruction/visual-map")
        assert [r["id"] for r in visual.landmarks] == mapping_ids
        native = json.loads((root / evidence["native"]).read_text())
        assert native["room"] == room and native["passed"]
        assert (
            native["original_native_state_unchanged"] and native["native_contact_probe"]["passed"]
        )
        assert (
            native["original_native_model_sha256"] == metadata["provenance"]["native_model_sha256"]
        )
        assert native["reconstructed_surface_sha256"] == sha256(
            root / "reconstruction/surface/surface.json"
        )
        for name, expected in native["candidate_files_sha256"].items():
            assert sha256(local_file(root / "native", name)) == expected
        for path, expected in native["source_resources_sha256"].items():
            if path not in checked_resources:
                checked_resources[path] = sha256(path)
            assert checked_resources[path] == expected, path
        execution = json.loads((root / evidence["execution"]).read_text())
        assert execution["room"] == room and execution["passed"]
        assert execution["qpos_effect_against_unchanged_control"] > 1e-10
        assert execution["after_time_s"] > execution["before_time_s"]
        for state in ("before", "after"):
            bundle = verify_observation_bundle(root / "execution" / state)
            assert bundle["passed"] and bundle["room"] == room
        rooms.append(
            dict(
                room=room,
                passed=True,
                reserved_queries=len(fresh),
                maximum_reserved_translation_error_m=max(
                    q["localization_error"]["translation_m"] for q in fresh
                ),
                maximum_reserved_rotation_error_deg=max(
                    q["localization_error"]["rotation_deg"] for q in fresh
                ),
            )
        )
    return dict(
        passed=True,
        rooms=rooms,
        checked_unique_native_resources=len(checked_resources),
        campaign_sha256=sha256(folder / "campaign.json"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("--set-current", action="store_true")
    args = parser.parse_args()
    result = verify_campaign(args.campaign)
    if args.set_current:
        runs = Path(__file__).resolve().parents[1] / "runs"
        folder = args.campaign.resolve()
        if not folder.is_relative_to(runs):
            raise ValueError("Select a campaign within this checkout's runs directory")
        pointer = dict(
            schema="roboscenario-reconstruction-release-v1",
            campaign=str(folder.relative_to(runs)),
            campaign_sha256=result["campaign_sha256"],
        )
        temporary = runs / "room-reconstructions-current.json.tmp"
        temporary.write_text(json.dumps(pointer, indent=2) + "\n")
        temporary.replace(runs / "room-reconstructions-current.json")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
