"""Experimental mobile toy delivery through the standard environment contract."""

import hashlib
from dataclasses import replace
from pathlib import Path

import numpy as np

from .household_robot import revision as household_revision

TASK = "HouseholdMobileToyDelivery"
ROBOT = "HouseholdUR5eOmronCarryProbe"


def revision():
    root = Path(__file__).parent
    parts = [household_revision()]
    for name in ("household_mobile_env.py", "household_mobile_task.py"):
        parts.append(hashlib.sha256((root / name).read_bytes()).hexdigest())
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def task_config(asset="toy-train", *, cameras=()):
    from robogogogo.workbench.contracts import TaskConfig

    if asset not in ("toy-car", "toy-train"):
        raise ValueError("Choose toy-car or toy-train for the mobile delivery profile")
    return TaskConfig(
        backend="roboscenario",
        task=TASK,
        robots=(ROBOT,),
        instruction=f"Pick up the {asset.replace('-', ' ')} and drive it to the living-room basket.",
        control_hz=20,
        max_steps=2000,
        cameras=tuple(cameras),
        camera_size=(384, 576),
        kwargs=dict(
            asset=asset,
            state_mode="object",
            reset_mode="reuse",
            reward_shaping=True,
            task_revision=revision(),
        ),
    )


def make_adapter(config):
    from robogogogo.workbench.robosuite_backend import RobosuiteEnvironment

    if config.backend != "roboscenario" or config.task != TASK or config.robots != (ROBOT,):
        raise ValueError("Use the declared UR5e/Omron/Panda-gripper mobile embodiment")
    if config.control_hz != 20:
        raise ValueError("The qualified mobile profile uses 20 Hz control")
    if set(config.cameras) - {"play", "overview", "robot0_eye_in_hand"}:
        raise ValueError("Choose a supported mobile-room camera")
    if set(config.kwargs) != {
        "asset",
        "state_mode",
        "reset_mode",
        "reward_shaping",
        "task_revision",
    }:
        raise ValueError("Use the declared mobile toy profile options")
    if (
        config.kwargs["asset"] not in ("toy-car", "toy-train")
        or config.kwargs["state_mode"] != "object"
        or config.kwargs["reset_mode"] != "reuse"
        or type(config.kwargs["reward_shaping"]) is not bool
    ):
        raise ValueError("Use native object state and reusable reset for mobile toy delivery")

    def check_revision():
        if config.kwargs["task_revision"] != revision():
            raise ValueError("The mobile task source changed; regenerate its configuration")

    check_revision()

    class Adapter(RobosuiteEnvironment):
        def _make_native(self, seed):
            from .household_mobile_env import make_native

            return make_native(
                asset=config.kwargs["asset"],
                seed=seed,
                reward_shaping=config.kwargs["reward_shaping"],
                horizon=config.max_steps,
                control_freq=config.control_hz,
                has_renderer=False,
                has_offscreen_renderer=bool(config.cameras),
                use_camera_obs=bool(config.cameras),
                camera_names=list(config.cameras),
                camera_heights=config.camera_size[0],
                camera_widths=config.camera_size[1],
                ignore_done=False,
            )

        def reset(self, seed):
            check_revision()
            if self.env is not None:
                self.env.household_seed = seed
            return super().reset(seed)

        def _task_metadata(self):
            from .domestic_model import build

            xml, _ = build("living-room")
            return dict(
                scene_sha256=hashlib.sha256(xml.encode()).hexdigest(),
                compiled_model_sha256=hashlib.sha256(self.env.model.get_xml().encode()).hexdigest(),
                asset_source="Original RoboScenario household geometry and native robosuite robot models",
                render_debug_sites=False,
                task_revision=config.kwargs["task_revision"],
                asset=config.kwargs["asset"],
                room="living-room",
                robot="UR5e",
                gripper="PandaGripper",
                base="OmronMobileBase",
                stationary_robot=False,
                base_dynamics="actuated planar slide/slide/yaw; no wheel dynamics or tipping",
                manual_object_assistance=False,
                camera_sampling_hz=4 if config.cameras else 0,
                camera_sample_hold=bool(config.cameras),
                camera_max_sample_age_seconds=0.25 if config.cameras else 0,
                task_failure="Collision or leaving the finite floor ends the episode with reward -1; numerical resets/warnings are invalid transitions",
                base_mode_control_index=11,
                learning_scope="Native environment interface; no learned success established",
                success="4 pad-contact ticks, 8 unsupported lift ticks over 4 cm with full-object clearance over 3.5 cm; grasped base and object displacement over 50 cm; full bounds inside basket with 2 cm margin, native floor support and released speed below 0.05 m/s for 20 ticks; no excessive penetration or leaving the floor",
                action_parts=self.env.robots[0].composite_controller.get_action_info_dict(),
            )

        def step(self, action):
            import mujoco

            check_revision()
            if self.env is None or self.ended:
                raise RuntimeError("Reset the mobile environment before stepping")
            data = self.env.sim.data._data
            before = float(data.time)
            warnings = (
                mujoco.mjtWarning.mjWARN_BADQPOS,
                mujoco.mjtWarning.mjWARN_BADQVEL,
                mujoco.mjtWarning.mjWARN_BADQACC,
                mujoco.mjtWarning.mjWARN_BADCTRL,
                mujoco.mjtWarning.mjWARN_CONTACTFULL,
                mujoco.mjtWarning.mjWARN_CNSTRFULL,
            )
            counts = [int(data.warning[w].number) for w in warnings]
            result = super().step(action)
            state = self.env.household
            invalid = data.time - before < 0.05 - 2 * self.env.sim.model._model.opt.timestep or any(
                int(data.warning[w].number) > n for w, n in zip(warnings, counts)
            )
            if np.any(data.xfrc_applied) or np.any(data.qfrc_applied):
                self.ended = True
                raise RuntimeError("Mobile task forbids external object or joint assistance")
            if invalid:
                state.valid = False
                self.ended = True
                result = replace(
                    result, reward=0.0, success=False, terminated=False, truncated=True
                )
            elif not state.valid:
                # Collision or driving outside the finite floor is a task
                # failure the learner can learn from, rather than an unstable
                # numerical transition that must be rejected.
                self.ended = True
                result = replace(
                    result, reward=-1.0, success=False, terminated=True, truncated=False
                )
            return replace(
                result,
                diagnostics={
                    "household": {
                        **state.evidence(),
                        "grasp_ticks": state.grasp_ticks,
                        "lift_ticks": state.lift_ticks,
                        "place_ticks": state.place_ticks,
                        "ever_lifted": state.ever_lifted,
                        "ever_transported": state.ever_transported,
                        "physics_valid": not invalid,
                        "task_valid": state.valid,
                        "manual_assistance": False,
                        "camera_sample_times_s": dict(self.env.camera_sample_times),
                        "camera_sample_counts": dict(self.env.camera_sample_counts),
                    }
                },
            )

    return Adapter(config)
