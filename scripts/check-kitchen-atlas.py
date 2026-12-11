"""Inventory the reused catalog and compile actual native room geometry at scale."""

import argparse
import json
from pathlib import Path

from roboscenario.kitchen import NativeCatalog, file_hash, write_json


def pair_schedule(shifts):
    """Each diagonal spans every layout and style once, without duplicate pairs."""
    return [(start + i, start + (i + shift) % n)
            for start, n in ((1, 10), (11, 50))
            for shift in range(min(shifts, n)) for i in range(n)]


def compile_room(layout, style):
    import mujoco
    import numpy as np
    from robocasa.models.scenes import KitchenArena
    from robosuite.models.tasks import ManipulationTask

    arena = KitchenArena(layout_id=layout, style_id=style, rng=np.random.default_rng(117))
    fixtures = [item["model"] for item in arena.get_fixture_cfgs()]
    task = ManipulationTask(mujoco_arena=arena, mujoco_robots=[], mujoco_objects=fixtures)
    model = mujoco.MjModel.from_xml_string(task.get_xml())
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    if not np.isfinite(data.qpos).all() or not np.isfinite(data.xpos).all():
        raise FloatingPointError("Native world compiled to nonfinite state")
    return {"fixtures": len(fixtures), "geometries": model.ngeom,
            "moving_joints": model.njnt, "meshes": model.nmesh}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--diagonals", type=int, default=1,
                        help="One covers every layout and style once. Fifty exhausts all pairs.")
    args = parser.parse_args(argv)
    if not 1 <= args.diagonals <= 50:
        parser.error("Choose from one to fifty diagonals")
    catalog = NativeCatalog()
    # Keep the 10 original paired target rooms separate from the train atlas.
    schedule = pair_schedule(args.diagonals)
    schedule = [(layout, style) for layout, style in schedule if layout > 10 or layout == style]
    args.output.mkdir(parents=True, exist_ok=False)
    plan = {"scope": "Reused native room geometry, not RoboScenario-authored variety or task wins",
            "version": catalog.version,
            "registry_sha256": file_hash(catalog.registry.__file__),
            "layouts": {i: file_hash(catalog.layout_path(i)) for i in range(1, 61)},
            "styles": {i: file_hash(catalog.style_path(i)) for i in range(1, 61)},
            "native_tasks": len(catalog.tasks) - len(catalog.authored_tasks),
            "authored_tasks": sorted(catalog.authored_tasks), "pairs": schedule}
    write_json(args.output / "plan.json", plan)
    rows = []
    with (args.output / "geometry.jsonl").open("x", buffering=1) as ledger:
        for layout, style in schedule:
            try:
                result = {"ok": True, **compile_room(layout, style)}
            except Exception as error:  # Keep each failed combination visible.
                result = {"ok": False, "error": f"{type(error).__name__}: {error}"}
            row = {"layout": layout, "style": style, **result}
            rows.append(row)
            print(json.dumps(row), file=ledger)
            print(f"{layout}/{style} {row['ok']}", flush=True)
    successful = [r for r in rows if r["ok"]]
    write_json(args.output / "summary.json", {"attempted": len(rows),
                                            "compiled": len(successful),
                                            "layout_coverage": len({r["layout"] for r in successful}),
                                            "style_coverage": len({r["style"] for r in successful}),
                                            "errors": [r for r in rows if not r["ok"]]})
    return 0 if len(rows) == len(successful) else 1


if __name__ == "__main__":
    raise SystemExit(main())
