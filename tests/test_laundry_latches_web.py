import pytest

from roboscenario import (
    laundry_current,
    laundry_latched_release,
    laundry_latched_scene,
    laundry_pbr_release,
    laundry_web,
)


def test_without_extension_the_current_parent_is_preserved(tmp_path, monkeypatch):
    base = tmp_path / "base.json"
    base.write_text("current")
    monkeypatch.setattr(laundry_latched_release, "RELEASE", tmp_path / "missing.json")
    monkeypatch.setattr(laundry_current, "RELEASE", base)
    monkeypatch.setattr(laundry_current, "available", lambda: True)
    monkeypatch.setattr(laundry_current, "resolve_room", lambda: "qualified-parent")
    assert laundry_web.current_scene() == "qualified-parent"


def test_installed_extension_selects_one_current_scene_and_launcher(tmp_path, monkeypatch):
    release = tmp_path / "current.json"
    release.write_text("current")
    monkeypatch.setattr(laundry_latched_release, "RELEASE", release)
    # Test the latch launcher branch independently of the newer PBR release
    # installed in a prepared development checkout.
    monkeypatch.setattr(laundry_pbr_release, "RELEASE", tmp_path / "missing-pbr.json")
    monkeypatch.setattr(laundry_latched_release, "verify", lambda: dict(passed=True))
    monkeypatch.setattr(laundry_latched_scene, "resolve_latched_room", lambda: "qualified-current")
    monkeypatch.setattr(laundry_web, "native_room_runner", lambda checkout, script: script)
    assert laundry_web.current_scene() == "qualified-current"
    assert laundry_web.laundry_runner(tmp_path) == "open-laundry-latched.sh"


def test_invalid_installed_extension_does_not_fall_back(tmp_path, monkeypatch):
    release = tmp_path / "current.json"
    release.write_text("current")
    monkeypatch.setattr(laundry_latched_release, "RELEASE", release)

    def invalid():
        raise ValueError("Native latch qualification is unavailable")

    monkeypatch.setattr(laundry_latched_release, "verify", invalid)
    monkeypatch.setattr(laundry_current, "resolve_room", lambda: pytest.fail("must not downgrade"))
    with pytest.raises(ValueError, match="qualification"):
        laundry_web.current_scene()
