"""Contact incidence alone must not count as a load-bearing native grasp."""

import json
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize("pad_x,expected", [(0.023, True), (0.025, False)])
def test_native_pad_forces_and_json_evidence(pad_x, expected):
    mj = pytest.importorskip("mujoco")
    from roboscenario.native_mesh_grasp import NativeMeshGrasp

    model = mj.MjModel.from_xml_string(f"""<mujoco>
      <option gravity="0 0 0"/><worldbody>
        <geom name="left" type="box" pos="-{pad_x} 0 .1" size=".004 .035 .035" margin=".003" gap=".003"/>
        <geom name="right" type="box" pos="{pad_x} 0 .1" size=".004 .035 .035" margin=".003" gap=".003"/>
        <body name="toy" pos="0 0 .1"><freejoint/>
          <geom name="toy_contact" type="box" size=".02 .02 .02" mass=".2"/>
        </body>
      </worldbody></mujoco>""")
    data = mj.MjData(model)
    mj.mj_forward(model, data)
    left, right, toy = (model.geom(name).id for name in ("left", "right", "toy_contact"))
    state = SimpleNamespace(
        model=model,
        data=data,
        body=model.body("toy").id,
        geoms={toy},
        robot_geoms={left, right},
        pads=[{left}, {right}],
    )
    assert data.ncon > 0, "Both cases have native contact records, including inactive proximity."
    evidence = NativeMeshGrasp.evidence(state)
    assert evidence["pads"] == [expected, expected]
    if expected:
        assert min(evidence["pad_normal_force_N"]) > 0.05
    else:
        assert evidence["pad_normal_force_N"] == [0, 0]
    assert evidence["external_supports"] == []
    assert json.loads(json.dumps(evidence)) == evidence
