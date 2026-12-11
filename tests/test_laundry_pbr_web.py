from types import SimpleNamespace

from roboscenario import laundry_pbr_release, laundry_pbr_web, rover_optics_web


def test_current_detailed_room_never_silently_downgrades(tmp_path,monkeypatch):
    release=tmp_path/"current.json"
    monkeypatch.setattr(laundry_pbr_release,"RELEASE",release)
    parent=object()
    monkeypatch.setattr(rover_optics_web,"current_rover_session",lambda jobs:parent)
    monkeypatch.setattr(rover_optics_web,"current_rover_available",lambda sha:True)
    assert laundry_pbr_web.current_rover_session(None) is parent
    assert laundry_pbr_web.current_rover_available("scene")
    release.write_text("invalid")
    monkeypatch.setattr(laundry_pbr_release,"available",lambda sha:False)
    assert isinstance(laundry_pbr_web.current_rover_session(None),laundry_pbr_web.LivePBRLaundry)
    assert not laundry_pbr_web.current_rover_available("scene")


def test_current_worker_verifies_release_and_selects_current_entry(monkeypatch):
    checks,calls=[],[]
    monkeypatch.setattr(laundry_pbr_release,"verify",lambda:checks.append(True))
    monkeypatch.setattr(laundry_pbr_web,"native_room_runner",lambda checkout,name:name)
    live=laundry_pbr_web.LivePBRLaundry(SimpleNamespace(checkout="checkout"))
    monkeypatch.setattr(live,"_launch",lambda *args,**kwargs:calls.append((args,kwargs)))
    live.start(dict(seed=3101,layout="rover"))
    assert checks==[True]
    assert calls==[(("open-laundry-pbr.sh",3101,{"action":"frame"}),dict(extra_args=("--current",)))]
