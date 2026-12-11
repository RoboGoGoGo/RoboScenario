from types import SimpleNamespace

from roboscenario import rover_optics_release, rover_optics_web


def test_missing_optics_keeps_current_parent_but_invalid_installed_optics_never_downgrades(tmp_path,monkeypatch):
    release=tmp_path/"current.json"
    monkeypatch.setattr(rover_optics_release,"RELEASE",release)
    monkeypatch.setattr(rover_optics_web.laundry_rover_release,"available",lambda scene_sha256:True)
    assert rover_optics_web.current_rover_available("scene")
    assert type(rover_optics_web.current_rover_session(None)).__name__=="LiveLaundryRover"
    release.write_text("invalid")
    monkeypatch.setattr(rover_optics_release,"available",lambda scene_sha256:False)
    assert not rover_optics_web.current_rover_available("scene")
    assert type(rover_optics_web.current_rover_session(None)).__name__=="LiveOpticalLaundry"


def test_optical_launcher_requires_optical_gate_and_never_enables_candidate_in_current_mode(monkeypatch):
    checks,calls=[],[]
    monkeypatch.setattr(rover_optics_release,"verify",lambda:checks.append(True))
    monkeypatch.setattr(rover_optics_web,"native_room_runner",lambda checkout,name:name)
    live=rover_optics_web.LiveOpticalLaundry(SimpleNamespace(checkout="checkout"))
    monkeypatch.setattr(live,"_launch",lambda *args,**kwargs:calls.append((args,kwargs)))
    live.start(dict(seed=3101,layout="rover"))
    assert checks==[True]
    assert calls==[(("open-laundry-optics.sh",3101,{"action":"frame"}),dict(extra_args=()))]
