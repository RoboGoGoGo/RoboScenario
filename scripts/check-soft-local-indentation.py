"""Qualify local elastic response with rigid motion removed and an unloaded control.

Diagnostic only: preserve native states in RAM; create no robot episodes or data.
The 25 mm contact volume retains the complete original 4K scanned visual skin.
"""

import argparse
import hashlib
import json
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from roboscenario.soft_scan_scene import SoftScanScene


class LocalProbe(SoftScanScene):
    def __init__(self, *args, solver="Newton", **kwargs):
        self.solver_name = solver
        super().__init__(*args, **kwargs)

    def build(self, source):
        root = ET.fromstring(super().build(source))
        root.find("option").set("solver", self.solver_name)
        body = root.find(".//body[@name='platen']")
        body.set("pos", ".04 -.02 1.12")
        body.find("geom").set("size", ".025 .025 .01")
        body.find("geom").set("mass", ".05")
        root.find("actuator/position").set("forcerange", "-2 2")
        return ET.tostring(root, encoding="unicode")


def elastic_displacement(before, after):
    u, _, vt = np.linalg.svd((before - before.mean(0)).T @ (after - after.mean(0)))
    rotation = u @ vt
    if np.linalg.det(rotation) <= 0:
        raise ValueError("Rigid registration must preserve orientation.")
    rigid = (before - before.mean(0)) @ rotation + after.mean(0)
    return after - rigid


def tick(scene, count, phase, target=None):
    for index in range(count):
        if target is not None:
            scene.data.ctrl[0] = target(index, count)
        for _ in range(4):
            scene.step(10)
        if (index + 1) % 50 == 0:
            print(
                json.dumps(
                    dict(
                        stage=phase,
                        tick=index + 1,
                        native_time_s=scene.data.time,
                        wall_seconds=time.monotonic() - STARTED,
                        recording=False,
                    )
                ),
                flush=True,
            )


def make_scene(folder, solver):
    return LocalProbe(folder=folder, dof="full", timestep=0.00025, solver=solver)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--asset", type=Path, default=Path("runs/asset-candidates/teddy-soft-regular-grid-25mm-v1")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("runs/scanned-soft-local-full-contact-v1")
    )
    parser.add_argument("--solver", choices=("Newton", "CG"), default="Newton")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    scene = make_scene(args.asset, args.solver)
    initial = {key: getattr(scene.data, key).copy() for key in ("qpos", "qvel", "ctrl")}
    try:
        tick(scene, 100, "settling")
        before = scene.data.flexvert_xpos.copy()
        near = (abs(scene.nodes[:, 0] - 0.04) < 0.035) & (abs(scene.nodes[:, 1] + 0.02) < 0.035)
        far = (scene.nodes[:, 0] < -0.06) & (scene.nodes[:, 1] > 0.03)
        tick(scene, 100, "compressing", lambda i, n: 0.235 * (i + 1) / n)
        tick(scene, 50, "holding")
        after = scene.data.flexvert_xpos.copy()
        elastic = elastic_displacement(before, after)
        local_drop, far_drop = -float(elastic[near, 2].mean()), -float(elastic[far, 2].mean())
        metrics = scene.metrics()
        report = dict(
            stage="loaded",
            local_elastic_drop_m=local_drop,
            far_elastic_drop_m=far_drop,
            mean_local_absolute_drop_m=float((before[near, 2] - after[near, 2]).mean()),
            native_metrics=metrics,
            recording=False,
        )
        print(json.dumps(report), flush=True)
        assert local_drop > 0.0005 and local_drop - far_drop > 0.0005, report
        assert metrics["platen_contact_force_N"] > 0.1 and metrics["pinned_nodes"] == 0
        tick(scene, 70, "retracting", lambda i, n: 0.235 * (1 - (i + 1) / n))
        tick(scene, 100, "recovering")
        recovered = scene.data.flexvert_xpos.copy()
        recovery_error = np.linalg.norm(elastic_displacement(before, recovered), axis=1)
        report.update(
            mean_shape_recovery_error_m=float(recovery_error.mean()),
            maximum_shape_recovery_error_m=float(recovery_error.max()),
            mean_absolute_position_change_m=float(
                np.linalg.norm(recovered - before, axis=1).mean()
            ),
            minimum_native_tet_volume_ratio=scene.minimum_native_tet_volume_ratio,
            maximum_native_tet_volume_ratio=scene.maximum_native_tet_volume_ratio,
        )
        print(
            json.dumps(
                dict(stage="recovered", **{k: v for k, v in report.items() if k != "stage"})
            ),
            flush=True,
        )
        assert recovery_error.mean() < 0.001 and recovery_error.max() < 0.003, report
        assert scene.metrics()["platen_contact_force_N"] < 0.01
    finally:
        scene.close()
    control = make_scene(args.asset, args.solver)
    try:
        for key, values in initial.items():
            np.testing.assert_array_equal(getattr(control.data, key), values)
        tick(control, 100, "control_settling")
        np.testing.assert_array_equal(before, control.data.flexvert_xpos)
        tick(control, 150, "control_unloaded")
        elastic = elastic_displacement(before, control.data.flexvert_xpos.copy())
        unloaded_local = -float(elastic[near, 2].mean())
        assert abs(unloaded_local) < 0.0005 and local_drop - unloaded_local > 0.0005, unloaded_local
        report.update(
            stage="qualified",
            passed=True,
            exact_initial_state_match=True,
            unloaded_local_elastic_drop_m=unloaded_local,
            physical_candidate_manifest_sha256=hashlib.sha256(
                (args.asset / "manifest.json").read_bytes()
            ).hexdigest(),
            source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            native_solver=args.solver,
            wall_seconds=time.monotonic() - STARTED,
            scope="Local rigid-motion-corrected elastic indentation and shape recovery under a driven probe; no robot plush grasp, material calibration or real-time qualification.",
            recording=False,
        )
        (args.output / "qualification.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report), flush=True)
    finally:
        control.close()


if __name__ == "__main__":
    STARTED = time.monotonic()
    main()
