"""Headless actuator diagnostic. Run using Isaac Sim's python.sh."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def main():
    from roboscenario.curriculum.stage import configure, position
    from roboscenario.curriculum.tasks import score

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("part", help="Exact part display name")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    package = json.loads(args.package.read_text())
    scene = package["scene"]
    (task,) = [
        t
        for t in package["tasks"]
        if t["skill"] == "actuate" and scene["objects"][t["roles"]["part"]]["label"] == args.part
    ]
    episode = dict(
        task_id=task["id"], frames=[], controller="direct-drive-diagnostic", source=scene["source"]
    )
    app = None
    try:
        from isaacsim import SimulationApp

        app = SimulationApp({"headless": True})
        import omni.timeline
        import omni.usd

        context = omni.usd.get_context()
        if not context.open_stage(str(Path(scene["source"]).resolve())):
            raise RuntimeError("Could not open stage")
        for _ in range(1800):
            app.update()
            if context.get_stage_loading_status()[2] == 0:
                break
        else:
            raise RuntimeError("Stage load timeout")
        stage = context.get_stage()
        drive = configure(stage, package, task)
        reset = task["reset"]
        timeline = omni.timeline.get_timeline_interface()
        timeline.play()
        for step in range(task["budget"] + 1):
            app.update()
            episode["frames"].append(
                dict(step=step, joint=reset["joint"], position=position(stage, reset))
            )
            if step == 0:
                drive.GetTargetPositionAttr().Set(reset["target"])
        timeline.stop()
    except Exception as exc:
        episode["error"] = repr(exc)
    finally:
        args.output.write_text(json.dumps(episode, allow_nan=False, indent=2) + "\n")
        if app:
            app.close()
    outcome = score(task, episode)
    print(json.dumps(outcome))
    return int(outcome["status"] != "success")


if __name__ == "__main__":
    raise SystemExit(main())
