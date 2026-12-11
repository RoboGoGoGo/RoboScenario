import json

import pytest

from roboscenario import rover_optics_release as gate


@pytest.fixture
def candidate(tmp_path,monkeypatch):
    monkeypatch.setattr(gate,"ROOT",tmp_path)
    monkeypatch.setattr(gate,"RELEASE",tmp_path/"current.json")
    parent=tmp_path/"parent.json"
    parent.write_text("parent")
    monkeypatch.setattr(gate.parent,"RELEASE",parent)
    monkeypatch.setattr(gate.parent,"verify",lambda scene_sha256=None:dict(scene_sha256="scene",native_model_sha256="parent-model"))
    for name in gate.SOURCES:
        path=tmp_path/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(name)
    hashes=gate.implementation_hashes()
    common=dict(passed=True,native_model_sha256="optical-model",scene_sha256="scene",recording=False,generated_episodes=0)
    native=dict(
        common,source_sha256={"rover_optics.py":hashes[gate.SOURCES[0]]},
        parent_native_model_sha256="parent-model",physical_fields_bit_exact=True,
        complete_integration_state_preserved=True,matched_trajectory_bit_exact=True,
        matched_native_trajectory_steps=250,installed_view_fields_consistent=True,
        native_cartesian_command_accepted=True,corrected=dict(
            clear=True,native_near_clip_m=.005,native_far_clip_m=30,
            finger_workspace_visible=True,finger_workspace_rays=[dict(visible=True)]*27,
        ),
    )
    views=dict(common,implementation_sha256=hashes,native_frustum_near_m=.005,executing_solver_caches_unchanged=True,cameras_are_native_robot_mounts=True,corrected_optics=True)
    browser=dict(common,implementation_sha256=hashes,corrected_optics=True,native_control_cycle_completed=True,manual_robot_mode_exclusion=True)
    evidence={}
    for name,value in (("native",native),("views",views),("browser",browser)):
        path=tmp_path/(name+".json")
        path.write_text(json.dumps(value))
        evidence[name]=dict(path=path.name,sha256=gate.parent.digest(path))
    release=dict(
        schema="roboscenario-laundry-optics-release-v1",native_backend="mujoco-4.1.0",
        implementation_sha256=hashes,parent_release_sha256=gate.parent.digest(parent),
        parent_native_model_sha256="parent-model",native_model_sha256="optical-model",scene_sha256="scene",
        recording=False,generated_episodes=0,robot_grasp_qualified=False,hardware_camera_calibrated=False,
        evidence=evidence,
    )
    gate.RELEASE.write_text(json.dumps(release))
    return tmp_path,release


def test_source_and_parent_drift_disable_optical_entry(candidate):
    root,_=candidate
    assert gate.available("scene")
    (root/gate.SOURCES[0]).write_text("changed")
    assert not gate.available("scene")


@pytest.mark.parametrize("name,field,value",[
    ("native","physical_fields_bit_exact",False),
    ("native","matched_trajectory_bit_exact",False),
    ("native","corrected",dict(clear=True,native_near_clip_m=.108,native_far_clip_m=30)),
    ("native","corrected",dict(clear=True,native_near_clip_m=.005,native_far_clip_m=30,finger_workspace_visible=True,finger_workspace_rays=[])),
    ("native","corrected",dict(clear=True,native_near_clip_m=.005,native_far_clip_m=30,finger_workspace_visible=True,finger_workspace_rays=[dict(visible=False)]*27)),
    ("views","native_frustum_near_m",.108),
    ("views","executing_solver_caches_unchanged",False),
    ("browser","corrected_optics",False),
    ("browser","manual_robot_mode_exclusion",False),
    ("browser","native_model_sha256","parent-model"),
])
def test_rehashed_invalid_optical_evidence_still_fails(candidate,name,field,value):
    root,release=candidate
    path=root/(name+".json")
    receipt=json.loads(path.read_text())
    receipt[field]=value
    path.write_text(json.dumps(receipt))
    release["evidence"][name]["sha256"]=gate.parent.digest(path)
    gate.RELEASE.write_text(json.dumps(release))
    assert not gate.available("scene")
