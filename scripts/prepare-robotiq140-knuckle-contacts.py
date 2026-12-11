"""Prepare optional concave contacts from unchanged full native knuckle visuals."""

import argparse
import hashlib
import importlib.metadata
import json
import shutil
import time
from pathlib import Path

import coacd
import numpy as np
import trimesh

from roboscenario.material_robot_assets import panda_source


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    root = panda_source(gripper="Robotiq140Gripper")
    parts = []
    started = time.monotonic()
    for part in ("outer_knuckle", "inner_knuckle"):
        asset = root.find(f"asset/mesh[@name='gripper0_robotiq_arg2f_140_{part}_vis']")
        source = Path(asset.get("file"))
        mesh = trimesh.load(source, force="mesh", process=True)
        if not mesh.is_watertight or mesh.volume <= 0:
            raise ValueError("Use the original closed, positive native visual mesh.")
        target = args.output / part
        target.mkdir()
        shutil.copy2(source, target / "source.stl")
        hulls = coacd.run_coacd(
            coacd.Mesh(np.asarray(mesh.vertices), np.asarray(mesh.faces)),
            threshold=0.0005,
            real_metric=True,
            preprocess_mode="off",
            resolution=10000,
            mcts_iterations=150,
            mcts_max_depth=4,
            max_convex_hull=-1,
            decimate=False,
            seed=37,
        )
        files = []
        for i, (vertices, faces) in enumerate(hulls):
            name = f"{part}/hull-{i:03d}.obj"
            path = args.output / name
            trimesh.Trimesh(vertices, faces, process=False).export(path)
            files.append(dict(file=name, sha256=digest(path)))
        parts.append(
            dict(
                part=part,
                source_sha256=digest(source),
                original_faces=len(mesh.faces),
                original_vertices=len(mesh.vertices),
                visual_decimation=False,
                hulls=files,
            )
        )
    receipt = dict(
        format="roboscenario-robotiq140-knuckle-contacts-v1",
        parts=parts,
        coacd_version=importlib.metadata.version("coacd"),
        threshold_m=0.0005,
        no_hull_count_limit=True,
        qualified_robot_grasp=False,
        wall_seconds=time.monotonic() - started,
    )
    (args.output / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
