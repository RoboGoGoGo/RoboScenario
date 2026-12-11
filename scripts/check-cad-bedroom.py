"""Check CAD import and manual bedroom mechanisms; never record episodes."""

import hashlib
import json
from pathlib import Path

import mujoco
import numpy as np

from roboscenario import cad_room
from roboscenario.cad_assembly import read_asset, resolve_asset


def main():
    asset = read_asset(cad_room.FOLDER)
    scene = resolve_asset(cad_room.FOLDER)
    model = mujoco.MjModel.from_xml_string(scene.xml)
    properties = []
    for link in asset["links"]:
        body = model.body(link["name"])
        rotation = np.empty(9)
        mujoco.mju_quat2Mat(rotation, body.iquat)
        rotation = rotation.reshape(3, 3)
        inertia = rotation @ np.diag(body.inertia) @ rotation.T
        assert np.isclose(body.mass, link["mass_kg"], rtol=1e-12)
        assert np.allclose(body.ipos, link["center_of_mass_m"], atol=1e-12)
        assert np.allclose(inertia, link["inertia_kg_m2"], atol=1e-10)
        properties.append(dict(name=link["name"], mass_kg=float(body.mass)))
    room = cad_room.CADBedroom(5101)
    rows = []
    try:
        for seed in (5101, 5113, 5129):
            room.reset(seed)
            initial = room.state()
            assert all(p["supported"] for p in initial["assets"])
            notebook = next(p for p in initial["assets"] if p["id"] == "drawer-notebook")
            assert notebook["blocked_by"] == "dresser-top"
            cycles = []
            for key in room.fixtures:
                if not room.fixtures[key].get("joint"):
                    continue
                room.move_fixture(key, True)
                opened = room.fraction(key)
                assert opened > 0.90, (key, opened)
                if key == "dresser-top":
                    transported = next(
                        p for p in room.state()["assets"] if p["id"] == "drawer-notebook"
                    )
                    travel = np.linalg.norm(
                        np.asarray(transported["position"]) - notebook["position"]
                    )
                    assert transported["supported"] and transported["blocked_by"] is None
                    assert 0.34 < travel < 0.40, travel
                room.move_fixture(key, False)
                closed = room.fraction(key)
                assert closed < 0.04, (key, closed)
                cycles.append(dict(fixture=key, open_fraction=opened, closed_fraction=closed))
            assert np.isfinite(room.data.qpos).all() and np.isfinite(room.data.qvel).all()
            assert not room.data.warning.number.any(), room.data.warning.number
            assert not room.data.qfrc_applied.any()
            assert not room.data.xfrc_applied.any()
            assert all(p["supported"] for p in room.state()["assets"])
            rows.append(
                dict(seed=seed, cycles=cycles, all_loose_assets_supported=True, native_warnings=0)
            )
        result = dict(
            passed=True,
            layout=cad_room.LAYOUT,
            mujoco_version=mujoco.__version__,
            model_sha256=room.identity,
            asset_manifest_sha256=hashlib.sha256(
                (cad_room.FOLDER / "manifest.json").read_bytes()
            ).hexdigest(),
            implementation_sha256={
                name: hashlib.sha256(
                    Path(cad_room.__file__).with_name(name).read_bytes()
                ).hexdigest()
                for name in ("cad_room.py", "cad_assembly.py")
            },
            imported_mass_com_inertia_match=True,
            link_properties=properties,
            manual_drawer_force_limit_n=60,
            manual_drawer_target_speed_m_s=0.08,
            rows=rows,
            loaded_notebook_mass_kg=0.17,
            robot_manipulation_qualified=False,
            physical_scope=asset["physics_scope"],
            recording=False,
        )
        cad_room.CHECK.mkdir(exist_ok=False, parents=True)
        (cad_room.CHECK / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result), flush=True)
    finally:
        room.close()


if __name__ == "__main__":
    main()
