from types import SimpleNamespace
from xml.etree.ElementTree import fromstring

import numpy as np
import pytest

from roboscenario.cookware_transfer_teacher import CookwareTransferTeacher
from roboscenario.kitchen import (
    SCHEMA,
    ColdStorage,
    GroupImport,
    GroupTransform,
    PrepStation,
    Room,
    RoomEnvelope,
    Suite,
    compile_suite,
    digest,
    fixture_overrides,
    import_groups,
    transform_groups,
    write_json,
)
from roboscenario.kitchen_affordances import project_target
from roboscenario.kitchen_breadboxes import breadbox_model, breadboxes
from roboscenario.kitchen_cookware import (
    PRESETS,
    WORKSHOP_MUGS,
    native_vessel_files,
    vessel_scene,
    workshop_series,
)
from roboscenario.kitchen_data import collect_training
from roboscenario.kitchen_navigation import (
    plan_base_poses,
    plan_route,
    planar_drive_command,
    screened_pose_transition,
)
from roboscenario.kitchen_pantry import package_scene, pantry_packages
from roboscenario.kitchen_serveware import serving_trays, tray_mesh
from roboscenario.kitchen_stages import StageTrace, verify_stages
from roboscenario.kitchen_tasks import (
    STATION_PANTRY_TASK,
    OrderedConditions,
    closed,
    storage_instruction,
)
from roboscenario.press_recovery import ClearanceMicrowaveTeacher, overhead_press_frame


def test_ordered_conditions_reject_wrong_order_and_require_both_at_finish():
    wrong = OrderedConditions()
    assert not wrong.evaluate(False, True)
    assert not wrong.evaluate(True, True)
    assert not wrong.first_confirmed
    correct = OrderedConditions()
    assert not correct.evaluate(True, False)
    assert correct.first_confirmed
    assert not correct.evaluate(False, True)
    assert correct.evaluate(True, True)


def test_measured_base_poses_pass_an_aisle_that_excludes_its_bounding_circle():
    floor = [[[0.,0.],[5.,2.]]]
    obstacles = [[[1.,0.],[4.,.64]], [[1.,1.28],[4.,2.]]]
    begin, finish = [.56,.96,0.], [4.49,.96,0.]
    assert plan_route(begin[:2],finish[:2],floor,obstacles,radius=.43) == []
    route = plan_base_poses(begin,finish,floor,obstacles,half=[.35,.24],offset=[-.10,0.])
    assert route
    assert np.linalg.norm(route[0][:2]-begin[:2]) <= .12
    assert np.linalg.norm(route[-1][:2]-finish[:2]) <= .12
    assert all(yaw == 0. for _,_,yaw in route)


def test_planar_drive_inverts_slide_and_controller_rotations():
    axes = np.array([[0.,-1.],[1.,0.]])
    turn = .82
    c,s = np.cos(turn),np.sin(turn)
    world = np.array([.34,-.27])
    measured = planar_drive_command(world,axes,turn)
    np.testing.assert_allclose(axes@np.array([[c,s],[-s,c]])@measured,world)
    with pytest.raises(ValueError,match="native XY frame"):
        planar_drive_command(world,[[1,1],[0,0]],turn)


def test_oriented_obstacle_does_not_block_the_empty_corner_of_its_aabb():
    floor = [[[0.,0.],[4.,4.]]]
    obstacle = [[1.5,1.5,.70,.12,np.pi/4]]
    aabb = [[[.92,.92],[2.08,2.08]]]
    start,finish = [1.13,1.96,0.],[1.30,2.15,.05]
    footprint = {"half":[.12,.10],"offset":[-.03,0.],"margin":0.}
    assert not screened_pose_transition(start,finish,floor,aabb,**footprint)
    assert screened_pose_transition(start,finish,floor,obstacle,**footprint)
    assert not screened_pose_transition(start,[1.5,1.5,0.],floor,obstacle,**footprint)
    assert plan_base_poses(start,finish,floor,obstacle,**footprint)


