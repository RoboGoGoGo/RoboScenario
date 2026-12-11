#!/usr/bin/env python3
"""Independent plane-stress tensile/recovery benchmark; no robot episodes."""

import argparse
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    assert mujoco.__version__ == "4.1.0"
    nx, ny, length, width = 51, 6, 1.0, 0.1
    vertices = np.array(
        [
            [length * (i / (nx - 1) - 0.5), width * (j / (ny - 1) - 0.5), 0]
            for i in range(nx)
            for j in range(ny)
        ]
    )
    faces = []
    for i in range(nx - 1):
        for j in range(ny - 1):
            a = i * ny + j
            b = a + ny
            faces.extend([[a, b, b + 1], [a, b + 1, a + 1]])
    root = ET.Element("mujoco", model="plane-stress-tensile-coupon")
    ET.SubElement(root, "compiler", angle="radian")
    ET.SubElement(
        root,
        "option",
        gravity="0 0 0",
        timestep=".001",
        integrator="discrete",
        solver="Newton",
        jacobian="sparse",
        iterations="150",
    )
    world = ET.SubElement(root, "worldbody")
    body = ET.SubElement(world, "body", name="coupon", pos="0 0 1")
    flex = ET.SubElement(
        body,
        "flexcomp",
        name="coupon",
        type="direct",
        dim="2",
        point=" ".join(map(str, vertices.ravel())),
        element=" ".join(map(str, np.array(faces).ravel())),
        mass=".02",
        radius=".0015",
    )
    ET.SubElement(
        flex,
        "elasticity",
        young="2e6",
        poisson=".3",
        thickness=".0006",
        elastic2d="both",
        damping=".03",
    )
    ET.SubElement(flex, "pin", id=" ".join(map(str, range(ny))))
    ET.SubElement(flex, "contact", selfcollide="none")
    xml = ET.tostring(root, encoding="unicode")
    (args.output / "model.xml").write_text(xml + "\n")
    m = mujoco.MjModel.from_xml_string(xml)
    assert m.neq == 0
    rows = []
    for force in (0.5, 1.0):
        d = mujoco.MjData(m)
        mujoco.mj_forward(m, d)
        initial = d.flexvert_xpos.copy()
        right = np.arange((nx - 1) * ny, nx * ny)
        ids = m.flex_vertbodyid[right]
        weights = np.ones(ny)
        weights[[0, -1]] = 0.5
        weights /= weights.sum()
        for tick in range(2000):
            fraction = min(1, (tick + 1) / 300)
            fraction = fraction * fraction * (3 - 2 * fraction)
            d.xfrc_applied[ids, 0] = force * weights * fraction
            mujoco.mj_step(m, d)
            assert not d.warning.number.any() and np.isfinite(d.qpos).all()
        mujoco.mj_forward(m, d)
        strain = float((d.flexvert_xpos[right, 0] - initial[right, 0]).mean() / length)
        expected = force / (2e6 * 0.0006 * width)
        mid = np.arange((nx // 2) * ny, (nx // 2 + 1) * ny)
        measured_width = float(np.ptp(d.flexvert_xpos[mid, 1]))
        poisson = -(measured_width / width - 1) / expected
        assert abs(strain / expected - 1) < 0.05, (force, strain, expected)
        assert abs(poisson - 0.3) < 0.03, poisson
        d.xfrc_applied[:] = 0
        mujoco.mj_step(m, d, nstep=2000)
        mujoco.mj_forward(m, d)
        recovery = float(np.linalg.norm(d.flexvert_xpos - initial, axis=1).max())
        assert recovery < 1e-5, recovery
        row = dict(
            force_n=force,
            measured_axial_strain=strain,
            analytic_small_strain=expected,
            relative_strain_error=abs(strain / expected - 1),
            measured_poisson_ratio=poisson,
            maximum_unloaded_shape_error_m=recovery,
            native_warnings=d.warning.number.tolist(),
        )
        rows.append(row)
        print(json.dumps(row), flush=True)
    ratio = rows[1]["measured_axial_strain"] / rows[0]["measured_axial_strain"]
    assert abs(ratio - 2) < 0.06, ratio
    result = dict(
        passed=True,
        rows=rows,
        load_doubling_strain_ratio=ratio,
        material_constants=dict(
            young_pa=2e6, poisson=0.3, thickness_m=0.0006, rayleigh_damping_s=0.03
        ),
        analytic_constitutive_response_checked=True,
        measured_cotton_calibration=False,
        scope="Native plane-stress constitutive response and unloaded recovery under independently computed tensile loads. This fixture pins one edge; the free sewn garment remains a separate unpinned model. No real-cotton strength, anisotropy, hysteresis or wet-material qualification.",
        recording=False,
        generated_episodes=0,
    )
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
