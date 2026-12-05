"""Immutable, bounded jobs using RoboGoGoGo's native episode recorder."""

import hashlib
import json
import os
import platform
import time
import uuid
from pathlib import Path

from . import __version__


def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def program_digest():
    # Hash the actual installed recipe/validator/job code, including uncommitted source edits.
    return {
        name: sha256(Path(__file__).with_name(name))
        for name in (
            "platform.py",
            "providers.py",
            "drivers.py",
            "composition.py",
            "composition_backend.py",
            "composition_monitor.py",
            "skills.py",
            "maniskill.py",
            "scenario.py",
            "native.py",
            "generate.py",
            "world.py",
            "workcell.py",
            "programs.py",
            "bindings.py",
            "validators.py",
            "assets.py",
            "ycb-assets.json",
        )
    }


def create_generation_report(output):
    """Publish a complete report; cancellation must never expose a partial HTML file."""
    from robogogogo.workbench.report import create_report

    output = Path(output)
    temporary = output / (".report-" + uuid.uuid4().hex + ".html")
    try:
        create_report(output, temporary, camera_samples=40)
        os.link(temporary, output / "report.html")  # Atomic and exclusive on the same filesystem.
    finally:
        temporary.unlink(missing_ok=True)


def generate(scenario, output, *, report=False, live_output=None, realtime=False):
    from robogogogo.workbench import contracts, episodes, maniskill_backend, robosuite_backend
    from robogogogo.workbench.episodes import Episode, EpisodeWriter

    from .bindings import make_binding, make_program

    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    publisher = None
    if live_output is not None:
        from robogogogo.workbench.live import ScenePublisher

        publisher = ScenePublisher(live_output)
    provenance = {
        "schema": "roboscenario-provenance-v1",
        "version": __version__,
        "python": platform.python_version(),
        "source_sha256": program_digest(),
        "execution_source_sha256": {
            module.__name__: sha256(module.__file__)
            for module in (contracts, episodes, robosuite_backend, maniskill_backend)
        },
        "scenario": scenario.to_dict(),
        **({"resolution": scenario.resolution_lock} if scenario.composition is not None else {}),
        "execution_fidelity": "native physics and controller actions",
        "teacher_uses_privileged_state": True,
        "learner_inputs": "named RGB cameras and declared robot proprioception; no object/goal pose",
        "seed_demonstrations": 0,
        "realtime_pacing": realtime,
        "live_preview": live_output is not None,
        "split_rule": "Distinct episode/layout seeds; same task and object family. No cross-task claim.",
        "complete": False,
    }
    write_json(output / "scenario.json", provenance)
    rows = []
    summary = {
        "schema": "robogogogo-workbench-run-v1",
        "origin": "simulation",
        "policy": "roboscenario-script",
        "tasks": [scenario.task_config().to_dict()],
        "seeds": [seed for _, seed in scenario.attempts()],
        "episodes": rows,
        "complete": False,
        "scope": "Scripted teacher generation; no learned-policy score.",
    }
    write_json(output / "summary.json", summary)
    interrupted = None
    try:
        attempts = list(scenario.attempts())
        for episode_index, (split, seed) in enumerate(attempts, start=1):
            env, writer = None, None
            trial_started = time.perf_counter()
            row = {
                "task_index": 0,
                "backend": scenario.task_config().backend,
                "task": scenario.task_config().task,
                "robots": list(scenario.task_config().robots),
                "seed": seed,
                "split": split,
                "steps": 0,
                "status": "error",
                "error": None,
                "success": None,
                "total_reward": 0.0,
                "episode": None,
            }
            params = scenario.behavior_parameters(seed)
            try:
                env = make_binding(scenario)
                observation = env.reset(seed)
                program = make_program(env, params)
                runtime = {
                    "uses_privileged_state": True,
                    "effective_instruction": scenario.instruction,
                    "uses_instruction": False,
                    "recipe": scenario.recipe,
                    **(
                        {"resolution": scenario.resolution_lock}
                        if scenario.composition is not None
                        else {}
                    ),
                    "source_sha256": provenance["source_sha256"],
                    "behavior_parameters": params,
                    "scene_parameters": env.parameters,
                }
                writer = EpisodeWriter(
                    output,
                    env.spec,
                    observation,
                    seed=seed,
                    policy={"name": "roboscenario-script", "runtime": runtime},
                )
                print(
                    f"[generate] {split} seed={seed}: {scenario.task_config().task} ready",
                    flush=True,
                )
                generation = {
                    "episode": episode_index,
                    "episodes": len(attempts),
                    "split": split,
                    "kind": "generation",
                }
                if publisher:
                    publisher.publish(
                        env.spec,
                        observation,
                        phase="ready",
                        seed=seed,
                        diagnostics={"generation": generation},
                        force=True,
                    )
                clock = time.monotonic()

                def record(action, result, stage):
                    nonlocal observation, clock
                    result.diagnostics.setdefault("scenario", {})["behavior_stage"] = stage
                    writer.append(action, result)
                    row["steps"] += 1
                    row["total_reward"] += result.reward
                    row["success"] = result.success
                    row["validator"] = result.diagnostics["scenario"]
                    observation = result.observation
                    if realtime:
                        time.sleep(
                            max(
                                0,
                                clock + 1 / env.spec.config.control_hz - time.monotonic(),
                            )
                        )
                        clock = time.monotonic()
                    if publisher:
                        publisher.publish(
                            env.spec,
                            observation,
                            phase="episode_complete"
                            if result.terminated or result.truncated
                            else "running",
                            step=row["steps"],
                            seed=seed,
                            action=action,
                            reward=result.reward,
                            success=result.success,
                            diagnostics={**result.diagnostics, "generation": generation},
                            force=result.terminated or result.truncated,
                        )
                    if result.terminated or result.truncated:
                        row["status"] = "terminated" if result.terminated else "truncated"

                if hasattr(program, "run"):
                    program.run(record)
                    if row["status"] == "error":
                        row["status"] = "teacher_finished"
                else:
                    for _ in range(scenario.max_steps):
                        action, stage = program.act(observation.state)
                        action = env.spec.validate_action(action)
                        result = env.step(action)
                        record(action, result, stage)
                        if result.terminated or result.truncated:
                            break
            except Exception as error:
                row["error"] = f"{type(error).__name__}: {error}"
            except (KeyboardInterrupt, SystemExit) as error:
                interrupted = error
                row["status"], row["error"] = "interrupted", type(error).__name__
            finally:
                try:
                    if writer is not None and writer.results:
                        archive = output / f"{split}-{seed:06d}.zip"
                        writer.save(archive, end_reason=row["status"])
                        episode = Episode(archive)
                        row["episode"] = archive.name
                        row["episode_sha256"] = sha256(archive)
                        row["steps"] = episode.steps
                        row["scene_parameters"] = env.parameters
                        row["behavior_parameters"] = params
                except Exception as error:
                    row["status"] = "error"
                    row["error"] = f"Artifact error: {type(error).__name__}: {error}"
                finally:
                    for resource in (writer, env):
                        try:
                            if resource is not None:
                                resource.close()
                        except Exception as error:
                            row["status"], row["error"] = "error", f"Cleanup error: {error}"
                row["wall_seconds"] = time.perf_counter() - trial_started
                rows.append(row)
                write_json(output / "summary.json", summary)
            print(
                f"[generate] seed={seed} {row['status']} success={row['success']} "
                f"steps={row['steps']} error={row['error']}",
                flush=True,
            )
            if interrupted:
                break
    finally:
        attempted = len(rows)
        successes = sum(r["success"] is True and r["error"] is None for r in rows)
        summary.update(
            {
                "complete": interrupted is None and attempted == len(summary["seeds"]),
                "attempted": attempted,
                "successful": successes,
                "errors": sum(r["error"] is not None for r in rows),
                "completed": sum(r["error"] is None for r in rows),
                "success_rate": successes / attempted if attempted else None,
                "wall_seconds": time.perf_counter() - started,
            }
        )
        write_json(output / "summary.json", summary)
        provenance["complete"] = summary["complete"]
        write_json(output / "scenario.json", provenance)
    if interrupted:
        raise interrupted
    if report:
        create_generation_report(output)
    return summary


