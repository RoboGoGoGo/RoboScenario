"""RoboScenario composite task definitions over native RoboCasa fixtures."""

from dataclasses import dataclass
from functools import cache
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

STATION_CLOSE_TASK = "RoboScenarioClosePrepStationDrawer"
STATION_OPEN_TASK = "RoboScenarioOpenPrepStationDrawer"
STATION_MUG_TASK = "RoboScenarioPlaceMugOnPrepStation"
STATION_TRAY_TASK = "RoboScenarioPlaceServingTrayOnPrepStation"
STATION_PANTRY_TASK = "RoboScenarioPlacePantryPackageOnPrepStation"
STATION_PANTRY_CLOSE_TASK = "RoboScenarioStagePantryAndShutPrepDrawer"
STATION_TRANSFER_CLOSE_TASK = "RoboScenarioPlaceMugAndShutPrepDrawer"
STATION_BREADBOX_TASK = "RoboScenarioOpenBreadbox"
STATION_DRAWER_MICROWAVE_TASK = "RoboScenarioShutDrawerAndStartMicrowave"
HORIZONS = {
    "RoboScenarioStoreToolAndShutDrawer": 1500,
    "RoboScenarioStoreObjectAndShutCabinet": 1800,
    "RoboScenarioOpenStoreAndShutDrawer": 1800,
    "RoboScenarioOpenStoreAndShutCabinet": 2200,
    "RoboScenarioFetchToolAndShutDrawer": 1500,
    "RoboScenarioFetchObjectAndShutCabinet": 1800,
    STATION_CLOSE_TASK: 450,
    STATION_OPEN_TASK: 650,
    STATION_MUG_TASK: 1200,
    STATION_TRAY_TASK: 1400,
    STATION_PANTRY_TASK: 1200,
    STATION_PANTRY_CLOSE_TASK: 2000,
    STATION_TRANSFER_CLOSE_TASK: 1850,
    STATION_BREADBOX_TASK: 750,
    STATION_DRAWER_MICROWAVE_TASK: 1650,
}


def closed(door_state, *, fraction=0.05):
    """Use the native normalized articulation, with a nonempty joint receipt."""
    return bool(door_state) and all(
        isfinite(value) and abs(value) <= fraction for value in door_state.values()
    )


@dataclass
class OrderedConditions:
    """Require observing the first condition while the second is still false."""

    first_confirmed: bool = False

    def evaluate(self, first, second):
        if first and not second:
            self.first_confirmed = True
        return bool(self.first_confirmed and first and second)


def storage_instruction(item, storage, *, fetch, start_closed):
    if fetch:
        return f"Take the {item} from the {storage}, put it on the counter, and close the {storage}."
    if start_closed:
        return f"Open the {storage}, put the {item} inside, and close the {storage}."
    return f"Put the {item} from the counter in the {storage} and close the {storage}."


class _StorageProgram:
    """Add a terminal closure constraint to a native placement task."""

    fetch = False
    start_closed = False

    @property
    def _storage(self):
        return getattr(self, self.fixture_role)

    def _setup_scene(self):
        super()._setup_scene()
        if self.start_closed:
            self._storage.close_door(self)

    def get_ep_meta(self):
        meta = super().get_ep_meta()
        meta["lang"] = storage_instruction(
            self.get_obj_lang(), self.storage_name, fetch=self.fetch, start_closed=self.start_closed
        )
        return meta

    def _check_success(self):
        return bool(super()._check_success() and closed(self._storage.get_door_state(self)))


