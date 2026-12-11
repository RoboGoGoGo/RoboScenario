"""Prepare a native elastic charging lead for the live bedroom phone.

Run in the existing MuJoCo 3.3 household environment. Only model geometry and
plugin configuration are exported; no physics trajectories are recorded.
"""

import hashlib
import json
import math
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco


def rounded_connector(assets, name, half, corner, bevel):
    """Full rounded cross sections and end bevels; separate contact boxes."""
    hx, hy, hz = half
    vertices, faces = [], []
    rings = [
        (-hx, bevel),
        (-hx + bevel * 0.3, bevel * 0.5),
        (-hx + bevel, 0),
        (hx - bevel, 0),
        (hx - bevel * 0.3, bevel * 0.5),
        (hx, bevel),
    ]
    for x, inset in rings:
        y, z, radius = hy - inset, hz - inset, max(corner - inset * 0.5, corner * 0.25)
        for cy, cz, angle in (
            (y - radius, z - radius, 0),
            (-y + radius, z - radius, math.pi / 2),
            (-y + radius, -z + radius, math.pi),
            (y - radius, -z + radius, 3 * math.pi / 2),
        ):
            for i in range(17):
                theta = angle + math.pi * 0.5 * i / 16
                vertices.append((x, cy + radius * math.cos(theta), cz + radius * math.sin(theta)))
    n = 68
    for ring in range(len(rings) - 1):
        for i in range(n):
            a, b = ring * n + i, ring * n + (i + 1) % n
            c, d = a + n, b + n
            faces.extend(((a, b, d), (a, d, c)))
    for index, sign in ((0, -1), (len(rings) - 1, 1)):
        center = len(vertices)
        vertices.append((rings[index][0], 0, 0))
        for i in range(n):
            a, b = index * n + i, index * n + (i + 1) % n
            faces.append((center, b, a) if sign < 0 else (center, a, b))
    ET.SubElement(
        assets,
        "mesh",
        name=name,
        vertex=" ".join(str(x) for p in vertices for x in p),
        face=" ".join(str(i) for face in faces for i in face),
    )


def main():
    if not mujoco.__version__.startswith("3.3."):
        raise ValueError("Use the isolated household MuJoCo 3.3 runtime.")
    root = Path(__file__).resolve().parents[1]
    folder = root / "runs/asset-candidates/phone-cord"
    folder.mkdir(parents=True, exist_ok=True)
    xml = """<mujoco model="Native phone charging lead">
      <compiler angle="radian"/>
      <extension><plugin plugin="mujoco.elasticity.cable"/></extension>
      <worldbody><body name="attachment">
        <composite prefix="phone_cord_" type="cable" curve="s" count="81 1 1"
          size=".5" offset="0 -.09 .008" initial="none">
          <plugin plugin="mujoco.elasticity.cable">
            <config key="bend" value="10000000"/>
            <config key="twist" value="30000000"/>
          </plugin>
          <joint kind="main" damping=".0001"/>
          <geom type="capsule" size=".0018" density="1100" friction=".7 .005 .001"
            rgba=".035 .038 .043 1" solref=".004 1"/>
        </composite>
      </body></worldbody></mujoco>"""
    tree = ET.fromstring(mujoco.MjSpec.from_string(xml).to_xml())
    assets = ET.SubElement(tree, "asset")
    rounded_connector(assets, "phone_cord_housing_shape", (0.009, 0.006, 0.003), 0.0012, 0.0006)
    rounded_connector(assets, "phone_cord_shell_shape", (0.005, 0.0057, 0.0025), 0.0005, 0.00015)
    end = tree.find(".//body[@name='phone_cord_B_last']")
    # The free-end connector belongs to the final link, so a pull on the
    # phone transmits through the entire native rod. It is not another prop
    # floating beside the cable or a body teleported by the frontend.
    ET.SubElement(
        end,
        "geom",
        name="phone_cord_usb_housing_contact",
        type="box",
        pos=".01525 0 0",
        size=".009 .006 .003",
        rgba=".04 .045 .05 1",
        mass=".004",
        group="3",
    )
    ET.SubElement(
        end,
        "geom",
        name="phone_cord_usb_shell_contact",
        type="box",
        pos=".02925 0 0",
        size=".005 .0057 .0025",
        rgba=".65 .67 .69 1",
        mass=".0015",
        group="3",
    )
    for name, shape, pos, color in (
        ("housing", "housing", ".01525 0 0", ".04 .045 .05 1"),
        ("shell", "shell", ".02925 0 0", ".65 .67 .69 1"),
    ):
        ET.SubElement(
            end,
            "geom",
            name="phone_cord_usb_" + name,
            type="mesh",
            mesh="phone_cord_" + shape + "_shape",
            pos=pos,
            rgba=color,
            mass="0",
            contype="0",
            conaffinity="0",
            group="1",
        )
    ET.SubElement(
        end,
        "geom",
        name="phone_cord_usb_insert",
        type="box",
        pos=".0344 0 0",
        size=".0002 .0048 .0018",
        rgba=".025 .028 .03 1",
        mass="0",
        contype="0",
        conaffinity="0",
        group="1",
    )
    for index in range(4):
        ET.SubElement(
            end,
            "geom",
            name=f"phone_cord_usb_pin_{index}",
            type="box",
            pos=f".03465 {-0.003 + index * 0.002} -.0006",
            size=".00015 .0005 .0002",
            rgba=".72 .52 .12 1",
            mass="0",
            contype="0",
            conaffinity="0",
            group="1",
        )
    model = ET.tostring(tree, encoding="unicode")
    (folder / "model.xml").write_text(model + "\n")
    receipt = dict(
        asset="phone_cord",
        license="Apache-2.0",
        author="RoboScenario contributors",
        native_runtime=mujoco.__version__,
        native_plugin="mujoco.elasticity.cable",
        length_m=0.5,
        radius_m=0.0018,
        segments=80,
        bend_pa=1e7,
        twist_pa=3e7,
        geometry_decimated=False,
        constitutive_parameters_calibrated=False,
        files={"model.xml": hashlib.sha256((model + "\n").encode()).hexdigest()},
        recipe_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    )
    (folder / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(folder)


if __name__ == "__main__":
    main()
