"""Simulator-only data teachers that act through native robot controllers."""

import argparse
import fcntl
import json
import os
from functools import partial
from pathlib import Path
from uuid import uuid4

import numpy as np
from scipy.spatial.transform import Rotation

from .kitchen import NativeCatalog, Suite, compile_suite, digest, file_hash, write_json
from .kitchen_stages import StageTrace
from .kitchen_tasks import STATION_CLOSE_TASK, STATION_MUG_TASK

FAMILIES = ("microwave", "microwave-recovery", "microwave-clearance", "microwave-outboard", "microwave-touch-sweep",
            "microwave-contact-template",
            "drawer", "drawer-recovery", "drawer-open", "drawer-open-recovery", "drawer-open-measured-pads",
            "drawer-fetch", "drawer-fetch-frontal", "cookware-transfer",
            "cookware-transfer-reach", "cookware-transfer-contact", "cookware-transfer-preposition",
            "cookware-transfer-carry", "cookware-transfer-facing", "cookware-transfer-aisle",
            "cookware-transfer-source-recovery", "serving-rim-transfer", "pantry-antipodal-transfer",
            "pantry-supported-transfer", "pantry-then-drawer", "pantry-then-drawer-oriented", "pantry-then-drawer-handoff",
            "pantry-then-drawer-wrist",
            "coffee-start", "coffee-contact", "faucet-open", "fridge-close", "transfer-and-close",
            "transfer-and-close-reposition", "transfer-and-close-withdraw", "transfer-and-close-native-anchor",
            "transfer-and-close-retrace", "breadbox-hinge", "breadbox-hinge-pads", "breadbox-hinge-stable-wrist",
            "drawer-then-microwave",
            "drawer-then-microwave-footprint", "drawer-then-microwave-drive", "drawer-then-microwave-tuck",
            "drawer-then-microwave-world", "drawer-then-microwave-long-drive", "drawer-then-microwave-shortcut")


class MicrowavePressTeacher:
    """Approach a labeled button, press through contact, and retreat.

    Fixture geometry and switch state are privileged teacher inputs only.
    The independent native task checker decides when the action sequence wins.
    """

    supported_tasks = ("TurnOnMicrowave", "TurnOffMicrowave")

    def __init__(self, adapter):
        self.adapter = adapter
        native = adapter.env
        if adapter.spec.config.task not in self.supported_tasks or (
            adapter.spec.config.robots != ("PandaOmron",)
        ):
            raise ValueError("The press teacher needs the declared PandaOmron appliance task")
        robot = native.robots[0]
        self.controller = robot.part_controllers["right"]
        self.parts = robot.composite_controller._action_split_indexes
        if self.controller.input_ref_frame != "base" or self.parts["right"] != (0, 6):
            raise ValueError("Unexpected microwave teacher controller contract")
        self.on = adapter.spec.config.task != "TurnOffMicrowave"
        self.fixture, geom = self.appliance_target(native)
        self.target_id = native.sim.model.geom_name2id(geom)
        frame = native.sim.data.get_body_xmat(self.fixture.root_body)
        self.front = frame @ np.array([0.0, -1.0, 0.0])
        self.lateral = frame @ np.array([1.0, 0.0, 0.0])
        if self.lateral @ self.controller.ref_ori_mat[:, 0] < 0:
            self.lateral *= -1
        axis = -self.front
        self.rotation = np.column_stack((self.lateral, np.cross(axis, self.lateral), axis))
        self.stage = "approach"
        self.ticks = 0

    def appliance_target(self, native):
        fixture = native.microwave
        return fixture, fixture.name + ("_start_button" if self.on else "_stop_button")

    def action(self):
        native = self.adapter.env
        button = native.sim.data.geom_xpos[self.target_id].copy()
        ctrl = self.controller
        tip = ctrl.ref_pos
        dori = Rotation.from_matrix(self.rotation @ ctrl.ref_ori_mat.T).as_rotvec()
        approach = button + self.front * 0.16
        if bool(self.fixture.get_state()["turned_on"]) == self.on:
            self.stage = "retreat"
        error = np.linalg.norm(tip - approach)
        aligned = self.ticks >= 45 and error < 0.055 and np.linalg.norm(dori) < 0.6
        if self.stage == "approach" and (error < 0.035 or aligned):
            self.stage = "press"
            self.ticks = 0
        if self.stage == "press":
            distance = max(-0.016, 0.16 - 0.004 * self.ticks)
        elif self.stage == "retreat":
            distance = 0.23
        else:
            distance = 0.16
        goal = button + self.front * distance
        rotation_to_base = ctrl.origin_ori.T
        action = np.zeros(len(self.adapter.spec.action_names), dtype=np.float64)
        action[:3] = np.clip(rotation_to_base @ (goal - tip) * 11.0, -0.65, 0.65)
        action[3:6] = np.clip(rotation_to_base @ dori * 1.7, -0.65, 0.65)
        gripper = slice(*self.parts["right_gripper"])
        action[gripper] = 1.0
        action[-1] = -1.0  # hold the mobile base stationary in arm mode
        self.ticks += 1
        return action


