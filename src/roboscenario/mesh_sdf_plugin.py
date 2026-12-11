"""Load only the separately built mesh-SDF plugin for the current native ABI."""

import ctypes
import hashlib
import json
from pathlib import Path

_libraries = {}


def load_mesh_sdf_plugin():
    import mujoco

    version = mujoco.__version__
    if version in _libraries:
        return _libraries[version]
    if version not in ("3.3.1", "3.3.7"):
        raise ValueError("The exact mesh SDF needs its separately built supported MuJoCo runtime.")
    folder = (
        Path(__file__).resolve().parents[2]
        / "runs/sdf-plugin"
        / ("mujoco-" + version + "-exact-v1")
    )
    receipt = json.loads((folder / "build.json").read_text())
    path = folder / "libroboscenario_mesh_sdf.so"
    if (
        receipt["mujoco"] != version
        or hashlib.sha256(path.read_bytes()).hexdigest() != receipt["library_sha256"]
    ):
        raise ValueError("The isolated native SDF build identity changed.")
    library = ctypes.CDLL(str(path))
    library.roboscenario_register_mesh_sdf.restype = ctypes.c_int
    if library.roboscenario_register_mesh_sdf() < 0:
        raise ValueError("The isolated native SDF plugin could not register for this runtime.")
    _libraries[version] = library
    return library