def export_policy_dataset(directory):
    """Index existing validated archives using RoboPolicy's own contract functions."""
    from robogogogo.workbench.episodes import Episode
    from robogogogo_sdk.datasets import canonical_contract, contract_hash

    directory = Path(directory)
    summary = json.loads((directory / "summary.json").read_text())
    if summary.get("complete") is not True or summary.get("errors") != 0:
        raise ValueError("Export needs a finished generation job without runtime/artifact errors")
    target = directory / "dataset.json"
    if target.exists():
        raise FileExistsError("Dataset index already exists; existing evidence is preserved")
    contract, rows = None, []
    for row in summary["episodes"]:
        name = row["episode"]
        if not isinstance(name, str) or Path(name).name != name:
            raise ValueError("Episode must be a local archive filename")
        path = directory / name
        if path.is_symlink() or sha256(path) != row["episode_sha256"]:
            raise ValueError("Episode file changed since generation")
        episode = Episode(path)
        current = canonical_contract(episode.spec.to_dict())
        if contract is None:
            contract = current
        if contract_hash(contract) != contract_hash(current):
            raise ValueError("Episodes have different observation/action contracts")
        if row["split"] not in ("train", "validation") or episode.manifest["seed"] != row["seed"]:
            raise ValueError("Invalid split or episode seed")
        rows.append(
            {
                "path": name,
                "sha256": row["episode_sha256"],
                "split": row["split"],
                "layout_seed": row["seed"],
                "instruction": episode.spec.config.instruction,
                "steps": episode.steps,
                "success": episode.summary()["success"],
            }
        )
    if any(
        not any(r["split"] == split and r["success"] is True for r in rows)
        for split in ("train", "validation")
    ):
        raise ValueError(
            "Need at least one successful episode in each split; failures are retained"
        )
    seeds = [
        {r["layout_seed"] for r in rows if r["split"] == split} for split in ("train", "validation")
    ]
    if seeds[0] & seeds[1]:
        raise ValueError("Train/validation layout seeds overlap")
    manifest = {
        "schema": "robopolicy-dataset-v1",
        "complete": True,
        "benchmark": "roboscenario-"
        + (
            json.loads((directory / "scenario.json").read_text())["scenario"].get("recipe")
            or "components-v1"
        ),
        "name": "Program · " + rows[0]["instruction"][:108]
        if contract["task"] == "WorkcellProgram"
        else "RoboScenario · " + rows[0]["instruction"][:100],
        "camera": "agentview"
        if "agentview" in contract["camera_shapes"]
        else next(iter(contract["camera_shapes"])),
        "episodes": rows,
        "contract": contract,
        "contract_sha256": contract_hash(contract),
        "teacher": {"type": "scripted native controller", "uses_privileged_state": True},
        "teacher_success_rate": summary["success_rate"],
        "split_rule": "Disjoint layout seeds; same native scene/task/object family.",
        "source_provenance_sha256": sha256(directory / "scenario.json"),
    }
    # Exclusive creation prevents overwriting another export, including concurrent callers.
    with target.open("x") as stream:
        stream.write(json.dumps(manifest, indent=2, allow_nan=False) + "\n")
    return {"dataset": str(target), "episodes": len(rows), "uploaded": False}