def generate(plan, output, *, split="all", family="microwave", affordances=False,
             stages=False, resume=False, max_cases=None, rooms=None, template=None):
    if (template is not None) != (family=="microwave-contact-template"):
        raise ValueError("Only the microwave contact template family consumes a reference artifact")
    if family == "microwave":
        factory = MicrowavePressTeacher
        tasks = ("TurnOnMicrowave", "TurnOffMicrowave")
        name = "roboscenario-microwave-press-teacher-v1"
        inputs = "microwave pose, button geom, switch state"
        sources = (__file__,)
    elif family in ("microwave-recovery", "microwave-clearance", "microwave-outboard", "microwave-touch-sweep"):
        from . import press_recovery

        factory = (press_recovery.TouchSweepMicrowaveTeacher if family == "microwave-touch-sweep" else
                   press_recovery.OutboardMicrowaveTeacher if family == "microwave-outboard" else
                   press_recovery.ClearanceMicrowaveTeacher if family == "microwave-clearance"
                   else partial(press_recovery.RecoveringMicrowaveTeacher, mobile=False))
        tasks = ("TurnOnMicrowave",)
        name = ("roboscenario-microwave-touch-sweep-v1" if family == "microwave-touch-sweep" else
                "roboscenario-microwave-outboard-press-v1" if family == "microwave-outboard" else
                "roboscenario-microwave-clearance-press-v1" if family == "microwave-clearance"
                else "roboscenario-microwave-press-recovery-v1")
        inputs = "microwave pose, button geom, switch state"
        sources = (__file__, press_recovery.__file__)
    elif family == "microwave-contact-template":
        from . import microwave_template_teacher

        bases = microwave_template_teacher.verified_templates(json.loads(template.read_text()))
        factory = partial(microwave_template_teacher.RetargetedMicrowaveTeacher,templates=bases)
        tasks = ("TurnOnMicrowave",)
        name = "roboscenario-microwave-contact-template-v1"
        inputs = "actual microwave pose, button state, and verified training contact trajectories"
        sources = (__file__,microwave_template_teacher.__file__)
    elif family in ("coffee-start", "coffee-contact"):
        from . import press_recovery

        factory = (press_recovery.CalibratedCoffeeMachineTeacher if family == "coffee-contact"
                   else press_recovery.CoffeeMachineTeacher)
        tasks = factory.supported_tasks
        name = f"roboscenario-{family}-v1"
        inputs = "coffee machine mounting frame, physical button geom and brewing state"
        sources = (__file__, press_recovery.__file__)
    elif family == "faucet-open":
        from . import faucet_teacher

        factory = faucet_teacher.FaucetOpenTeacher
        tasks = ("TurnOnSinkFaucet",)
        name = "roboscenario-faucet-lever-v1"
        inputs = "native faucet axis, moving lever contact geometry and opening angle"
        sources = (faucet_teacher.__file__,)
    elif family == "fridge-close":
        from . import fridge_teacher

        factory = fridge_teacher.FridgeCloseTeacher
        tasks = factory.supported_tasks
        name = "roboscenario-fridge-hinge-close-v1"
        inputs = "physical refrigerator panels and native door hinge state"
        sources = (fridge_teacher.__file__,)
    elif family in ("breadbox-hinge", "breadbox-hinge-pads", "breadbox-hinge-stable-wrist"):
        from . import breadbox_teacher, kitchen_breadboxes

        factory = partial(breadbox_teacher.BreadboxOpenTeacher, pad_servo=family == "breadbox-hinge-pads",
                          stable_wrist=family == "breadbox-hinge-stable-wrist")
        tasks = breadbox_teacher.BreadboxOpenTeacher.supported_tasks
        name = f"roboscenario-{family}-v1"
        inputs = "native handle and hinge geometry, opposing finger contacts, and lid angle"
        sources = (breadbox_teacher.__file__, kitchen_breadboxes.__file__)
    elif family in ("drawer-then-microwave", "drawer-then-microwave-footprint", "drawer-then-microwave-drive",
                    "drawer-then-microwave-tuck", "drawer-then-microwave-world", "drawer-then-microwave-long-drive",
                    "drawer-then-microwave-shortcut"):
        from . import appliance_program_teacher, drawer_teacher, kitchen_navigation, press_recovery

        factory = partial(appliance_program_teacher.DrawerAndMicrowaveTeacher,
                          measured_footprint=family != "drawer-then-microwave",
                          drive_recovery=family not in ("drawer-then-microwave", "drawer-then-microwave-footprint"),
                          travel_tuck=family in ("drawer-then-microwave-tuck", "drawer-then-microwave-world",
                                                 "drawer-then-microwave-long-drive", "drawer-then-microwave-shortcut"),
                          world_drive=family in ("drawer-then-microwave-world", "drawer-then-microwave-long-drive",
                                                 "drawer-then-microwave-shortcut"),
                          travel_budget=1100 if family in ("drawer-then-microwave-long-drive",
                                                          "drawer-then-microwave-shortcut") else None,
                          lookahead=family == "drawer-then-microwave-shortcut")
        tasks = appliance_program_teacher.DrawerAndMicrowaveTeacher.supported_tasks
        name = f"roboscenario-{family}-program-v1"
        inputs = "native drawer state, traversable kitchen floor, and physical start button"
        sources = (drawer_teacher.__file__, kitchen_navigation.__file__, press_recovery.__file__,
                   appliance_program_teacher.__file__)
    elif family in ("drawer", "drawer-recovery"):
        from . import drawer_teacher

        factory = (drawer_teacher.DrawerCloseRecoveryTeacher if family == "drawer-recovery"
                   else drawer_teacher.DrawerCloseTeacher)
        tasks = ("CloseDrawer", STATION_CLOSE_TASK)
        name = f"roboscenario-{family}-close-teacher-v1"
        inputs = "drawer slide axis and handle geom"
        sources = (drawer_teacher.__file__,)
    elif family == "drawer-open-measured-pads":
        from . import drawer_open_teacher, original_pull_teacher

        factory = original_pull_teacher.MeasuredDrawerPullTeacher
        tasks = factory.supported_tasks
        name = "roboscenario-original-pull-opposing-pads-v1"
        inputs = "native geometry, measured opposing pad centers and bilateral contact"
        sources = (drawer_open_teacher.__file__,original_pull_teacher.__file__)
    elif family in ("drawer-open", "drawer-open-recovery"):
        from . import drawer_open_teacher

        factory = (drawer_open_teacher.DrawerOpenRecoveryTeacher if family == "drawer-open-recovery"
                   else drawer_open_teacher.DrawerOpenTeacher)
        tasks = factory.supported_tasks
        name = f"roboscenario-{family}-grasp-and-pull-v1"
        inputs = "drawer slide axis, handle geom and articulation progress"
        sources = (drawer_open_teacher.__file__,)
    elif family in ("drawer-fetch", "drawer-fetch-frontal"):
        from . import drawer_fetch_teacher, drawer_teacher

        factory = (drawer_fetch_teacher.FrontalDrawerFetchTeacher if family == "drawer-fetch-frontal"
                   else drawer_fetch_teacher.DrawerFetchTeacher)
        tasks = ("RoboScenarioFetchToolAndShutDrawer",)
        name = f"roboscenario-{family}-place-and-close-v1"
        inputs = "object collision and extent, counter placement region, native drawer articulation"
        sources = (drawer_fetch_teacher.__file__, drawer_teacher.__file__)
    elif family in ("transfer-and-close", "transfer-and-close-reposition", "transfer-and-close-withdraw",
                    "transfer-and-close-native-anchor", "transfer-and-close-retrace"):
        from . import (
            cookware_transfer_teacher,
            drawer_teacher,
            kitchen_navigation,
            station_program_teacher,
        )

        reposition = family != "transfer-and-close"
        factory = partial(station_program_teacher.TransferAndCloseTeacher, reposition=reposition,
                          withdraw_first=family in ("transfer-and-close-withdraw", "transfer-and-close-native-anchor"),
                          native_anchor=family in ("transfer-and-close-native-anchor", "transfer-and-close-retrace"),
                          retrace=family == "transfer-and-close-retrace")
        tasks = station_program_teacher.TransferAndCloseTeacher.supported_tasks
        name = f"roboscenario-{family}-program-v1"
        inputs = "native worktop support and gripper clearance, followed by native drawer articulation"
        sources = (cookware_transfer_teacher.__file__, drawer_teacher.__file__, kitchen_navigation.__file__,
                   station_program_teacher.__file__)
    elif family in ("pantry-then-drawer","pantry-then-drawer-oriented","pantry-then-drawer-handoff","pantry-then-drawer-wrist"):
        from . import (
            cookware_transfer_teacher,
            drawer_teacher,
            kitchen_navigation,
            pantry_program_teacher,
            pantry_transfer_teacher,
            station_program_teacher,
        )

        factory,name = {
            "pantry-then-drawer":(pantry_program_teacher.PantryThenDrawerTeacher,"roboscenario-package-then-drawer-program-v1"),
            "pantry-then-drawer-oriented":(pantry_program_teacher.RoutedPantryThenDrawerTeacher,"roboscenario-package-then-drawer-oriented-v1"),
            "pantry-then-drawer-handoff":(pantry_program_teacher.PantryThenDrawerHandoffRecovery,"roboscenario-package-then-drawer-handoff-v1"),
            "pantry-then-drawer-wrist":(pantry_program_teacher.PantryThenDrawerWristRecovery,"roboscenario-package-then-drawer-wrist-v1"),
        }[family]
        tasks = factory.supported_tasks
        inputs = "package contact, target worktop load, measured base travel and native drawer articulation"
        sources = (cookware_transfer_teacher.__file__, drawer_teacher.__file__, kitchen_navigation.__file__,
                   pantry_transfer_teacher.__file__, station_program_teacher.__file__, pantry_program_teacher.__file__)
    elif family in ("pantry-antipodal-transfer","pantry-supported-transfer"):
        from . import cookware_transfer_teacher, kitchen_navigation, pantry_transfer_teacher

        factory = (pantry_transfer_teacher.SupportedPantryTransferTeacher if family=="pantry-supported-transfer"
                   else pantry_transfer_teacher.PantryTransferTeacher)
        tasks = factory.supported_tasks
        name = ("roboscenario-package-supported-transfer-v1" if family=="pantry-supported-transfer"
                else "roboscenario-package-antipodal-transfer-v1")
        inputs = "native package orientation, opposing pad centers and carry contact, collision-screened transit"
        sources = (cookware_transfer_teacher.__file__, kitchen_navigation.__file__, pantry_transfer_teacher.__file__)
    elif family == "serving-rim-transfer":
        from . import cookware_transfer_teacher

        factory = cookware_transfer_teacher.RimTransferTeacher
        tasks = factory.supported_tasks
        name = "roboscenario-rim-pinch-transfer-v1"
        inputs = "native object rim, opposing finger contacts, and target worktop"
        sources = (cookware_transfer_teacher.__file__,)
    elif family in ("cookware-transfer", "cookware-transfer-reach", "cookware-transfer-contact",
                    "cookware-transfer-preposition", "cookware-transfer-carry",
                    "cookware-transfer-facing", "cookware-transfer-aisle", "cookware-transfer-source-recovery"):
        from . import cookware_transfer_teacher, kitchen_navigation

        reorient = family in ("cookware-transfer-facing", "cookware-transfer-aisle",
                              "cookware-transfer-source-recovery")
        factory = partial(
            cookware_transfer_teacher.CookwareTransferTeacher,
            recover_reach=family != "cookware-transfer",
            carry_contact=family in ("cookware-transfer-contact", "cookware-transfer-preposition",
                                     "cookware-transfer-carry") or reorient,
            preposition=family == "cookware-transfer-preposition",
            carry_route=family == "cookware-transfer-carry" or reorient,
            reorient=reorient,
            plan_aisle=family == "cookware-transfer-aisle",
            source_recovery=family == "cookware-transfer-source-recovery",
        )
        tasks = (STATION_MUG_TASK,)
        name = f"roboscenario-{family}-handle-grasp-v1"
        inputs = "authored handle site, native contact and target worktop frame"
        sources = ((kitchen_navigation.__file__, cookware_transfer_teacher.__file__)
                   if family == "cookware-transfer-aisle" else (cookware_transfer_teacher.__file__,))
    else:
        raise ValueError(f"Unknown teacher family {family}")
    groups = [
        g
        for g in plan["groups"]
        if g["config"]["task"] in tasks
        and g["config"]["robots"] == ["PandaOmron"]
        and (split == "all" or g["split"] == split)
        and (not rooms or g["room"] in rooms)
    ]
    if not groups:
        raise ValueError(f"The suite contains no compatible {family} groups")
    if rooms and set(rooms) != {group["room"] for group in groups}:
        raise ValueError("Every assigned room needs a compatible planned case")
    if max_cases is not None and max_cases < 1:
        raise ValueError("Run at least one new case per invocation")
    identity = {
        "name": name,
        "runtime": {
            "uses_privileged_state": True,
            "teacher_inputs": inputs,
            "source_sha256": file_hash(sources[-1]),
            "source_files_sha256": {Path(path).name: file_hash(path) for path in sources},
            **({"contact_template_sha256":file_hash(template)} if template else {}),
            "uses_instruction": False,
        },
    }
    specification = {"teacher": identity, "plan_sha256": digest(plan), "split": split,
                     "rooms": sorted(rooms or []), "affordances": affordances,
                     **({"stage_source_sha256": file_hash(Path(__file__).with_name("kitchen_stages.py"))}
                        if stages else {}),
                     "generator_source_sha256": file_hash(__file__),
                     "affordance_source_sha256": file_hash(Path(__file__).with_name("kitchen_affordances.py"))
                     if affordances else None,
                     "cases": [f"{g['id']}-seed-{s}" for g in groups for s in plan["suite"]["seeds"]]}
    if not resume:
        output.mkdir(parents=True, exist_ok=False)
    elif not output.is_dir():
        raise ValueError("Resume needs an existing generation directory")
    with (output / ".generation.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("A worker already owns this output directory") from error
        if resume:
            if json.loads((output / "generation.json").read_text()) != specification or (
                digest(json.loads((output / "plan.json").read_text())) != specification["plan_sha256"]
            ):
                raise ValueError("Resume requires the identical plan, teacher sources and split")
        else:
            atomic_json(output / "plan.json", plan)
            atomic_json(output / "generation.json", specification)
        rows = run_jobs(plan, output, groups, factory, identity, affordances, max_cases, stages=stages)
        summary = {
            "scope": "Privileged scripted teacher; native physical contacts and success checks",
            "plan_sha256": digest(plan), "teacher": identity, "episodes": rows,
            "scheduled": len(specification["cases"]), "pending": len(specification["cases"]) - len(rows),
            "successes": sum(r["success"] is True and r["error"] is None for r in rows),
            "recordings": sum(r["archive"] is not None for r in rows),
            "errors": sum(r["error"] is not None for r in rows),
        }
        if not summary["pending"]:
            path = output / "summary.json"
            if not path.exists():
                atomic_json(path, summary)
            elif json.loads(path.read_text()) != summary:
                raise ValueError("Completed campaign summary does not match its case receipts")
        return summary


def atomic_json(path, value):
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.pending")
    write_json(temporary, value)
    os.link(temporary, path)  # The case receipt becomes visible as one write, with no replacement.
    temporary.unlink()


def run_jobs(plan, output, groups, factory, identity, affordances, max_cases, *, stages=False):
    from robogogogo.workbench.backends import make_environment
    from robogogogo.workbench.contracts import TaskConfig
    from robogogogo.workbench.episodes import Episode, EpisodeWriter

    rows, fresh = [], 0
    for group in groups:
        for seed in plan["suite"]["seeds"]:
            prefix = f"{group['id']}-seed-{seed}"
            receipt = output / f"{prefix}.json"
            if receipt.exists():
                row = json.loads(receipt.read_text())
                if row["group"] != group["id"] or row["seed"] != seed or row["split"] != group["split"]:
                    raise ValueError(f"Existing case identity changed for {prefix}")
                artifacts = []
                if row["archive"]:
                    artifacts.append((row["archive"], row["archive_sha256"]))
                if row.get("affordances"):
                    artifacts.append((row["affordances"]["file"], row["affordances"]["sha256"]))
                if row.get("stages"):
                    artifacts.append((row["stages"]["file"], row["stages"]["sha256"]))
                for filename, checksum in artifacts:
                    existing = (output / filename).resolve()
                    if not existing.is_relative_to(output.resolve()) or file_hash(existing) != checksum:
                        raise ValueError(f"Existing artifact changed for {prefix}")
                rows.append(row)
                continue
            if max_cases is not None and fresh >= max_cases:
                continue
            fresh += 1
            for name in (f"{prefix}.zip", f"{prefix}-affordances.json", f"{prefix}-stages.json"):
                orphan = output / name
                if orphan.exists():
                    recovery = output / "interrupted-artifacts"
                    recovery.mkdir(exist_ok=True)
                    orphan.rename(recovery / f"{uuid4().hex}-{name}")
            env = None
            writer = None
            row = {
                "group": group["id"],
                "split": group["split"],
                "room": group["room"],
                "seed": seed,
                "success": None,
                "steps": 0,
                "error": None,
                "archive": None,
            }
            try:
                config = TaskConfig.from_dict(group["config"])
                env = make_environment(config)
                observation = env.reset(seed)
                teacher = factory(env)
                writer = EpisodeWriter(output, env.spec, observation, seed=seed, policy=identity)
                labels = None
                stage_trace = StageTrace() if stages else None
                annotation_rows = []
                if affordances:
                    from .kitchen_affordances import AffordanceLabels

                    labels = AffordanceLabels(env)
                    annotation_rows.append(labels.frame(0))
                for step in range(config.max_steps):
                    before = getattr(teacher, "phase", getattr(teacher, "stage", None)) if stage_trace else None
                    action = teacher.action()
                    result = env.step(action)
                    writer.append(action, result)
                    if stage_trace is not None:
                        stage_trace.append(before)
                    if labels is not None:
                        annotation_rows.append(labels.frame(step + 1))
                    row["steps"] = step + 1
                    row["success"] = result.success
                    if result.terminated or result.truncated:
                        break
                archive = output / (prefix + ".zip")
                writer.save(archive, end_reason="native_success" if row["success"] else "horizon")
                reopened = Episode(archive)
                if reopened.summary()["success"] is not row["success"]:
                    raise RuntimeError("Recorded native outcome disagrees with the rollout")
                row["archive"] = archive.name
                row["archive_sha256"] = file_hash(archive)
                if stage_trace is not None:
                    sidecar = output / f"{prefix}-stages.json"
                    atomic_json(sidecar, stage_trace.receipt(
                        archive_sha256=row["archive_sha256"], task=config.task, steps=row["steps"],
                    ))
                    row["stages"] = {"file": sidecar.name, "sha256": file_hash(sidecar)}
                if hasattr(teacher, "counts"):
                    row["teacher_events"] = {**teacher.counts, "final_stage": getattr(teacher, "stage", None)}
                if labels is not None:
                    sidecar = output / f"{prefix}-affordances.json"
                    atomic_json(sidecar, {"scope": "Privileged training labels, not policy observations",
                                          "archive_sha256": row["archive_sha256"], "target": labels.target,
                                          "frames": annotation_rows})
                    row["affordances"] = {"file": sidecar.name, "sha256": file_hash(sidecar),
                                          "frames": len(annotation_rows)}
            except Exception as error:  # Preserve failed attempts rather than dropping conditions.
                row["error"] = f"{type(error).__name__}: {error}"
            finally:
                if writer is not None:
                    writer.close()
                if env is not None:
                    env.close()
            atomic_json(receipt, row)
            print(f"{prefix}: {row['error'] or row['success']} ({row['steps']} steps)", flush=True)
            rows.append(row)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--split", choices=("training", "evaluation", "all"), default="all")
    parser.add_argument("--family", choices=FAMILIES, default="microwave")
    parser.add_argument("--affordances", action="store_true", help="Write separate training-only label sidecars")
    parser.add_argument("--stages", action="store_true", help="Write separate teacher-stage label sidecars")
    parser.add_argument("--resume", action="store_true", help="Resume only pending cases of the same generation plan")
    parser.add_argument("--max-cases", type=int, help="Cap new work this invocation without finalizing a partial campaign")
    parser.add_argument("--room", action="append", help="Assign only these rooms to this worker")
    parser.add_argument("--template", type=Path, help="Verified native contact reference for microwave-contact-template")
    args = parser.parse_args(argv)
    plan = json.loads(args.plan.read_text())
    if plan != compile_suite(Suite.from_dict(plan["suite"]), NativeCatalog()):
        raise ValueError("The locked kitchen plan changed")
    result = generate(plan, args.output, split=args.split, family=args.family, affordances=args.affordances,
                      stages=args.stages, resume=args.resume, max_cases=args.max_cases, rooms=args.room,
                      template=args.template)
    print(json.dumps({"scheduled": result["scheduled"], "pending": result["pending"],
                      "successes": result["successes"], "errors": result["errors"]}), flush=True)
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
