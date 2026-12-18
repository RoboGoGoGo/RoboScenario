"""Check programmable LIBERO recordings with small, local test geometries."""

import json

import numpy as np
import pytest

from roboscenario import PandaScene, audit_paths, generate_paths, load_path, panda_drawer, vla
from roboscenario.camera_rig import PandaRig

pytest.importorskip("numba")


@pytest.fixture
def xml(tmp_path):
    path = tmp_path / "cabinet.xml"
    path.write_text("""<mujoco><worldbody>
      <body name="base">
       <geom type="box" pos=".115 0 .18" size=".01 .09 .05"/>
       <geom type="box" pos="-.115 0 .18" size=".01 .09 .05"/>
       <body pos="0 -.05 .17">
        <joint name="top_level" type="slide" axis="0 1 0" range="-.15 0" damping="2"/>
        <geom type="box" size=".075 .012 .045" mass=".4"/>
       </body>
      </body>
    </worldbody></mujoco>""")
    return path


def test_fixed_reference_removes_ambiguous_drawer_start(xml):
    def frame(x, q, cabinet):
        case = {"origin": [x, 0, 0.29], "q": q}
        env, _, obs = panda_drawer.setup(xml, case, 500, cabinet=cabinet)
        return PandaRig(env, None, 96).capture(obs)

    first, second = (0.52, -0.06), (0.54, -0.08)
    np.testing.assert_array_equal(frame(*first, False)["rgb"], frame(*second, False)["rgb"])
    a, b = frame(*first, True), frame(*second, True)
    assert np.any(a["instance"] == 200) and np.any(a["instance"] >= 1000)
    assert np.any(a["rgb"][0] != b["rgb"][0])


def test_replay_with_cabinet_and_check_asset(xml, tmp_path):
    folder = tmp_path / "test"
    scene = PandaScene(task="drawer", asset=xml, seed=34000)
    assert scene.goals == ("close", "hold")
    with pytest.raises(ValueError, match="gripper"):
        scene.sample_path(2, grip=1)
    assert not np.array_equal(scene.sample_path(4), scene.reference_path())
    scene.follow(scene.sample_path(4))
    assert "travel_m" in scene.score()
    scene.reset(goal="hold")
    scene.hold(steps=12)
    result = scene.save(folder)
    assert result["success"] == 1
    assert audit_paths(folder, asset=xml) == result
    assert vla.manifest(folder)["schedule"]["sampling"]["geometry"]["cabinet"]
    scene2, commands = load_path(folder, "layout-34000-hold-p0", frame=7, asset=xml)
    assert scene2.task == "drawer" and scene2.steps == 7
    scene2.follow(commands)
    assert scene2.score() == scene.score()
    xml.write_bytes(xml.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="differs"):
        load_path(folder, "layout-34000-hold-p0", asset=xml)
    with pytest.raises(ValueError, match="differs"):
        audit_paths(folder, asset=xml)
    with pytest.raises(ValueError, match="differs"):
        scene.save(tmp_path / "other")
    assert not (tmp_path / "other").exists()


def test_mesh_selection_and_replay_without_asset_distribution(tmp_path):
    # A tetrahedron exercises the mesh path and time alignment only.
    name = "red_coffee_mug"
    file = tmp_path / name / (name + "_col.obj")
    file.parent.mkdir()
    file.write_text(
        "v 0 0 0\nv .04 0 0\nv 0 .04 0\nv 0 0 .09\nf 1 3 2\nf 1 2 4\nf 1 4 3\nf 2 3 4\n"
    )
    folder = tmp_path / "data"
    cfg = dict(task="mug", asset=tmp_path, mesh=name)
    scene = PandaScene(**cfg)
    assert scene.goals == ("rim", "hold")
    a, b = scene.teacher_points()
    np.testing.assert_allclose(b - a, [0, 0.09, 0])
    assert scene.reference_path().shape == scene.sample_path(2).shape == (92, 4)
    scene.hold(steps=8)
    with pytest.raises(ValueError, match="58"):
        scene.save(folder)
    result = generate_paths(folder, goals="hold", **cfg)
    assert result["episodes"] == 1
    assert audit_paths(folder, asset=tmp_path) == result
    assert next(iter(vla.manifest(folder)["episodes"].values()))["mesh"] == name
    file.write_text("different")
    with pytest.raises(ValueError, match="differs"):
        audit_paths(folder, asset=tmp_path)
    plan = json.loads((folder / "plan.json").read_text())
    assert str(tmp_path) not in json.dumps(plan)
