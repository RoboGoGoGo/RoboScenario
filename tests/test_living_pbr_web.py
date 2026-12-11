from types import SimpleNamespace

from roboscenario import household_live_web, living_pbr_release, living_pbr_web


def test_current_living_room_does_not_downgrade_invalid_release(tmp_path, monkeypatch):
    release = tmp_path/"current.json"
    monkeypatch.setattr(living_pbr_release, "RELEASE", release)
    parent = object()
    monkeypatch.setattr(household_live_web, "LiveHouseholdRobot", lambda jobs:parent)
    assert living_pbr_web.current_rover_session(None) is parent
    release.write_text("invalid")
    monkeypatch.setattr(living_pbr_release, "available", lambda sha:False)
    assert isinstance(living_pbr_web.current_rover_session(None), living_pbr_web.LivePBRLiving)
    assert not living_pbr_web.current_rover_available("scene")


def test_current_living_worker_requires_exact_gate_and_entry(monkeypatch):
    checks, calls = [], []
    monkeypatch.setattr(living_pbr_release, "verify", lambda:checks.append(True))
    monkeypatch.setattr(living_pbr_web, "current_room", lambda *args:("rover-source-storage", "scanned"))
    monkeypatch.setattr(living_pbr_web, "native_room_runner", lambda checkout,name:name)
    live = living_pbr_web.LivePBRLiving(SimpleNamespace(checkout="checkout"))
    monkeypatch.setattr(live, "_launch", lambda *args,**kwargs:calls.append((args,kwargs)))
    live.start(dict(seed=4101))
    assert checks == [True]
    assert calls == [(("open-living-pbr.sh", 4101, {"action":"frame"}), dict(extra_args=("--current",)))]
