"""Explicit frozen SAC transfer experiment; production task bindings stay strict."""

import argparse
import json
import shutil
from pathlib import Path

from robogogogo.workbench.episodes import EpisodeWriter
from robogogogo.workbench.sac_policy import SACActor
from robogogogo_sdk.online import environment_contract, fingerprint

from roboscenario.generate import write_json
from roboscenario.household_robot import make_adapter, task_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    actor = SACActor(args.checkpoint)
    args.output.mkdir(parents=True, exist_ok=False)
    reports = []
    source_spec = actor.definition["environment_spec"]
    for room, asset in (("living-room", "robot-toy"), ("bedroom", "bedroom-phone")):
        adapter = make_adapter(task_config(room, asset))
        try:
            adapter.reset(0)
            target_spec = adapter.spec.to_dict()
            for key in (
                "state_names",
                "action_names",
                "action_low",
                "action_high",
                "action_semantics",
            ):
                if fingerprint(source_spec[key]) != fingerprint(target_spec[key]):
                    raise ValueError(
                        f"Frozen transfer changes {key}; an explicit mapping is required"
                    )
            rejected = False
            try:
                actor.validate_environment(adapter.spec)
            except ValueError:
                rejected = True
            if rejected is not (room == "bedroom"):
                raise ValueError(
                    "The production binding failed to distinguish source and target tasks"
                )
            rows = []
            for seed in (200201, 200211, 200227):
                initial = adapter.reset(seed)
                folder = args.output / room / str(seed)
                folder.mkdir(parents=True)
                writer = EpisodeWriter(
                    folder,
                    adapter.spec,
                    initial,
                    seed=seed,
                    policy="frozen-sac-transfer-experiment",
                )
                try:
                    obs = initial
                    total = 0.0
                    for _ in range(adapter.config.max_steps):
                        action = actor.act(obs)
                        result = adapter.step(action)
                        writer.append(action, result)
                        obs = result.observation
                        total += result.reward
                        if result.terminated or result.truncated:
                            break
                    writer.save(
                        folder / "episode.rwepisode",
                        end_reason="success" if result.success else "horizon",
                    )
                    rows.append(
                        dict(
                            seed=seed,
                            passed=bool(result.success),
                            return_=total,
                            grasp_passed=adapter.env.ever_grasped,
                            lift_passed=adapter.env.ever_lifted,
                            peak_lift_m=adapter.env.peak_lift,
                        )
                    )
                finally:
                    writer.close()
            reports.append(
                dict(
                    room=room,
                    asset=asset,
                    production_binding_rejected=rejected,
                    target_contract_sha256=fingerprint(environment_contract(target_spec)),
                    target_environment=target_spec,
                    runs=rows,
                    successes=sum(r["passed"] for r in rows),
                )
            )
        finally:
            adapter.close()
    write_json(
        args.output / "summary.json",
        dict(
            schema="roboscenario-frozen-household-transfer-v1",
            checkpoint_sha256=actor.weight_sha256,
            source_contract_sha256=actor.definition["contract_sha256"],
            results=reports,
            scope="Frozen learned actor and source normalization, zero target updates. Direct room/object transfer is an explicit experiment; production task binding still rejects the changed room. Privileged state and stationary Panda; no demonstrated transfer competence if success is zero.",
        ),
    )
    for name in ("environment.json", "normalization.json", "actor.json", "checkpoint.json"):
        shutil.copyfile(args.checkpoint / name, args.output / name)
    print(
        json.dumps(
            [
                {k: r[k] for k in ("room", "successes", "production_binding_rejected")}
                for r in reports
            ]
        )
    )


if __name__ == "__main__":
    main()
