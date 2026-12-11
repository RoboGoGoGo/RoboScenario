"""Retain native evidence across a strictly checked selection/error-reporting update.

All dynamics and composition code must retain its original AST. The only
exceptions are the exact native-body selection branch and constructor-error
reply below. Native reset/step parity is checked before evidence is transferred.
"""

import argparse
import ast
import copy
import hashlib
import importlib.util
import json
import shutil
import textwrap
from pathlib import Path

import numpy as np

from roboscenario import laundry_current
from roboscenario.laundry_runtime import LaundryRoom

SELECTION = """
if found[0] >= 0:
    body = int(self.model.geom_bodyid[int(found[0])])
    controls = {
        "washer": "washer", "washer_door": "washer", "washer_drum": "washer-drum",
        "dryer": "dryer", "dryer_door": "dryer", "dryer_drum": "dryer-drum",
        "wall_storage": "storage", "storage_door": "storage",
        "utility_sink": "sink", "sink_cabinet_door": "sink-door", "tap_lever": "sink",
        "folding_unit": "folding", "drawer_top": "drawer-top",
        "drawer_middle": "drawer-middle", "drawer_bottom": "drawer-bottom",
    }
    while body:
        name = self.model.body(body).name
        if name in controls:
            self.selected_fixture = controls[name]
            self.hands.selected = None
            self.message = "Fixture selected."
            return
        body = int(self.model.body_parentid[body])
"""
STARTUP = """
try:
    room = LaundryRoom(args.seed, release=args.release)
except (ValueError, OSError) as error:
    if args.mode == "interact":
        print(json.dumps(dict(unavailable=str(error))), flush=True)
        raise SystemExit(2)
    raise
"""
HANDS_QUERIES = """
def gate(self, name):
    if name is None:
        return None
    position = self.center(name)
    for appliance in ("washer", "dryer"):
        body = self.model.body(appliance).id
        local = self.data.xmat[body].reshape(3, 3).T @ (position - self.data.xpos[body])
        inside = (-.43 < local[1] < .30
                  and local[0]**2 + (local[2]-.65)**2 < .263**2)
        joint = self.model.joint(appliance + "_hinge")
        if inside and self.data.qpos[int(joint.qposadr[0])] < 1.3962634016:
            return appliance
    if name not in self.staged and self.items[name][2] == "storage":
        joint = self.model.joint("storage_hinge")
        if self.data.qpos[int(joint.qposadr[0])] < 1.15:
            return "storage"
    return None

def select(self, name):
    super().select(name)
    gate = self.gate(name)
    if gate:
        self.message = "Open the " + ("cupboard" if gate == "storage" else gate) + " first."
"""


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(node):
    return ast.dump(node, include_attributes=False)