def test_original_breadboxes_have_a_native_hinge_without_an_actuator():
    assets = breadboxes()
    assert len({asset.name for asset in assets}) == 10
    for asset in assets:
        tree = fromstring(breadbox_model(asset, native=True))
        obj = tree.find("worldbody/body/body[@name='object']")
        assert obj.find("body[@name='lid']/joint[@name='lid_hinge']").get("axis") == "-1 0 0"
        assert obj.find("geom[@name='reg_bbox']").get("contype") == "0"
        assert tree.find("actuator") is None
        assert obj.find("body[@name='lid']/geom[@name='grip_bar_visual']").get("mass") == "0"
    room = {"name": "service", "layout": 11, "style": 25, "breadbox_preset": assets[0].name}
    assert Room.from_dict(room).to_dict()["breadbox_preset"] == assets[0].name
    with pytest.raises(ValueError, match="original breadbox preset"):
        Room.from_dict({**room, "breadbox_preset": "unregistered"})
    with pytest.raises(ValueError, match="does not include a test actuator"):
        breadbox_model(assets[0], bench=True, native=True)


def test_original_trays_have_distinct_manifold_render_meshes_and_valid_room_presets():
    from collections import Counter

    trays = serving_trays()
    assert len({tray_mesh(record) for record in trays}) == len(trays) == 12
    for tray in trays:
        edges = Counter()
        for line in tray_mesh(tray).decode().splitlines():
            if line.startswith("f "):
                a, b, c = map(int, line.split()[1:])
                edges.update(tuple(sorted(edge)) for edge in ((a, b), (b, c), (c, a)))
        assert set(edges.values()) == {2}
    room = {"name": "service", "layout": 11, "style": 25, "tray_preset": trays[0].name}
    assert Room.from_dict(room).to_dict()["tray_preset"] == trays[0].name
    with pytest.raises(ValueError, match="serving tray preset"):
        Room.from_dict({**room, "tray_preset": "unregistered-tray"})


def test_original_pantry_has_distinct_manifold_packages_with_an_independent_mass():
    from collections import Counter

    packages = pantry_packages()
    assert Counter(spec.shape for spec in packages.values()) == {"can": 8, "carton": 8}
    visual_designs = set()
    room = {"name":"pantry","layout":11,"style":25}
    for spec in packages.values():
        xml,meshes = package_scene(spec,native=True)
        visual_designs.add(tuple(meshes.values()))
        body = fromstring(xml).find("worldbody/body/body[@name='object']")
        assert float(body.find("geom[@name='package_contact']").get("mass")) == spec.mass
        assert body.find("geom[@name='reg_bbox']").get("contype") == "0"
        assert all(float(geom.get("mass"))==0 for geom in body.findall("geom[@type='mesh']"))
        for mesh in meshes.values():
            edges = Counter()
            for line in mesh.decode().splitlines():
                if line.startswith("f "):
                    a,b,c = map(int,line.split()[1:])
                    edges.update(tuple(sorted(edge)) for edge in ((a,b),(b,c),(c,a)))
            assert set(edges.values()) == {2}
        case = Room.from_dict({**room,"pantry_preset":spec.name})
        assert case.to_dict()["pantry_preset"] == spec.name
        assert case.authored_geometry_key() == Room.from_dict(room).authored_geometry_key()
    assert len(visual_designs) == len(packages)
    with pytest.raises(ValueError,match="pantry package preset"):
        Room.from_dict({**room,"pantry_preset":"not_returned_by_registry"})


def test_pantry_object_holdout_prevents_using_the_same_asset_in_both_splits():
    suite = Suite.from_dict({"schema":SCHEMA,"tasks":[STATION_PANTRY_TASK],"seeds":[1],
        "holdout_objects":True,"training_rooms":[{"name":"train","layout":11,"style":1,"pantry_preset":"peas_can"}],
        "evaluation_rooms":[{"name":"eval","layout":12,"style":2,"pantry_preset":"peas_can"}]})
    native = SimpleNamespace(tasks={STATION_PANTRY_TASK:(1200,object)})
    with pytest.raises(ValueError,match="pantry object holdout"):
        compile_suite(suite,native)


