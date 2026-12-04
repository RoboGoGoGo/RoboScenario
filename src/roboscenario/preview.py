"""Load a native robot scene and publish its cameras without generating a dataset."""

import argparse
import json
from pathlib import Path

from .bindings import make_binding
from .scenario import Scenario


def preview(scenario, output):
    from robogogogo.workbench.live import ScenePublisher

    env = make_binding(scenario)
    try:
        seed = scenario.train_seeds[0]
        observation = env.reset(seed)
        ScenePublisher(output).publish(
            env.spec,
            observation,
            phase="preview",
            seed=seed,
            diagnostics={"generation": {"kind": "preview"}},
            force=True,
        )
        print(
            "[preview] Native environment ready. All declared camera streams published.", flush=True
        )
    finally:
        env.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    preview(Scenario.from_dict(json.loads(args.config.read_text())), args.output)


if __name__ == "__main__":
    main()
