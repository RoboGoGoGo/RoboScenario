"""Opt-in scan-target archives and failure semantics, separate from teacher success scores."""

import os

import pytest

from roboscenario.generate import export_policy_dataset, generate
from roboscenario.scenario import Scenario

pytestmark = pytest.mark.skipif(
    os.environ.get("ROBOSCENARIO_NATIVE_TESTS") != "1",
    reason="Scanned target integration needs explicitly enabled native rendering",
)


@pytest.mark.parametrize("target", ["ycb_strawberry", "ycb_lemon", "ycb_orange"])
def test_scanned_target_contract_and_bounded_failure(tmp_path, target):
    from robogogogo.workbench.episodes import Episode

    output = tmp_path / target
    summary = generate(
        Scenario(
            recipe="workcell-pick-place-v1",
            target=target,
            train_seeds=(7,),
            validation_seeds=(100007,),
            max_steps=1,
            camera_size=64,
        ),
        output,
    )
    assert summary["errors"] == 0 and summary["successful"] == 0
    for row in summary["episodes"]:
        episode = Episode(output / row["episode"])
        assert episode.spec.config.kwargs["target"] == target
        assert target.split("_")[1] in episode.spec.config.instruction.lower()
        assert episode.spec.task_metadata["external_assets"][target]["license"] == "CC-BY-4.0"
        assert episode.spec.task_metadata["validator"]["id"] == "grasp-lift-place-release-v2"
        assert episode.data["state"].shape == (2, 8)
        assert episode.data["action"].shape == (1, 7)
        assert len(episode.images(0)) == 3
        assert episode.data["truncated"][-1] and not episode.summary()["success"]
    with pytest.raises(ValueError, match="successful episode"):
        export_policy_dataset(output)
