import json
from types import SimpleNamespace

import pytest

from roboscenario import runtime


def test_collection_requires_unambiguous_pins():
    requirements = runtime._requirements()
    assert set(runtime.pins(requirements)) == set(runtime.PACKAGES)
    with pytest.raises(ValueError, match="Missing"):
        runtime.pins([])
    for bad in ("main", "f" * 40):
        with pytest.raises(ValueError, match="exact Git revision"):
            runtime.pins(
                requirements
                + [f"roboassets @ git+https://github.com/RoboGoGoGo/RoboAssets.git@{bad}"]
            )


@pytest.mark.parametrize("package", runtime.PACKAGES)
@pytest.mark.parametrize("archive", [True, False])
def test_check_actual_import_and_installed_revision(monkeypatch, tmp_path, archive, package):
    commit = "e" * 40
    origin = (
        dict(url=f"file:///tmp/{package}-{commit}.tar.gz", archive_info={})
        if archive
        else dict(
            url=f"https://github.com/RoboGoGoGo/{package}.git", vcs_info=dict(commit_id=commit)
        )
    )
    dist = SimpleNamespace(
        version="0.21.0", locate_file=tmp_path.joinpath, read_text=lambda _: json.dumps(origin)
    )
    spec = SimpleNamespace(origin=tmp_path / package / "__init__.py")
    monkeypatch.setattr(runtime.metadata, "distribution", lambda _: dist)
    monkeypatch.setattr(runtime, "find_spec", lambda _: spec)
    assert runtime._installed(package, commit)["commit"] == commit
    with pytest.raises(ValueError, match="requires"):
        runtime._installed(package, "d" * 40)
    spec.origin = tmp_path / "other" / package / "__init__.py"
    with pytest.raises(ValueError, match="shadowed"):
        runtime._installed(package, commit)


def test_collection_rechecks_kitchen_before_next_trial(monkeypatch, tmp_path):
    requirements = runtime._requirements()
    pinned = runtime.pins(requirements)
    latest = pinned["roboassets"]
    monkeypatch.setattr(runtime, "ROOT", tmp_path)
    monkeypatch.setattr(runtime, "CHECKOUT", True)
    monkeypatch.setattr(runtime, "_requirements", lambda: requirements)
    monkeypatch.setattr(runtime, "kitchen_revision", lambda root, pin: latest)

    def installed(name, expected):
        if pinned[name] != expected:
            raise ValueError(f"{name} requires {expected}")
        return {"commit": expected}

    monkeypatch.setattr(runtime, "_installed", installed)
    assert runtime.pickup_runtime()["roboassets"]["commit"] == latest
    latest = "e" * 40
    with pytest.raises(ValueError, match=f"roboassets requires {latest}"):
        runtime.pickup_runtime()