@cache
def register_tasks():
    """Import lazily, then let the native environment metaclass register our tasks."""
    import numpy as np
    from robocasa.environments.kitchen.atomic.kitchen_drawer import CloseDrawer, OpenDrawer
    from robocasa.environments.kitchen.atomic.kitchen_pick_place import (
        PickPlace,
        PickPlaceCabinetToCounter,
        PickPlaceCounterToCabinet,
        PickPlaceCounterToDrawer,
        PickPlaceDrawerToCounter,
    )
    from robocasa.models.fixtures import Counter
    from robocasa.models.fixtures.fixture import FixtureType
    from robocasa.utils.object_utils import check_obj_fixture_contact, gripper_obj_far

    class DrawerProgram(_StorageProgram):
        fixture_role = "drawer"
        storage_name = "drawer"

    class CabinetProgram(_StorageProgram):
        fixture_role = "cab"
        storage_name = "cabinet"

        def __init__(self, **kwargs):
            super().__init__(cab_id=FixtureType.CABINET_WITH_DOOR, **kwargs)

    class RoboScenarioStoreToolAndShutDrawer(DrawerProgram, PickPlaceCounterToDrawer):
        pass

    class RoboScenarioStoreObjectAndShutCabinet(CabinetProgram, PickPlaceCounterToCabinet):
        pass

    class RoboScenarioOpenStoreAndShutDrawer(DrawerProgram, PickPlaceCounterToDrawer):
        start_closed = True

    class RoboScenarioOpenStoreAndShutCabinet(CabinetProgram, PickPlaceCounterToCabinet):
        start_closed = True

    class RoboScenarioFetchToolAndShutDrawer(DrawerProgram, PickPlaceDrawerToCounter):
        fetch = True

    class RoboScenarioFetchObjectAndShutCabinet(CabinetProgram, PickPlaceCabinetToCounter):
        fetch = True

    class RoboScenarioClosePrepStationDrawer(CloseDrawer):
        def __init__(self, *, drawer_id, **kwargs):
            super().__init__(drawer_id=drawer_id, **kwargs)

        def get_ep_meta(self):
            return {**super().get_ep_meta(), "lang": "Close the top drawer of the prep station."}

    class RoboScenarioOpenPrepStationDrawer(OpenDrawer):
        def __init__(self, *, drawer_id, **kwargs):
            super().__init__(drawer_id=drawer_id,**kwargs)

        def get_ep_meta(self):
            return {**super().get_ep_meta(),"lang":"Open the top drawer of the prep station."}

    class CounterTransfer(PickPlace):
        category = "mug"
        category_group = "cup"
        mass_density = 2250
        placement_region = (0.28, 0.25)

        def __init__(self, *, prep_counter_id, source_counter_id, asset_name, files, transfer_distractors=0, **kwargs):
            self._prep_counter_id = prep_counter_id
            self._source_counter_id = source_counter_id
            self._asset_name = asset_name
            if type(transfer_distractors) is not int or not 0 <= transfer_distractors <= 4:
                raise ValueError("Use zero to four physically sampled transfer distractors")
            self.transfer_distractors = transfer_distractors
            self._cookware_assets = TemporaryDirectory(prefix="roboscenario-native-cookware-")
            folder = Path(self._cookware_assets.name)
            try:
                for name, content in files.items():
                    (folder / name).write_bytes(content)
                self._asset_model = str(folder / "model.xml")
                self._object_group = f"roboscenario_{self._asset_name}"
                super().__init__(obj_groups=self._object_group, **kwargs)
            except BaseException:
                self._cookware_assets.cleanup()
                raise

        def close(self):
            try:
                super().close()
            finally:
                self._cookware_assets.cleanup()

        def _setup_kitchen_references(self):
            super()._setup_kitchen_references()
            self.prep_counter = self.register_fixture_ref("prep_counter", dict(id=self._prep_counter_id))
            counters = [fixture for fixture in self.fixtures.values()
                        if isinstance(fixture, Counter) and fixture is not self.prep_counter]
            if not counters:
                raise ValueError("The transfer task needs a counter distinct from the prep station")
            if self._source_counter_id is not None:
                expected = [fixture for fixture in counters if fixture.name == self._source_counter_id]
                if len(expected) != 1:
                    raise ValueError("The declared object source is not a distinct native worktop")
                start = expected[0]
            else:
                start = min(counters, key=lambda fixture: float(np.linalg.norm(
                    np.asarray(fixture.pos) - np.asarray(self.prep_counter.pos)
                )))
            self.source_counter = self.register_fixture_ref("source_counter", dict(id=start))
            self.init_robot_base_ref = self.source_counter

        def _get_obj_cfgs(self):
            objects = [{"name": "obj", "obj_groups": self._object_group, "graspable": True,
                        "placement": {"fixture": self.source_counter, "size": self.placement_region,
                                      "pos": (0.0, -0.75)}}]
            # The long ends stay away from the centered transfer object and destination.
            for i, category in enumerate(("canned_food", "cup", "bowl", "plate")[:self.transfer_distractors]):
                surface = self.source_counter if i % 2 == 0 else self.prep_counter
                objects.append({"name": f"distractor_{i + 1}", "obj_groups": (category,),
                                "placement": {"fixture": surface, "size": (0.30, 0.28),
                                              "pos": (-0.90 if i < 2 else 0.90, 0.40)}})
            return objects

        def sample_object(self, groups, *args, **kwargs):
            if groups not in (self._object_group, self._asset_model):
                return super().sample_object(groups, *args, **kwargs)
            return ({"mjcf_path": self._asset_model, "density": self.mass_density, "solref": (0.006, 1.0),
                     "solimp": (0.95, 0.995, 0.0007), "friction": (0.62, 0.006, 0.00012), "priority": 1},
                    {"groups_containing_sampled_obj": [self.category_group], "groups": groups, "cat": self.category,
                     "split": "roboscenario-authored", "mjcf_path": self._asset_model})

        def get_ep_meta(self):
            return {**super().get_ep_meta(), "lang": f"Move the {self._asset_name.replace('_', ' ')} onto the prep station."}

        def _check_success(self):
            return (check_obj_fixture_contact(self, "obj", self.prep_counter)
                    and not check_obj_fixture_contact(self, "obj", self.source_counter)
                    and gripper_obj_far(self))

    class RoboScenarioPlaceMugOnPrepStation(CounterTransfer):
        def __init__(self, *, prep_counter_id, source_counter_id=None, mug_preset="sage_mug", **kwargs):
            from .kitchen_cookware import WORKSHOP_MUGS, native_vessel_files

            if mug_preset not in WORKSHOP_MUGS:
                raise ValueError("Choose an original handled vessel record")
            self.mug_preset = mug_preset
            super().__init__(prep_counter_id=prep_counter_id, source_counter_id=source_counter_id,
                             asset_name=mug_preset, files=native_vessel_files(WORKSHOP_MUGS[mug_preset]), **kwargs)

    class RoboScenarioPlaceServingTrayOnPrepStation(CounterTransfer):
        category = "serving_tray"
        category_group = "tray"
        mass_density = 1600
        placement_region = (0.50, 0.42)

        def __init__(self, *, prep_counter_id, source_counter_id, tray_preset, **kwargs):
            from .kitchen_serveware import serving_trays, tray_model

            assets = {spec.name: spec for spec in serving_trays()}
            if tray_preset not in assets:
                raise ValueError("Choose an original serving tray record")
            self.tray_preset = tray_preset
            xml, meshes = tray_model(assets[tray_preset], native=True)
            super().__init__(prep_counter_id=prep_counter_id, source_counter_id=source_counter_id,
                             asset_name=tray_preset, files={"model.xml": xml.encode(), **meshes}, **kwargs)

    class RoboScenarioPlacePantryPackageOnPrepStation(CounterTransfer):
        category_group = "pantry_package"
        placement_region = (.28, .26)

        def __init__(self, *, prep_counter_id, source_counter_id, pantry_preset, pantry_printed=False, **kwargs):
            from .kitchen_pantry import package_scene, pantry_packages

            assets = pantry_packages()
            if pantry_preset not in assets:
                raise ValueError("Choose an original pantry package")
            self.package = assets[pantry_preset]
            self.category = "canned_food" if self.package.shape == "can" else "boxed_food"
            xml, meshes = package_scene(self.package, native=True, printed=pantry_printed)
            super().__init__(prep_counter_id=prep_counter_id, source_counter_id=source_counter_id,
                             asset_name=pantry_preset, files={"model.xml": xml.encode(), **meshes}, **kwargs)

    class RoboScenarioStagePantryAndShutPrepDrawer(RoboScenarioPlacePantryPackageOnPrepStation):
        def __init__(self, *, drawer_id, **kwargs):
            self._drawer_id = drawer_id
            self.order = OrderedConditions()
            super().__init__(**kwargs)

        def _setup_kitchen_references(self):
            super()._setup_kitchen_references()
            self.drawer = self.register_fixture_ref("drawer",dict(id=self._drawer_id))

        def _setup_scene(self):
            super()._setup_scene()
            self.order = OrderedConditions()
            self.drawer.open_door(self)

        @property
        def transfer_phase_completed(self):
            return self.order.first_confirmed

        def _check_success(self):
            return self.order.evaluate(super()._check_success(),closed(self.drawer.get_door_state(self)))

        def get_ep_meta(self):
            return {**super().get_ep_meta(),"lang":f"Move the {self.package.name.replace('_',' ')} onto the prep station, then close its top drawer."}

    class RoboScenarioPlaceMugAndShutPrepDrawer(RoboScenarioPlaceMugOnPrepStation):
        def __init__(self, *, drawer_id, **kwargs):
            self._drawer_id = drawer_id
            self.transfer_phase_completed = False
            super().__init__(**kwargs)

        def _setup_kitchen_references(self):
            super()._setup_kitchen_references()
            self.drawer = self.register_fixture_ref("drawer", dict(id=self._drawer_id))

        def _setup_scene(self):
            super()._setup_scene()
            self.transfer_phase_completed = False
            self.drawer.open_door(self)

        def get_ep_meta(self):
            return {**super().get_ep_meta(), "lang": "Put the mug on the prep station, then shut its top drawer."}

        def _check_success(self):
            supported_mug = super()._check_success()
            shut = closed(self.drawer.get_door_state(self))
            if supported_mug and not shut:
                self.transfer_phase_completed = True
            return bool(self.transfer_phase_completed and supported_mug and shut)

    class RoboScenarioOpenBreadbox(CounterTransfer):
        category = "breadbox"
        category_group = "breadbox"
        mass_density = 650
        placement_region = (.60, .48)

        def __init__(self, *, prep_counter_id, source_counter_id, breadbox_preset, **kwargs):
            from .kitchen_breadboxes import breadbox_model, breadboxes

            assets = {design.name: design for design in breadboxes()}
            if breadbox_preset not in assets:
                raise ValueError("Choose an original articulated breadbox design")
            self.breadbox = assets[breadbox_preset]
            xml = breadbox_model(self.breadbox, native=True)
            super().__init__(prep_counter_id=prep_counter_id, source_counter_id=source_counter_id,
                             asset_name=breadbox_preset, files={"model.xml": xml.encode()}, **kwargs)

        def _create_objects(self):
            super()._create_objects()
            obj = self.objects["obj"]
            lid_joint = "lid_hinge"
            joints = obj._joints
            if len(joints) != 2 or lid_joint not in joints:
                raise ValueError("The original breadbox requires a free root and one lid hinge")
            # RoboCasa resets joints[0] to a seven-element free pose.
            obj._joints = [j for j in joints if j != lid_joint] + [lid_joint]

        def get_ep_meta(self):
            return {**super().get_ep_meta(), "lang": "Open the breadbox lid and leave the box on the counter."}

        def _check_success(self):
            box = self.objects["obj"]
            lid = float(self.sim.data.get_joint_qpos(box.naming_prefix + "lid_hinge"))
            return bool(lid >= 1.54 and check_obj_fixture_contact(self, "obj", self.source_counter)
                        and gripper_obj_far(self))

    class RoboScenarioShutDrawerAndStartMicrowave(RoboScenarioClosePrepStationDrawer):
        def __init__(self, *, microwave_id, **kwargs):
            self._microwave_id = microwave_id
            self.order = OrderedConditions()
            super().__init__(**kwargs)

        def _setup_kitchen_references(self):
            super()._setup_kitchen_references()
            self.microwave = self.register_fixture_ref("microwave", dict(id=self._microwave_id))

        def _setup_scene(self):
            super()._setup_scene()
            self.microwave._turned_on = False
            self.order = OrderedConditions()

        def get_ep_meta(self):
            return {**super().get_ep_meta(), "lang": "Close the prep drawer, then start the microwave."}

        def _check_success(self):
            return self.order.evaluate(closed(self.drawer.get_door_state(self)),
                                       bool(self.microwave.get_state()["turned_on"]))

    return (
        RoboScenarioStoreToolAndShutDrawer,
        RoboScenarioStoreObjectAndShutCabinet,
        RoboScenarioOpenStoreAndShutDrawer,
        RoboScenarioOpenStoreAndShutCabinet,
        RoboScenarioFetchToolAndShutDrawer,
        RoboScenarioFetchObjectAndShutCabinet,
        RoboScenarioClosePrepStationDrawer,
        RoboScenarioOpenPrepStationDrawer,
        RoboScenarioPlaceMugOnPrepStation,
        RoboScenarioPlaceServingTrayOnPrepStation,
        RoboScenarioPlacePantryPackageOnPrepStation,
        RoboScenarioStagePantryAndShutPrepDrawer,
        RoboScenarioPlaceMugAndShutPrepDrawer,
        RoboScenarioOpenBreadbox,
        RoboScenarioShutDrawerAndStartMicrowave,
    )


def provide():
    """Native task provider for installed RoboGoGoGo runners."""
    return {task.__name__: task for task in register_tasks()}
