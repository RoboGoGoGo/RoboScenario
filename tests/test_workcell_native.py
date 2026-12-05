"""Opt-in native world, bimanual, plugin and learner interoperability checks."""

import os

import numpy as np
import pytest

from roboscenario.generate import export_policy_dataset, generate
from roboscenario.scenario import Scenario
from roboscenario.world import ASSETS, World

pytestmark = pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1",
    reason="Native integration requires explicitly enabled MuJoCo/EGL and learner extras",
)


@pytest.mark.parametrize(
    "recipe,dimensions,cameras",
    [
        ("workcell-pick-place-v1", (8, 7), 3),
        ("dual-panda-pot-lift-v1", (16, 14), 4),
    ],
)
def test_native_workcells_export_both_splits_and_reopen_via_core(
    tmp_path, recipe, dimensions, cameras
):
    from robogogogo.workbench.backends import make_environment
    from robogogogo.workbench.episodes import Episode
    from robopolicy.artifacts import canonical_contract, contract_hash
    from robopolicy.data import load_frames

    config = Scenario(
        recipe=recipe, train_seeds=(1,), validation_seeds=(100001,), camera_size=64, max_steps=400
    )
    output = tmp_path / recipe
    summary = generate(config, output)
    assert summary["successful"] == 2 and summary["errors"] == 0
    export_policy_dataset(output)
    for split in ("train", "validation"):
        batch, _, manifest = load_frames(output, split=split)
        assert batch["state"].shape[1] == dimensions[0]
        assert batch["action"].shape[1] == dimensions[1]
        assert batch["rgb"].shape[1:] == (3, 64, 64)
        assert np.isfinite(batch["action"].numpy()).all()
        assert manifest["teacher"]["uses_privileged_state"]
    episode = Episode(output / summary["episodes"][0]["episode"])
    assert len(episode.images(0)) == cameras
    assert episode.data["state"].shape == (episode.steps + 1, dimensions[0])
    final = episode.diagnostics[-1]["scenario"]
    assert final["success"] and final["valid_hold_steps"] >= 5
    if cameras == 4:
        assert final["grasp_contacts"] == [True, True]
        assert final["upright_cosine"] > 0.94
    else:
        assert final["ever_grasped"] and final["released"] and final["inside_goal"]
    env = make_environment(episode.spec.config)
    try:
        for seed in (1, 2):
            obs = env.reset(seed)
            assert obs.state.shape == (dimensions[0],)
            assert len(obs.images) == cameras
            assert contract_hash(canonical_contract(env.spec.to_dict())) == contract_hash(
                canonical_contract(episode.spec.to_dict())
            )
            result = env.step(np.zeros(dimensions[1]))
            assert result.observation.state.shape == obs.state.shape
    finally:
        env.close()


def test_every_palette_asset_compiles_with_physical_mass_and_upright_rgb():
    from robogogogo.workbench.backends import make_environment

    for kind, definition in ASSETS.items():
        world = World.from_dict(
            {
                "objects": [
                    {
                        "id": "prop",
                        "kind": kind,
                        "color": "blue",
                        "position": [0.3, -0.3],
                        "mass": 0.12,
                    }
                ]
            }
        )
        env = make_environment(
            Scenario(
                recipe="workcell-pick-place-v1", camera_size=64, world=world.to_dict()
            ).task_config()
        )
        try:
            obs = env.reset(9)
            n = env.env
            body = n.sim.model.body_name2id(
                "rs_prop_main"
                if definition.get("native") or definition.get("provider") == "ycb"
                else "rs_prop"
            )
            if definition["dynamic"]:
                assert np.isclose(n.sim.model.body_mass[body], 0.12)
            for _ in range(4):
                result = env.step(np.zeros(7))
                assert all(
                    rgb.shape == (64, 64, 3) and rgb.dtype == np.uint8
                    for rgb in result.observation.images.values()
                )
            assert obs.state.shape == (8,)
        finally:
            env.close()