def test_cold_storage_compiles_to_native_articulated_fixture_and_reserves_its_group_name():
    record = {"name": "tower", "kind": "french_door", "position_m": [4.3, -1.0],
              "yaw_deg": -90, "size_m": [0.9, 0.8, 1.9]}
    module = ColdStorage.from_dict(record)
    blueprint = module.native_group()
    assert blueprint["fixtures"] == [
        {"name": "fridge", "type": "fridge_french_door", "pos": [0, 0, 0.95], "size": [0.9, 0.8, 1.9]}
    ]
    params = {"name": "service", "layout": 11, "style": 25, "cold_storage": [record]}
    assert Room.from_dict(params).to_dict()["cold_storage"] == [record]
    with pytest.raises(ValueError, match="distinct room-local names"):
        Room.from_dict({**params, "cold_storage": [record, record]})


def test_teacher_stages_are_compact_archive_bound_and_action_aligned():
    trace = StageTrace()
    for label in ["approach", "approach", "grasp", "carry", "carry"]:
        trace.append(label)
    fields = {"archive_sha256": "a" * 64, "task": "MoveTray", "steps": 5}
    payload = trace.receipt(**fields)
    segments = verify_stages(payload, **fields)
    assert [(part["first_action"], part["stop_action"]) for part in segments] == [(0, 2), (2, 3), (3, 5)]
    with pytest.raises(ValueError, match="match the recorded"):
        verify_stages({**payload, "archive_sha256": "b" * 64}, **fields)
    segments[1]["first_action"] = 3
    with pytest.raises(ValueError, match="ordered partition"):
        verify_stages(payload, **fields)


def test_microwave_shelf_is_a_fixed_native_mount_with_physical_support():
    station = PrepStation.from_dict({
        "name": "heat_bench", "position_m": [3.2, -0.51], "yaw_deg": 0,
        "size_m": [1.45, 0.99, 0.91], "worktop_m": 0.045, "appliance": "microwave",
        "microwave_size_m": [0.76, 0.54, 0.35], "microwave_shelf_gap_m": 0.43,
    })
    fixtures = {row["name"]: row for row in station.native_group()["fixtures"]}
    assert {"microwave_bracket_1", "microwave_bracket_2", "microwave_shelf"} <= fixtures.keys()
    assert fixtures["microwave"]["align_to"] == "microwave_shelf"
    assert "placement" not in fixtures["microwave"]
    assert PrepStation.from_dict(station.to_dict()) == station


def test_window_opening_replaces_solid_wall_and_keeps_its_supporting_sill():
    config = {"size_m": [6.0, 5.0, 2.9], "entry_width_m": 1.5,
              "windows": [{"side": "left", "center_from_corner_m": 2.5, "width_m": 1.5,
                           "height_m": 1.0, "sill_m": 1.1}]}
    envelope = RoomEnvelope.from_dict(config)
    native = envelope.native_layout()["room"]
    assert len(native["walls"]) == 18
    assert "wall_left" not in {wall["name"] for wall in native["walls"]}
    assert native["windows"][0]["attach_to"] == "wall_left_window_sill"
    assert native["windows"][0]["pos"] == [None, -2.5, 1.6]
    assert envelope.to_dict() == config
    record = {**config["windows"][0], "center_from_corner_m": 0.4}
    with pytest.raises(ValueError, match="solid wall"):
        RoomEnvelope.from_dict({**config, "windows": [record]})


def draft():
    return {
        "schema": "roboscenario-kitchen-suite-v1",
        "tasks": ["OpenDrawer", "ArrangeTea"],
        "seeds": [7, 19],
        "camera_size": 64,
        "training_rooms": [{"name": "island", "layout": 11, "style": 32}],
        "evaluation_rooms": [{"name": "galley", "layout": 13, "style": 35}],
    }


@pytest.mark.parametrize(
    "field,value", [("seeds", [1, 1]), ("seeds", [True]), ("camera_size", 0), ("tasks", ["../Bad"])]
)
def test_suite_refuses_ambiguous_or_invalid_inputs(field, value):
    with pytest.raises(ValueError):
        Suite.from_dict({**draft(), field: value})


def test_same_floor_plan_is_not_held_out_even_with_new_style():
    value = draft()
    value["evaluation_rooms"][0]["layout"] = 11
    with pytest.raises(ValueError, match="disjoint floor plans"):
        Suite.from_dict(value)


