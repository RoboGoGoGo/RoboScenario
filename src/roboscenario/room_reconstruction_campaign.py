"""Run isolated capture → reconstruction → native execution for every room."""

import html
import json
import subprocess
import time
from pathlib import Path

from .room_rgbd_capture import sha256

ROOMS = ("living-room", "bedroom", "laundry")


def stage_result(command, log, evidence, *, cwd, predicate):
    """A successful process alone is insufficient: require its declared evidence."""
    started = time.monotonic()
    with Path(log).open("w") as stream:
        completed = subprocess.run(command, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT)
    result = dict(returncode=completed.returncode, wall_seconds=time.monotonic() - started)
    try:
        value = json.loads(Path(evidence).read_text())
        result["passed"] = bool(completed.returncode == 0 and predicate(value))
        result["evidence_sha256"] = sha256(evidence)
    except (OSError, ValueError, KeyError, TypeError) as error:
        result.update(passed=False, error=repr(error))
    return result


def write_campaign_inspector(output, campaign):
    cards = []
    for row in campaign["rooms"]:
        room = row["room"]
        status = "Passed" if row["passed"] else "Needs work — see retained stage evidence"
        links = []
        for label, relative in (
            ("Reconstruction and reserved views", f"{room}/reconstruction/index.html"),
            ("Before native control", f"{room}/execution/before/index.html"),
            ("After native control", f"{room}/execution/after/index.html"),
            ("Native collision checks", f"{room}/native/qualification.json"),
            ("Measured control effect", f"{room}/execution/execution.json"),
        ):
            if (output / relative).is_file():
                links.append(f'<li><a href="{relative}">{label}</a></li>')
        cards.append(
            f"<article><h2>{html.escape(room)}</h2><p>{status}</p><ul>{''.join(links)}</ul></article>"
        )
    document = """<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Three reconstructed rooms</title><style>
    body{margin:0;background:#f5f3ee;color:#26382e;font:16px system-ui;line-height:1.6}
    main{max-width:1100px;margin:auto;padding:30px}.rooms{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:18px}
    article{background:white;border:1px solid #d5dbcf;border-radius:12px;padding:20px}a{color:#31664a}ul{padding-left:20px}
    </style><main><h1>Three reconstructed rooms</h1>
    <p>Calibrated RGB-D mapping, a fused static surface, image-only camera localization,
    and preserved native robot articulation. Each room has independent reserved-view checks and native collision evidence.</p>
    <p>These captures come from controlled simulation with known mapping poses and simulator static masks.
    Geometry excludes movable assets; contact geometry is a voxel approximation with authored friction.
    Real-room transfer and learned task competence are untested.</p><div class="rooms">CARDS</div>
    <p><a href="campaign.json">Campaign evidence</a>. Existing source rooms remain available separately.</p></main></html>"""
    (output / "index.html").write_text(document.replace("CARDS", "".join(cards)))


def run_campaign(output, *, captures=None, voxel_size=0.03, width=256, height=192, samples=16):
    checkout = Path(__file__).resolve().parents[2]
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    capture_paths = {}
    if captures:
        manifest = Path(captures).resolve()
        supplied = json.loads(manifest.read_text())
        if set(supplied) != set(ROOMS):
            raise ValueError("Supply exactly living-room, bedroom and laundry capture directories")
        capture_paths = {
            room: (manifest.parent / value).resolve() for room, value in supplied.items()
        }
    script = str(checkout / "scripts/reconstruct-room.sh")
    started = time.monotonic()
    campaign = dict(
        schema="roboscenario-reconstruction-campaign-v1",
        completed=False,
        passed=False,
        rooms=[],
        real_world_transfer_qualified=False,
        full_task_policy_qualified=False,
        current_rooms_promoted=False,
    )
    for room in ROOMS:
        print(f"Reconstructing {room}", flush=True)
        folder = output / room
        folder.mkdir()
        stages = {}
        row = dict(room=room, passed=False, stages=stages)
        campaign["rooms"].append(row)
        try:
            capture = capture_paths.get(room, folder / "capture")
            if room not in capture_paths:
                stages["scan"] = stage_result(
                    ["bash", script, "scan", room, "--output", str(capture)],
                    folder / "scan.log",
                    capture / "capture.json",
                    cwd=checkout,
                    predicate=lambda value: len(value["frames"]) >= 18,
                )
                if not stages["scan"]["passed"]:
                    raise ValueError("Room scan failed; reconstruction was not attempted")
            capture_metadata = json.loads((capture / "capture.json").read_text())
            if capture_metadata.get("provenance", {}).get("room", room) != room:
                raise ValueError("Capture belongs to a different native room")
            # Existing captures must have genuinely separate query splits.
            if any(
                not any(f["split"] == split for f in capture_metadata["frames"])
                for split in ("mapping", "development", "heldout")
            ):
                raise ValueError("The campaign requires mapping, development and heldout frames")
            row.update(
                capture_directory=str(capture), capture_sha256=sha256(capture / "capture.json")
            )
            reconstruction = folder / "reconstruction"
            stages["reconstruction"] = stage_result(
                [
                    "bash",
                    script,
                    "build",
                    "--capture",
                    str(capture),
                    "--output",
                    str(reconstruction),
                    "--voxel-size",
                    str(voxel_size),
                    "--evaluate-heldout",
                ],
                folder / "reconstruction.log",
                reconstruction / "reconstruction.json",
                cwd=checkout,
                predicate=lambda value: (
                    value["passed"]
                    and value["heldout_evaluated"]
                    and any(q["split"] == "heldout" for q in value["queries"])
                ),
            )
            # A localization failure need not prevent independent collision/execution measurements.
            if (reconstruction / "surface/surface.json").is_file():
                native = folder / "native"
                stages["native"] = stage_result(
                    [
                        "bash",
                        script,
                        "native",
                        room,
                        "--surface",
                        str(reconstruction / "surface"),
                        "--output",
                        str(native),
                    ],
                    folder / "native.log",
                    native / "qualification.json",
                    cwd=checkout,
                    predicate=lambda value: value["passed"],
                )
                if stages["native"]["passed"]:
                    execution = folder / "execution"
                    stages["execution"] = stage_result(
                        [
                            "bash",
                            script,
                            "exercise",
                            room,
                            "--candidate",
                            str(native),
                            "--output",
                            str(execution),
                            "--width",
                            str(width),
                            "--height",
                            str(height),
                            "--samples",
                            str(samples),
                        ],
                        folder / "execution.log",
                        execution / "execution.json",
                        cwd=checkout,
                        predicate=lambda value: (
                            value["passed"]
                            and value["room"] == room
                            and value["qpos_effect_against_unchanged_control"] > 1e-10
                        ),
                    )
            row["passed"] = bool(
                {"reconstruction", "native", "execution"}.issubset(stages)
                and all(stage["passed"] for stage in stages.values())
            )
        except (OSError, ValueError, KeyError, TypeError) as error:
            row["error"] = repr(error)
        campaign["wall_seconds"] = time.monotonic() - started
        (output / "campaign.json").write_text(json.dumps(campaign, indent=2) + "\n")
        write_campaign_inspector(output, campaign)
        print(f"Completed {room}: passed={row['passed']}", flush=True)
    campaign.update(completed=True, passed=all(row["passed"] for row in campaign["rooms"]))
    (output / "campaign.json").write_text(json.dumps(campaign, indent=2) + "\n")
    write_campaign_inspector(output, campaign)
    return campaign
