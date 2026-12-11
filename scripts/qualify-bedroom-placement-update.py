#!/usr/bin/env python3
"""Carry furniture evidence across a rigid-placement-only handler correction.

Requires exact native XML and reset/step parity, unchanged fixture code, and
an AST change confined to the rigid branch of BedroomTextileHands.release.
Fresh manual inventory/material/browser checks are separate requirements.
"""

import argparse
import ast
import copy
import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

import numpy as np

from roboscenario.bedroom_textiles import BedroomTextiles


def release(tree):
    cls = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "BedroomTextileHands"
    )
    return cls, next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "release")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--baseline-sources", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).resolve().parents[1] / "src/roboscenario"
    old_path = args.baseline_sources / "bedroom_textiles.py"
    before = ast.parse(old_path.read_text())
    after = ast.parse((source / "bedroom_textiles.py").read_text())
    old_class, old_release = release(before)
    new_class, new_release = release(after)
    assert ast.dump(old_release.args) == ast.dump(new_release.args)
    assert ast.dump(old_release.body[0].test) == ast.dump(new_release.body[0].test)
    assert ast.dump(ast.Module(body=old_release.body[1:], type_ignores=[])) == ast.dump(
        ast.Module(body=new_release.body[1:], type_ignores=[])
    ), "Native textile release changed"
    old_class.body.remove(old_release)
    new_class.body.remove(new_release)
    assert ast.dump(before) == ast.dump(after), "Change extends beyond the rigid release branch"
    # The approved branch must use bounded native movement and never qpos,
    # pins or constraints to force the placement outcome.
    branch = new_release.body[0]
    assert not any(
        isinstance(n, ast.Attribute) and n.attr in ("qpos", "eq_active", "mj_resetData")
        for n in ast.walk(branch)
    )
    result = json.loads((args.baseline / "qualification.json").read_text())
    assert result["passed"] and len(result["rows"]) == 36
    assert (
        hashlib.sha256(old_path.read_bytes()).hexdigest()
        == result["implementation_sha256"]["bedroom_textiles.py"]
    )
    hashes = {}
    (args.output / "sources").mkdir()
    for name, sha in result["implementation_sha256"].items():
        current = hashlib.sha256((source / name).read_bytes()).hexdigest()
        if name != "bedroom_textiles.py":
            assert sha == current, "Other fixture dependency changed: " + name
        hashes[name] = current
        shutil.copy2(source / name, args.output / "sources" / name)
    shutil.copy2(__file__, args.output / "sources" / Path(__file__).name)
    specification = importlib.util.spec_from_file_location(
        "roboscenario._before_placement_update", old_path
    )
    previous = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(previous)
    parity = []
    for seed in (5101, 5113, 5129):
        old = previous.BedroomTextiles(seed)
        new = BedroomTextiles(seed)
        try:
            assert old.candidate_scene.xml == new.candidate_scene.xml
            assert new.identity == result["model_sha256"]
            for name in ("qpos", "qvel", "qacc", "xfrc_applied", "qfrc_applied"):
                np.testing.assert_array_equal(getattr(old.data, name), getattr(new.data, name))
            old.mj.mj_step(old.model, old.data, nstep=250)
            new.mj.mj_step(new.model, new.data, nstep=250)
            for name in ("qpos", "qvel", "qacc", "xfrc_applied", "qfrc_applied"):
                np.testing.assert_array_equal(getattr(old.data, name), getattr(new.data, name))
            assert not new.data.warning.number.any()
            parity.append(dict(seed=seed, native_steps=250, bit_exact=True))
            identity = new.scene_identity
            print(json.dumps(parity[-1]), flush=True)
        finally:
            old.close()
            new.close()
    shutil.copy2(
        args.baseline / "qualification.json", args.output / "qualification.native-baseline.json"
    )
    updated = copy.deepcopy(result)
    updated.update(
        implementation_sha256=hashes,
        scene_identity=identity,
        lineage=dict(
            baseline=str(args.baseline),
            baseline_qualification_sha256=hashlib.sha256(
                (args.baseline / "qualification.json").read_bytes()
            ).hexdigest(),
            change="Only the rigid manual placement branch; fixture code and native XML unchanged. Textile branch AST unchanged.",
            reset_step_parity=parity,
        ),
        scope=result["scope"]
        + " Fixture evidence is transferred from the byte-identical native baseline after AST restrictions and fresh bit-exact reset/step checks. Manual placement changes require their independent fresh inventory/material/browser checks.",
    )
    (args.output / "qualification.json").write_text(json.dumps(updated, indent=2) + "\n")


if __name__ == "__main__":
    main()