def test_base_routes_around_a_counter_without_crossing_its_swept_footprint():
    floor = [[[0, 0], [4, 3]]]
    obstacle = [[[1.55, 0.65], [2.45, 2.35]]]
    route = plan_route([0.6, 1.5], [3.4, 1.5], floor, obstacle)
    assert len(route) > 2
    for a, b in zip(route[:-1], route[1:], strict=True):
        for p in np.linspace(a, b, 25):
            distance = np.maximum(np.maximum(np.array([1.55, 0.65]) - p, p - [2.45, 2.35]), 0)
            assert np.linalg.norm(distance) > 0.21
    assert plan_route([0.6, 1.5], [3.4, 1.5], floor, [[[1.5, 0], [2.5, 3]]]) == []


@pytest.mark.parametrize("yaw_deg", [0, 43, 90, 180, 271])
def test_inclined_microwave_approach_is_above_and_in_front_of_button(yaw_deg):
    yaw = np.deg2rad(yaw_deg)
    front = np.array([np.sin(yaw), -np.cos(yaw), 0.])
    lateral = np.array([np.cos(yaw), np.sin(yaw), 0.])
    for pitch, roll in ClearanceMicrowaveTeacher.poses:
        frame = overhead_press_frame(front, lateral, pitch, roll)
        np.testing.assert_allclose(frame.T @ frame, np.eye(3), atol=1e-12)
        assert np.linalg.det(frame) == pytest.approx(1)
        approach = -0.185 * frame[:, 2]
        assert approach @ front > 0.13
        assert approach[2] > 0.045


@pytest.mark.parametrize("side", [-1, 1])
def test_mug_source_recovery_keeps_base_on_its_current_aisle_side(side):
    counter = SimpleNamespace(get_ext_sites=lambda **_kwargs: (
        np.array([0., -0.35, 0.]), np.array([2., -0.35, 0.]),
        np.array([0., 0.35, 0.]), np.array([0., -0.35, 0.9]),
    ))
    teacher = SimpleNamespace(env=SimpleNamespace(source_counter=counter))
    origin = np.array([1.0, side * 0.67, 0.7])
    handle = np.array([1.1, side * 0.27, 0.97])
    goal = CookwareTransferTeacher.source_stance(teacher, origin, handle)
    assert 0.51 <= side * goal[1] < 0.67
    assert np.linalg.norm(goal - origin[:2]) <= 0.22
    assert abs(goal[0] - handle[0]) == pytest.approx(0.09)


def test_original_envelope_floor_spans_the_room_and_cannot_cross_splits():
    envelope = RoomEnvelope.from_dict({"size_m": [4.8, 4.6, 2.8], "entry_width_m": 1.45})
    assert envelope.native_layout()["room"]["floor"][0]["size"] == [2.4, 2.3, 0.02]
    assert len(envelope.native_layout()["room"]["walls"]) == 12
    value = draft()
    for split in ("training_rooms", "evaluation_rooms"):
        value[split][0]["authored_envelope"] = envelope.to_dict()
    with pytest.raises(ValueError, match="Original room geometry"):
        Suite.from_dict(value)
    value["evaluation_rooms"][0]["authored_envelope"]["size_m"][0] = 5.0
    assert Suite.from_dict(value).evaluation[0].envelope.size_m[0] == 5.0


def test_furnished_station_builds_real_fixture_cutout_and_cabinet_modules():
    wet = PrepStation.from_dict({
        "name": "wash_bench", "position_m": [0.35, -1.75], "yaw_deg": 90,
        "size_m": [1.45, 0.72, 0.91], "worktop_m": 0.045,
        "appliance": "sink", "wall_cabinets": 2,
    })
    rows = wet.native_group()["fixtures"]
    assert rows[0] == {"name": "sink", "type": "sink"}
    assert rows[1]["interior_obj"] == "sink"
    assert [row["type"] for row in rows[-2:]] == ["hinge_cabinet", "hinge_cabinet"]
    heat = PrepStation.from_dict({**wet.to_dict(), "appliance": "microwave"})
    assert heat.native_group()["fixtures"][1]["placement"]["fixture"] == "worktop_wash_bench"
    assert "interior_obj" not in heat.native_group()["fixtures"][0]
    with pytest.raises(ValueError, match="sufficient worktop"):
        PrepStation.from_dict({**wet.to_dict(), "size_m": [0.8, 0.72, 0.91], "wall_cabinets": 0})


