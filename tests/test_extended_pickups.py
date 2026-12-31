"""Extended RoboCasa models are opt-in and keep their sources through a kitchen lift."""

import os
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("roboassets.imported")

from roboassets import imported

from roboscenario import collect, tasks
from roboscenario.kitchen import extended, ingredients, outcomes, replay, station, trials

JAR = "robocasa_lightwheel_cinnamon_cinnamon004"


def test_only_explicit_lifts_offer_extended_models():
    action = tasks.LIFT.describe()
    extra = {t["key"]: t for t in action["targets"] if t.get("scope") == "extended"}
    assert extra.keys() == extended.LIFTS.keys()
    assert all(
        t["creator"] == "Lightwheel AI" and t["license"] == "CC BY 4.0" for t in extra.values()
    )
    assert [k for k, t in extra.items() if not t["local_import"]] == [extended.SPOON]
    assert all(k == t["asset"] and t["source"] == "RoboCasa365" for k, t in extra.items())
    assert all(t.asset not in extra for t in tasks.shuffled_targets("lift"))
    assert {t.key for t in tasks.shuffled_targets("lift")} == {
        "mug",
        "cup",
        "tomato",
        "egg",
        "lime",
        "plum",
    }
    assert "extended_model" not in tasks.shuffle(342)["design"]
    with pytest.raises(ValueError, match="Unknown pickup"):
        tasks.shuffle(342, "put", object_key=JAR)


def test_missing_or_different_import_fails_before_collection(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(imported, "rows", lambda: {})
    with pytest.raises(SystemExit, match="2"):
        collect.main(["--workspace", str(tmp_path), "--object", JAR])
    assert "ROBOASSETS_ROBOCASA" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())
    wrong = {"sources": ["robocasa"], "quality": {"origin": {"creator": "unknown"}}}
    monkeypatch.setattr(imported, "rows", lambda: {JAR: wrong})
    with pytest.raises(ValueError, match="Unexpected model origin"):
        tasks.resolve("lift", JAR, 342)


def test_saved_lift_pins_model_and_license_even_when_the_recipe_matches(monkeypatch):
    row = dict(
        title="Cinnamon 004",
        sources=["robocasa"],
        quality=dict(
            origin=dict(
                kind="adapted",
                creator="Lightwheel AI",
                license="CC BY 4.0",
                source="https://example.org",
                note="Converted.",
            )
        ),
        digests=dict(ggg="a" * 64, glb="b" * 64),
    )
    monkeypatch.setattr(imported, "rows", lambda: {JAR: row})
    saved = dict(tasks.shuffle(342, "lift", object_key=JAR), task="lift")
    item = saved["design"]["extended_model"]
    assert item["id"] == saved["object"] == JAR
    assert item["scope"] == "extended"
    assert item["creator"] == "Lightwheel AI" and item["license"] == "CC BY 4.0"
    assert item["license_url"] == "https://creativecommons.org/licenses/by/4.0/"
    assert item["note"] == "Converted."
    assert item["ggg_sha256"] == row["digests"]["ggg"]
    assert item["glb_sha256"] == row["digests"]["glb"]
    assert replay._recorded_spec(saved) == tasks.resolve("lift", JAR, 342)
    for key in ("glb_sha256", "ggg_sha256", "license"):
        stale = dict(saved["design"], extended_model=dict(item, **{key: "different"}))
        with pytest.raises(ValueError, match="Recorded source"):
            ingredients.load(stale, JAR)
        with pytest.raises(ValueError, match="saved kitchen differs"):
            replay._recorded_spec(dict(saved, design=stale))


def _require_model(name):
    if name not in imported.rows():
        pytest.skip("Needs the local RoboCasa conversion")
    if name == extended.SPOON:
        root = Path(os.environ.get("ROBOASSETS_PACKS", imported.ROOT / "docs"))
        if not (root / "imported-0.21.0.zip").is_file():
            pytest.skip("Needs the shared imported models pack")


@pytest.mark.parametrize("name", extended.LIFTS)
def test_native_extended_grasp_sites_and_source_files(name):
    _require_model(name)
    request = tasks.resolve("lift", name, 342)
    origin = request["design"]["extended_model"]
    for ext in ("ggg", "glb"):
        assert sha256(imported.member(name, ext)).hexdigest() == origin[ext + "_sha256"]
    scene = station.build_station(342, **request)
    item = next(p for p in scene.places if p.name == scene.item)
    original = imported.load(name)
    left, right = station._grasp_sites(item)
    if name == extended.SPOON:
        from roboassets.solids import body_frame

        assert original != item.asset and item.asset.compound
        assert sum(p.mass for p in item.asset.parts) == original.parts[0].mass
        assert left[2] - item.center[2] == pytest.approx(0.01965)
        assert np.linalg.norm(left - right) == pytest.approx(0.0169)
        center = (item.root @ body_frame(item.asset)[0])[:3, 3]
        np.testing.assert_allclose((left + right)[:2] / 2, center[:2], atol=1e-10)
        assert len(scene.contact_parts) == 24
    else:
        assert item.asset == original
        assert 0.022 < left[2] - item.center[2] < 0.12
        assert 0.035 < np.linalg.norm(left - right) < 0.067
        assert len(scene.contact_parts) == 8
    assert scene.item == name and scene.destination is None


def test_spoon_mesh_and_collision_profile_survive_the_demo_round_trip():
    _require_model(extended.SPOON)
    pytest.importorskip("trimesh")
    from dataclasses import replace

    import roboassets as ra

    name = extended.SPOON
    model = extended.load(name, extended.source(name))
    saved = ra.Place(name, ra.Asset.loads(model.dumps()), (0.0, 0.0, 0.0))
    skin = extended.visual_options([saved])["skins"][name]
    assert skin.asset == model
    np.testing.assert_allclose(skin.skin.bounds, imported.load(name).bounds, atol=2e-6)
    changed = replace(saved, asset=replace(saved.asset, sites=()))
    with pytest.raises(ValueError, match="Unexpected contact profile"):
        extended.visual_options([changed])


@pytest.mark.parametrize("name", [JAR, extended.SPOON])
def test_extended_lift_uses_both_pads_and_releases_support(name):
    _require_model(name)
    scene = station.build_station(342, **tasks.resolve("lift", name, 342))
    data = trials.execute(scene)
    outcome = outcomes.score(scene, data)
    assert outcome["passed"] and outcome["peak_rise_m"] >= tasks.LIFT_M
    assert np.all(data["jaw_n"][-tasks.HOLD_TICKS :, 0] > 0.2)
    assert np.all(data["support_n"][-tasks.HOLD_TICKS :, 0] < 0.1)
    assert outcome["shifts_m"]["bowl"] < tasks.MAX_SHIFT_M
    if name == extended.SPOON:
        # Check the spoon itself, since the simulator measures its principal axes.
        from roboassets.solids import body_frame

        item = next(p for p in scene.places if p.name == name)
        rotations = data["rotation"][:, 0] @ body_frame(item.asset)[0][:3, :3].T
        assert rotations[:, 2, 2].min() > np.cos(np.deg2rad(5))
        assert data["contact_n"].max() == 0
