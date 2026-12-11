"""One current interactive room per type; historical recipes stay archived."""

from . import cad_room, furniture_room, storage_scene
from .scanned_room_detail import scanned_toy_profile_available


def current_room(room, layout=None, assets=None):
    """Migrate recognized old bookmarks without silently downgrading the room."""
    choices = {
        "living-room": (None, "original", "rover", storage_scene.LAYOUT),
        "bedroom": (None, "original", "rover", cad_room.LAYOUT),
    }
    if room not in choices or layout not in choices[room]:
        raise ValueError("Choose a supported room.")
    if assets not in (None, "authored", "scanned") or room == "bedroom" and assets == "scanned":
        raise ValueError("Choose a supported room asset profile.")
    if room == "living-room":
        if not scanned_toy_profile_available():
            raise ValueError("The current living-room scanned assets are unavailable.")
        storage_scene.validate_live_layout(room, storage_scene.LAYOUT)
        return storage_scene.LAYOUT, "scanned"
    furniture_room.validate_live_layout(room, cad_room.LAYOUT)
    from . import bedroom_current_materials

    if bedroom_current_materials.installed() and not bedroom_current_materials.available():
        raise ValueError("The current bedroom material qualification is unavailable.")
    return cad_room.LAYOUT, "authored"


def current_laundry(layout=None):
    if layout not in (None, "original", "rover"):
        raise ValueError("Choose a supported laundry room.")
    return "rover"
