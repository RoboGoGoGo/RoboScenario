"""Compare frozen observation-only checkpoints on exact paired native resets."""

import argparse
import hashlib
import json
from pathlib import Path

from robogogogo.workbench.backends import make_environment
from robogogogo.workbench.contracts import TaskConfig
from robogogogo.workbench.episodes import Episode, EpisodeWriter
from robogogogo.workbench.policies import ProcessPolicy

from roboscenario.kitchen import digest, file_hash, write_json


def initial_receipt(env, observation):
    rgb_state = hashlib.sha256(observation.state.tobytes())
    for name, pixels in sorted(observation.images.items()):
        rgb_state.update(name.encode())
        rgb_state.update(pixels.tobytes())
    native_state = hashlib.sha256(env.env.sim.data.qpos.tobytes())
    native_state.update(env.env.sim.data.qvel.tobytes())
    return {"public_observation_sha256": rgb_state.hexdigest(), "native_state_sha256": native_state.hexdigest(),
            "public_proprio_sha256": hashlib.sha256(observation.state.tobytes()).hexdigest(),
            "instruction": env.spec.config.instruction, "horizon": env.spec.config.max_steps,
            "config_sha256": digest(env.spec.config.to_dict())}


def trial(config, seed, destination, name, command, *, expected=None, match_fields=None):
    mismatches = []
    for _ in range(8 if expected else 1):
        env, controller, writer = make_environment(config), None, None
        try:
            obs = env.reset(seed)
            obs.validate(env.spec)
            receipt = initial_receipt(env, obs)
            fields = receipt.keys() if match_fields is None else match_fields
            if expected and any(receipt[key] != expected.get(key) for key in fields):
                mismatches.append(receipt)
                continue
            with (destination / f"{name}.log").open("x") as stderr:
                controller = ProcessPolicy(command, env.spec, seed=seed, stderr=stderr)
                if controller.metadata.get("uses_privileged_state") is not False:
                    raise ValueError("Checkpoint must declare its observation-only inference contract")
                writer = EpisodeWriter(destination, env.spec, obs, seed=seed,
                                       policy={"name": name, "runtime": controller.metadata})
                for _ in range(config.max_steps):
                    action = env.spec.validate_action(controller.act(obs, instruction=env.spec.config.instruction))
                    outcome = env.step(action)
                    obs = outcome.observation
                    obs.validate(env.spec)
                    writer.append(action, outcome)
                    if outcome.terminated or outcome.truncated:
                        break
                archive = destination / f"{name}.zip"
                writer.save(archive, end_reason="native_success" if outcome.success else "horizon")
                record = Episode(archive)
                if record.summary()["success"] is not outcome.success:
                    raise ValueError("Native outcome does not match the reopened archive")
                return {"status": "completed", "success": outcome.success, "steps": record.steps,
                        "receipt": receipt, "rejected_starts": mismatches, "archive": archive.name,
                        "archive_sha256": file_hash(archive), "weights_sha256": controller.metadata["weights_sha256"]}
        except Exception as error:  # Keep failed cases in the scheduled denominator.
            return {"status": "error", "error": f"{type(error).__name__}: {error}",
                    "rejected_starts": mismatches}
        finally:
            if writer is not None:
                writer.close()
            if controller is not None:
                controller.close()
            env.close()
    return {"status": "reset_mismatch", "rejected_starts": mismatches}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--control", type=Path, required=True)
    parser.add_argument("--contact", type=Path, required=True)
    parser.add_argument("--model-entry", type=Path, required=True)
    parser.add_argument("--model-python", type=Path, required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    groups = [row for row in plan["groups"] if row["split"] == "evaluation"
              and row["config"]["task"] == args.task]
    if not groups:
        raise ValueError("No selected held-out groups")
    model_args = [str(args.model_python), "-c",
                  'import os, runpy, sys; sys.path.append(os.environ["ROBOGOGOGO_CORE_DEPS"]); '
                  'sys.path.insert(0, str(__import__("pathlib").Path(sys.argv[1]).resolve().parent)); '
                  'runpy.run_path(sys.argv.pop(1), run_name="__main__")',
                  str(args.model_entry), "serve", "--replan", "3", "--checkpoint"]
    outputs = {"control": args.control, "contact": args.contact}
    provenance = {name: json.loads((folder / "checkpoint.json").read_text()) for name, folder in outputs.items()}
    for field in ("contract", "seed", "fit_archive_sha256", "validation_archive_sha256"):
        if provenance["control"][field] != provenance["contact"][field]:
            raise ValueError(f"The ablation differs in more than contact supervision: {field}")
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "protocol.json", {"plan_sha256": digest(plan), "seed": plan["suite"]["seeds"],
               "scheduled_groups": [g["id"] for g in groups], "model_source_sha256": file_hash(args.model_entry),
               "checkpoints": {name: {"sha256": data["weights_sha256"], "aux_weight": data["aux_weight"]}
                               for name, data in provenance.items()}})
    results = []
    for group in groups:
        config = TaskConfig.from_dict(group["config"])
        for seed in plan["suite"]["seeds"]:
            folder = args.output / f"{group['id']}-seed-{seed}"
            folder.mkdir()
            control = trial(config, seed, folder, "control", model_args + [str(args.control)])
            candidate = (trial(config, seed, folder, "contact", model_args + [str(args.contact)],
                               expected=control["receipt"]) if control["status"] == "completed"
                         else {"status": "control_error"})
            row = {"group": group["id"], "seed": seed, "control": control, "contact": candidate}
            results.append(row)
            write_json(folder / "pair.json", row)
            print(group["id"], seed, control.get("success"), candidate.get("success"), candidate["status"], flush=True)
    matched = [row for row in results if row["contact"]["status"] == "completed"]
    write_json(args.output / "summary.json", {"scope": "Exact paired full-horizon learned policies",
               "task": args.task, "matched": len(matched), "scheduled": len(results),
               "control_successes": sum(row["control"]["success"] is True for row in matched),
               "contact_successes": sum(row["contact"]["success"] is True for row in matched),
               "episodes": results})
    return 0 if len(matched) == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