def test_workshop_vessel_geometry_and_room_identity_are_deterministic():
    series = list(workshop_series())
    assert series == list(workshop_series())
    assert len({spec.name for spec in series}) == len(series) == 60
    assert len({(s.foot_radius_m, s.rim_radius_m, s.height_m) for s in series}) == 60
    assert len(WORKSHOP_MUGS) == 22
    suite = draft()
    source = suite["training_rooms"][0]
    suite["training_rooms"] = [
        {**source, "mug_preset": "mug_workshop_01"},
        {**source, "name": "island-variant", "mug_preset": "mug_workshop_02"},
    ]
    assert len(Suite.from_dict(suite).training) == 2
    suite["training_rooms"][1]["mug_preset"] = "bowl_workshop_01"
    with pytest.raises(ValueError, match="mug"):
        Suite.from_dict(suite)


def test_combined_locked_suites_refuse_cross_campaign_floor_plan_leaks(tmp_path):
    roots = []
    for index, (training, evaluation) in enumerate(((11, 12), (13, 11))):
        root = tmp_path / str(index)
        root.mkdir()
        plan = {
            "schema": "roboscenario-kitchen-plan-v1",
            "groups": [],
            "suite": {"training_rooms": [{"layout": training}],
                      "evaluation_rooms": [{"layout": evaluation}]},
        }
        write_json(root / "plan.json", plan)
        write_json(root / "summary.json", {"plan_sha256": digest(plan)})
        roots.append(root)
    with pytest.raises(ValueError, match="one frozen suite"):
        collect_training(roots)
    with pytest.raises(ValueError, match=r"cross suite training and evaluation splits: \[11\]"):
        collect_training(roots, combine_locked_suites=True)


def test_fixture_edits_do_not_mutate_source_or_discard_native_placement_fields():
    room = Room.from_dict(
        {
            "name": "galley",
            "layout": 12,
            "style": 21,
            "fixture_edits": [{"fixture": "mixer", "placement_xy": [0.2, None]}],
        }
    )
    original = {
        "prep": {
            "fixtures": [
                {
                    "name": "mixer",
                    "placement": {"fixture": "counter", "pos": [0.0, 0.0], "size": [1, 1]},
                }
            ]
        }
    }
    result = fixture_overrides(room, original)
    assert result == {
        "mixer": {"placement": {"fixture": "counter", "pos": [0.2, None], "size": [1, 1]}}
    }
    assert original["prep"]["fixtures"][0]["placement"]["pos"] == [0.0, 0.0]


def test_missing_and_ambiguous_fixture_names_are_rejected():
    room = Room.from_dict(
        {
            "name": "island",
            "layout": 14,
            "style": 21,
            "fixture_edits": [{"fixture": "mixer", "position_m": [0, 0, 1]}],
        }
    )
    with pytest.raises(ValueError, match="matched 0"):
        fixture_overrides(room, {})
    with pytest.raises(ValueError, match="matched 2"):
        fixture_overrides(room, {"front": {"props": [{"name": "mixer"}, {"name": "mixer"}]}})


def test_plan_pins_native_horizons_and_discloses_exclusions(tmp_path):
    registry_file = tmp_path / "native.py"
    registry_file.write_text("native source")
    native = SimpleNamespace(
        tasks={"OpenDrawer": (750, None), "ArrangeTea": (2250, None)},
        registry=SimpleNamespace(__file__=registry_file),
        version="1.0.1",
        resolve_room=lambda r: {"layout_sha256": r.name, "overrides": {}},
        supports=lambda t, r: not (t == "OpenDrawer" and r.name == "side"),
    )
    value = draft()
    value["training_rooms"].append({"name": "side", "layout": 22, "style": 32})
    suite = Suite.from_dict(value)
    plan = compile_suite(suite, native)
    assert plan == compile_suite(Suite.from_dict(suite.to_dict()), native)
    assert plan["episodes"] == 10
    assert len(plan["excluded"]) == 1
    assert plan["groups"][0]["config"]["max_steps"] == 750
    assert plan["groups"][0]["config"]["kwargs"]["layout_and_style_ids"] == [[11, 32]]
    assert plan["groups"][0]["config"]["kwargs"]["state_mode"] == "proprio"


