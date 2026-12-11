"""Single current laundry rover selector, with exact optical release checks."""

from . import laundry_rover_release, rover_optics_release
from .kitchen_web import native_room_runner
from .laundry_model import SEEDS
from .laundry_rover_web import LiveLaundryRover


class LiveOpticalLaundry(LiveLaundryRover):
    log_name = "laundry-optics-view.log"

    def start(self,value):
        if (
            not isinstance(value,dict) or set(value)-{"seed","layout"}
            or type(value.get("seed")) is not int or value["seed"] not in SEEDS
            or value.get("layout","rover") != "rover"
        ):
            raise ValueError("Choose the current laundry and a listed seed")
        if self.qualified:
            try:
                rover_optics_release.verify()
            except (OSError,ValueError,TypeError,KeyError) as error:
                raise ValueError("The qualified current rover optics are unavailable") from error
        runner = native_room_runner(self.jobs.checkout,"open-laundry-optics.sh")
        if runner is None:
            raise ValueError("The native optical rover worker is unavailable")
        return self._launch(runner,value["seed"],{"action":"frame"},extra_args=() if self.qualified else ("--candidate",))


def current_rover_session(jobs):
    return LiveOpticalLaundry(jobs) if rover_optics_release.RELEASE.is_file() else LiveLaundryRover(jobs)


def current_rover_available(scene_sha256=None):
    if rover_optics_release.RELEASE.is_file():
        return rover_optics_release.available(scene_sha256)
    return laundry_rover_release.available(scene_sha256)
