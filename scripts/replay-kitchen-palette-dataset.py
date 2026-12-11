"""Rerender exact native demonstration motions with a different training palette."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

import numpy as np
from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from robogogogo.workbench.episodes import Episode, EpisodeWriter

from roboscenario.kitchen import digest, file_hash, write_json
from roboscenario.kitchen_audit import observation_hash
from roboscenario.kitchen_data import collect_training
from roboscenario.kitchen_tasks import register_tasks


def replay(archive, base, treatment, row, output):
    original = Episode(archive)
    env = make_environment(TaskConfig.from_dict(treatment))
    source = make_environment(TaskConfig.from_dict(base))
    writer = None
    try:
        eligible = False
        # Match the archived unstyled observations before using the new scene.
        for _ in range(6):
            init = source.reset(row["seed"])
            if observation_hash(init) == observation_hash(original.observation(0)):
                eligible = True
                break
        if not eligible:
            raise ValueError("The exact source archive reset no longer reproduces")
        expected = (source.env.sim.data.qpos.copy(), source.env.sim.data.qvel.copy())
        source.close()
        matched = False
        for _ in range(6):
            candidate = env.reset(row["seed"])
            observed = env.env.sim.data.qpos, env.env.sim.data.qvel
            if (all(np.array_equal(a,b) for a,b in zip(observed,expected,strict=True))
                    and np.array_equal(init.state,candidate.state)):
                matched = True
                break
        if not matched or observation_hash(candidate) == observation_hash(init):
            raise ValueError("The palette did not create matched physics and different public pixels")
        writer = EpisodeWriter(output, env.spec, candidate, seed=row["seed"], policy={
            "name": "native-palette-demonstration-replay", "runtime": {
                "source_archive_sha256": row["source_archive_sha256"],
                "uses_privileged_state": bool(original.manifest["policy"]["runtime"]["uses_privileged_state"]),
            },
        })
        exact_states = 0
        for tick, action in enumerate(original.data["action"], 1):
            result = env.step(action)
            if (not np.array_equal(result.observation.state, original.data["state"][tick])
                    or not np.isclose(result.reward, original.data["reward"][tick-1])
                    or ((result.terminated or result.truncated) and tick != original.steps)):
                raise ValueError(f"Palette replay diverged physically at step {tick}")
            exact_states += 1
            writer.append(action, result)
        if not result.success or not original.summary()["success"]:
            raise ValueError("The exact replay did not preserve the successful native demonstration")
        path = output/f"{row['group']}-seed-{row['seed']}.zip"
        writer.save(path, end_reason="native_success")
        verified = Episode(path)
        if not verified.summary()["success"] or verified.steps != exact_states:
            raise ValueError("Reopened palette archive does not preserve the physically matched trace")
        row.update(success=True, steps=verified.steps, archive=path.name, archive_sha256=file_hash(path),
                   demonstrated_states_matched=exact_states, matched_reset_qpos_qvel=True)
    finally:
        if writer is not None:
            writer.close()
        env.close()
        source.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("palette_plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--room", action="append", default=[])
    args = parser.parse_args()
    archive_paths, evidence = collect_training([args.control])
    control_plan = json.loads((args.control/"plan.json").read_text())
    alt_plan = json.loads(args.palette_plan.read_text())
    base, changed = [{g["id"]:g for g in plan["groups"]} for plan in (control_plan,alt_plan)]
    if base.keys() != changed.keys() or control_plan["suite"]["seeds"] != alt_plan["suite"]["seeds"]:
        raise ValueError("Keep demonstration identities and seeds fixed for a palette replay")
    work = [(path,receipt) for path,receipt in zip(archive_paths,evidence["kept"],strict=True)
            if not args.room or base[receipt["group"]]["room"] in args.room]
    if not work or (args.room and {base[r["group"]]["room"] for _,r in work} != set(args.room)):
        raise ValueError("Choose rooms with successful, allowed training demonstrations")
    register_tasks()
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output/"plan.json",alt_plan)
    cases = []
    for path, receipt in work:
        key = receipt["group"]
        original, spec = base[key], changed[key]
        no_appearance = deepcopy(spec["config"])
        room = no_appearance["kwargs"]["room_blueprint"]
        if (digest(room.pop("appearance")) != room.pop("appearance_sha256") or no_appearance != original["config"]
                or spec["split"] != original["split"] or spec["room"] != original["room"]):
            raise ValueError("A palette dataset must preserve the declared training geometry and program")
        row = {"group": key, "room": spec["room"], "split": "training", "seed": receipt["seed"],
               "source_archive_sha256": receipt["sha256"], "error": None, "archive": None,
               "steps": 0, "success": None}
        try:
            replay(path,original["config"],spec["config"],row,args.output)
        except (RuntimeError, ValueError) as error:
            row["error"] = f"{type(error).__name__}: {error}"
        cases.append(row)
        print(json.dumps(row),flush=True)
    write_json(args.output/"summary.json", {"scope": "Identical native actions with original material variants",
                                           "plan_sha256": digest(alt_plan), "episodes": cases,
                                           "successes": sum(row["success"] is True for row in cases),
                                           "errors": sum(row["error"] is not None for row in cases)})
    return int(any(row["error"] is not None for row in cases))


if __name__ == "__main__":
    raise SystemExit(main())