def test_camera_optics_are_pinned_only_for_enabled_external_views(tmp_path):
    registry_file = tmp_path / "native.py"
    registry_file.write_text("native source")
    native = SimpleNamespace(
        tasks={"OpenDrawer": (750, None), "ArrangeTea": (2250, None)},
        registry=SimpleNamespace(__file__=registry_file),
        version="1.0.1",
        resolve_room=lambda r: {"layout_sha256": r.name, "overrides": {}},
        supports=lambda t, r: True,
    )
    value = {**draft(), "sensor_profiles": ["three-rgb", "wrist-rgb"],
             "external_camera_fov_deg": 75, "cotraining_cameras": True}
    plan = compile_suite(Suite.from_dict(value), native)
    for group in plan["groups"]:
        kwargs = group["config"]["kwargs"]
        assert kwargs["use_cotraining_cameras"] is True
        if group["sensor_profile"] == "three-rgb":
            assert kwargs["camera_vertical_fov_deg"] == {
                "robot0_agentview_left": 75.0, "robot0_agentview_right": 75.0,
            }
        else:
            assert "camera_vertical_fov_deg" not in kwargs
    with pytest.raises(ValueError, match="field of view"):
        Suite.from_dict({**value, "external_camera_fov_deg": True})


def test_invalid_edit_combinations_and_implicit_placement_are_refused():
    base = {"name": "galley", "layout": 12, "style": 21}
    with pytest.raises(ValueError, match="exactly one"):
        Room.from_dict(
            {
                **base,
                "fixture_edits": [
                    {"fixture": "mixer", "position_m": [0, 0, 1], "placement_xy": [0, 0]}
                ],
            }
        )
    room = Room.from_dict(
        {**base, "fixture_edits": [{"fixture": "mixer", "position_m": [0, 0, 1]}]}
    )
    with pytest.raises(ValueError, match="absolute pose"):
        fixture_overrides(room, {"main": {"props": [{"name": "mixer", "placement": {}}]}})


def test_task_does_not_treat_missing_or_partially_open_doors_as_closed():
    assert closed({"left": 0.02, "right": 0.03})
    assert not closed({"left": 0.02, "right": 0.1})
    assert not closed({})
    assert not closed({"door": float("nan")})


def test_furniture_transform_changes_the_group_frame_without_rewriting_internal_refs():
    source = {"island": {"group_origin": [0, 0], "group_pos": [1, 2], "group_z_rot": 0,
                         "fixtures": [{"name": "prep", "align_to": "range"}]}}
    edit = GroupTransform.from_dict({"group": "island", "translation_m": [-0.2, 1], "yaw_deg": 90})
    changed = transform_groups(source, (edit,))
    assert changed["island"]["group_pos"] == [0.8, 3]
    assert changed["island"]["group_z_rot"] == pytest.approx(1.5707963267948966)
    assert changed["island"]["fixtures"] == source["island"]["fixtures"]
    assert source["island"]["group_pos"] == [1, 2]
    with pytest.raises(ValueError, match="native transform frame"):
        transform_groups({"island": {}}, (edit,))


def test_donor_graft_is_namespaced_and_does_not_mutate_the_source():
    spec = GroupImport.from_dict({"source_layout": 11, "source_group": "dining", "name": "niche",
                                 "position_m": [2, -3], "yaw_deg": 90})
    source = {(11, "dining"): {"group_pos": [0, 0], "group_origin": [0, 0],
                               "fixtures": [{"name": "dining", "type": "counter"}]}}
    base = {"room": {}}
    result = import_groups(base, (spec,), source)
    assert set(result) == {"room", "niche"}
    assert result["niche"]["group_pos"] == [2, -3]
    assert result["niche"]["fixtures"] == source[11, "dining"]["fixtures"]
    assert source[11, "dining"]["group_pos"] == [0, 0]
    with pytest.raises(ValueError, match="already exists"):
        import_groups(result, (spec,), source)
    with pytest.raises(ValueError, match="furniture block"):
        import_groups(base, (spec,), {(11, "dining"): {"fixtures": [{"type": "wall"}]}})