def normalized(path, *, updated=False):
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "laundry":
            if {alias.name for alias in node.names} == {"WIDTH", "HEIGHT"}:
                node.names.sort(key=lambda alias: alias.name)
    if updated and path.name == "laundry_runtime.py":
        point = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "point"
        )
        outer = point.body[-2]
        expected = ast.parse(textwrap.dedent(SELECTION)).body[0]
        assert isinstance(outer, ast.If) and dump(outer.body[-1]) == dump(expected), (
            "Unexpected picking change"
        )
        outer.body.pop()
        main = next(
            node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main"
        )
        startup = ast.parse(textwrap.dedent(STARTUP)).body[0]
        index = next(i for i, node in enumerate(main.body) if dump(node) == dump(startup))
        main.body[index : index + 1] = startup.body
        state = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "state"
        )
        asset_loop = next(node for node in state.body if isinstance(node, ast.For))
        blocked = ast.parse('asset["blocked_by"] = self.hands.gate(asset["id"])').body[0]
        assert dump(asset_loop.body[0]) == dump(blocked)
        asset_loop.body.pop(0)
    if updated and path.name == "laundry_current.py":
        implementation = next(
            node
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "IMPLEMENTATION"
                for target in node.targets
            )
        )
        added = [
            node
            for node in implementation.value.elts
            if isinstance(node, ast.Constant) and node.value == "deformable_asset_components.py"
        ]
        assert len(added) == 1
        implementation.value.elts.remove(added[0])
        resolve = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "resolve_room"
        )
        tail = ast.parse(
            textwrap.dedent("""
            from .deformable_asset_components import complete_deformable_assets
            complete_deformable_assets(scene)
            return scene
        """)
        ).body
        assert [dump(node) for node in resolve.body[-3:]] == [dump(node) for node in tail]
        assignment = resolve.body[-4]
        assert isinstance(assignment, ast.Assign) and dump(assignment.targets[0]) == dump(
            ast.Name(id="scene", ctx=ast.Store())
        )
        assert (
            isinstance(assignment.value, ast.Call)
            and isinstance(assignment.value.func, ast.Name)
            and assignment.value.func.id == "compile_native_scene"
        )
        resolve.body[-4:] = [ast.Return(value=assignment.value)]
    if updated and path.name == "laundry_textile_hands.py":
        hands = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "MixedLaundryHands"
        )
        for expected in ast.parse(textwrap.dedent(HANDS_QUERIES)).body:
            actual = next(
                node
                for node in hands.body
                if isinstance(node, ast.FunctionDef) and node.name == expected.name
            )
            assert dump(actual) == dump(expected), "Unexpected containment query change"
            hands.body.remove(actual)
    return dump(tree)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True)
    args = parser.parse_args()
    config = laundry_current.read_release(args.release)
    folder = laundry_current.ROOT / config["qualification"]
    receipt = folder / "qualification.json"
    baseline = json.loads(receipt.read_text())
    assert baseline["passed"] and "validation_lineage" not in baseline
    assert baseline["release_sha256"] == sha(args.release)
    sources = Path(laundry_current.__file__).parent
    comparisons = []
    original_names = list(baseline["implementation_sha256"])
    assert set(laundry_current.IMPLEMENTATION) == set(original_names) | {
        "deformable_asset_components.py"
    }
    for name in original_names:
        old, new = folder / "sources" / name, sources / name
        assert sha(old) == baseline["implementation_sha256"][name]
        assert normalized(old) == normalized(new, updated=True), name
        comparisons.append(
            dict(
                source=name,
                dynamics_ast_unchanged=True,
                exact_source_unchanged=sha(old) == sha(new),
            )
        )
    scene = laundry_current.resolve_room(release=args.release)
    scene.verify()
    assert all(
        row["initial"]["native_model_sha256"] == hashlib.sha256(scene.xml.encode()).hexdigest()
        for row in baseline["rows"]
    ), "Native model changed"
    comparisons.append(
        dict(
            source="deformable_asset_components.py",
            metadata_only=True,
            source_sha256=sha(sources / "deformable_asset_components.py"),
            native_model_byte_identical=True,
        )
    )
    spec = importlib.util.spec_from_file_location(
        "roboscenario._qualified_laundry_runtime", folder / "sources/laundry_runtime.py"
    )
    old_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old_module)
    old, new = (
        old_module.LaundryRoom(3101, release=args.release),
        LaundryRoom(3101, release=args.release),
    )
    states = []
    try:
        for row in baseline["rows"]:
            seed = row["seed"]
            old.reset(seed)
            new.reset(seed)
            for field in ("qpos", "qvel", "ctrl", "xfrc_applied"):
                assert np.array_equal(getattr(old.data, field), getattr(new.data, field)), (
                    seed,
                    field,
                )
            old.mj.mj_step(old.model, old.data, nstep=250)
            new.mj.mj_step(new.model, new.data, nstep=250)
            for field in ("qpos", "qvel", "ctrl", "xfrc_applied"):
                assert np.array_equal(getattr(old.data, field), getattr(new.data, field)), (
                    seed,
                    field,
                )
            assert not any(w.number for w in old.data.warning) and not any(
                w.number for w in new.data.warning
            )
            states.append(dict(seed=seed, steps=250, bit_exact_native_state=True))
    finally:
        old.close()
        new.close()
    saved = folder / "qualification.native-baseline.json"
    assert not saved.exists()
    shutil.copy2(receipt, saved)
    result = copy.deepcopy(baseline)
    result.update(
        implementation_sha256={
            name: sha(sources / name) for name in laundry_current.IMPLEMENTATION
        },
        scene_sha256=scene.lock()["scene_sha256"],
        validation_lineage=dict(
            type="Native-body selection, containment queries, startup diagnostics, portable textile metadata and formatting only",
            baseline_receipt=saved.name,
            baseline_receipt_sha256=sha(saved),
            source_ast_comparisons=comparisons,
            reset_step_parity=states,
            inherited_native_rows=True,
            native_model_byte_identical=True,
            scope="Original physical interaction rows remain attached to their exact baseline. Fixture and material dynamics are unchanged. Native picking and startup protocol are separately checked.",
        ),
    )
    (folder / "view-update-sources").mkdir()
    for name in laundry_current.IMPLEMENTATION:
        shutil.copy2(sources / name, folder / "view-update-sources" / name)
    shutil.copy2(__file__, folder / "view-update-sources" / Path(__file__).name)
    receipt.write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(dict(passed=True, states=states, scene_sha256=result["scene_sha256"])),
        flush=True,
    )


if __name__ == "__main__":
    main()
