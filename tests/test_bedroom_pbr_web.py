from types import SimpleNamespace

from roboscenario import bedroom_pbr_release, bedroom_pbr_web, material_rover_release


def test_current_detailed_bedroom_fails_closed_without_downgrading(tmp_path, monkeypatch):
    release = tmp_path/"current.json"
    monkeypatch.setattr(bedroom_pbr_release,"RELEASE",release)
    parent = object()
    monkeypatch.setattr(bedroom_pbr_web,"LiveMaterialRover",lambda jobs:parent)
    monkeypatch.setattr(material_rover_release,"available",lambda sha:True)
    assert bedroom_pbr_web.current_rover_session(None) is parent
    assert bedroom_pbr_web.current_rover_available("scene")
    release.write_text("invalid")
    monkeypatch.setattr(bedroom_pbr_release,"available",lambda sha:False)
    assert isinstance(bedroom_pbr_web.current_rover_session(None),bedroom_pbr_web.LivePBRBedroom)
    assert not bedroom_pbr_web.current_rover_available("scene")


def test_current_bedroom_worker_requires_gate_and_current_entry(monkeypatch):
    checks,calls = [],[]
    monkeypatch.setattr(bedroom_pbr_release,"verify",lambda:checks.append(True))
    monkeypatch.setattr(bedroom_pbr_web,"native_room_runner",lambda checkout,name:name)
    live = bedroom_pbr_web.LivePBRBedroom(SimpleNamespace(checkout="checkout"))
    monkeypatch.setattr(live,"_launch",lambda *args,**kwargs:calls.append((args,kwargs)))
    live.start(dict(seed=5101,layout="rover-cad-dresser"))
    assert checks == [True]
    assert calls == [(("open-bedroom-pbr.sh",5101,{"action":"frame"}),dict(extra_args=("--current",)))]