def test_robot_binding_changes_cameras_without_changing_task_identity(tmp_path):
    registry_file = tmp_path / "native.py"
    registry_file.write_text("native source")
    native = SimpleNamespace(
        tasks={"OpenDrawer": (750, None), "ArrangeTea": (2250, None)},
        registry=SimpleNamespace(__file__=registry_file),
        version="1.0.1",
        resolve_room=lambda room: {"overrides": {}},
        supports=lambda task, room: True,
    )
    plan = compile_suite(Suite.from_dict({**draft(), "robots": ["PandaOmron", "GR1FloatingBody"]}), native)
    panda, gr1 = plan["groups"][:2]
    assert panda["id"] != gr1["id"] and panda["config"]["task"] == gr1["config"]["task"]
    assert panda["config"]["cameras"][-1] == "robot0_eye_in_hand"
    assert gr1["config"]["cameras"][-1] == "robot0_eye_in_right_hand"


def test_storage_programs_distinguish_open_store_and_retrieve():
    assert storage_instruction("spoon", "drawer", fetch=False, start_closed=False).startswith("Put")
    assert storage_instruction("spoon", "drawer", fetch=False, start_closed=True).startswith("Open")
    assert "put it on the counter" in storage_instruction("spoon", "drawer", fetch=True, start_closed=False)


def test_parametric_station_and_sensor_schema_roundtrip():
    value = draft()
    station = {"name": "mix", "position_m": [1, -3], "yaw_deg": 90, "size_m": [1.6, 0.6, 0.94],
               "worktop_m": 0.05, "drawer_width_m": 0.5}
    value["training_rooms"][0]["prep_stations"] = [station]
    value["sensor_profiles"] = ["wrist-rgb", "proprio"]
    suite = Suite.from_dict(value)
    assert Suite.from_dict(suite.to_dict()) == suite
    fixtures = suite.training[0].stations[0].native_group()["fixtures"]
    assert fixtures[0]["size"] == [1.1, 0.6, 0.94]
    assert fixtures[1]["levels"] == ["drawer", "drawer", "drawer"]
    with pytest.raises(ValueError, match="worktop"):
        PrepStation.from_dict({**station, "drawer_width_m": 0.8, "size_m": [1.0, 0.6, 0.9]})


def test_contact_projection_respects_top_left_rgb_and_clip_plane():
    center = np.zeros(3)
    rotation = np.eye(3)
    target = project_target(np.array([0.25, 0.5, -1.0]), center, rotation, 90, (100, 200))
    assert target["uv_px"] == pytest.approx([112.5, 25.0])
    assert target["depth_m"] == pytest.approx(1.0)
    assert target["in_frame"] is True
    hidden = project_target(np.array([0., 0., 0.1]), center, rotation, 90, (100, 200))
    assert not hidden["in_frame"] and hidden["uv_px"] is None


def test_suite_switches_object_pool_only_in_evaluation(tmp_path):
    registry_file = tmp_path / "native.py"
    registry_file.write_text("native source")
    native = SimpleNamespace(
        tasks={"OpenDrawer": (750, None), "ArrangeTea": (2250, None)},
        registry=SimpleNamespace(__file__=registry_file), version="1.0.1",
        resolve_room=lambda room: {"overrides": {}}, supports=lambda task, room: True,
    )
    spec = Suite.from_dict({**draft(), "holdout_objects": True, "randomize_cameras": True})
    for row in compile_suite(spec, native)["groups"]:
        assert row["config"]["kwargs"]["randomize_cameras"] is True
        assert row["config"]["kwargs"]["obj_instance_split"] == (
            "pretrain" if row["split"] == "training" else "target"
        )
    with pytest.raises(ValueError, match="booleans"):
        Suite.from_dict({**draft(), "holdout_objects": "yes"})


def test_native_cookware_separates_visual_shape_collision_and_placement_metadata():
    mug = PRESETS[0]
    files = native_vessel_files(mug)
    xml = fromstring(files["model.xml"])
    subtree = xml.find("worldbody/body/body[@name='object']")
    assert subtree is not None and subtree.find("freejoint") is None
    visuals = [node for node in subtree.findall("geom") if node.attrib["group"] == "1"]
    assert visuals and all(node.attrib["contype"] == "0" for node in visuals)
    assert len(subtree.findall("geom[@type='box']")) >= 24
    assert subtree.find("geom[@name='reg_bbox']").attrib["mass"] == "0"
    assert files["vessel.obj"] == vessel_scene(mug)[1]["vessel.obj"]
    assert 250 < mug.capacity_ml < 420
