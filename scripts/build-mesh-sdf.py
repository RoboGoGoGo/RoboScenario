"""Build the isolated configurable native mesh SDF against this Python's MuJoCo.

Pinned dependency sources live under runs/sdf-plugin, with archive receipts.
The native simulator wheel and its built-in plugins are never overwritten.
"""

import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path

import mujoco


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("runs/sdf-plugin"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if mujoco.__version__ not in ("3.3.1", "3.3.7"):
        raise ValueError("Build only against an explicitly supported isolated MuJoCo runtime.")
    root = args.root.resolve()
    dependencies = json.loads((root / "sources.json").read_text())
    folders = {}
    for dependency in dependencies:
        filename = dependency["name"] + "-" + dependency["revision"]
        if sha256(root / (filename + ".tar.gz")) != dependency["sha256"]:
            raise ValueError("Native SDF dependency archive changed: " + filename)
        folders[dependency["name"]] = root / filename
    target = (args.output or root / ("mujoco-" + mujoco.__version__ + "-exact-v1")).resolve()
    target.mkdir(exist_ok=False)
    package = Path(mujoco.__file__).parent
    native = Path(__file__).with_name("native-mesh-sdf.cc").resolve()
    source = folders["sdflib"]
    includes = [
        package / "include",
        source / "include",
        source / "src",
        folders["glm"],
        folders["spdlog"] / "include",
        folders["cereal"] / "include",
        source / "libs/InteractiveComputerGraphics",
    ]
    sources = [
        native,
        *sorted(source.glob("src/*.cpp")),
        *sorted(source.glob("src/sdf/*.cpp")),
        *sorted(source.glob("src/utils/*.cpp")),
    ]
    source_hashes = {str(filename): sha256(filename) for filename in sources}
    started = time.monotonic()
    objects = []
    commands = []
    for index, filename in enumerate(sources):
        output = target / (str(index) + "-" + filename.stem + ".o")
        command = [
            "c++",
            "-std=c++17",
            "-O3",
            "-fPIC",
            *["-I" + str(path) for path in includes],
            "-c",
            str(filename),
            "-o",
            str(output),
        ]
        subprocess.run(command, check=True)
        if sha256(filename) != source_hashes[str(filename)]:
            raise ValueError("A native source changed while it was being compiled.")
        objects.append(output)
        commands.append(command)
        print(
            json.dumps(
                {
                    "stage": "compiled",
                    "source": filename.name,
                    "wall_seconds": time.monotonic() - started,
                }
            ),
            flush=True,
        )
    library = package / ("libmujoco.so." + mujoco.__version__)
    if any(sha256(filename) != source_hashes[str(filename)] for filename in sources):
        raise ValueError("Native sources changed during the build. Use a fresh output directory.")
    output = target / "libroboscenario_mesh_sdf.so"
    command = [
        "c++",
        "-shared",
        "-Wl,--no-undefined",
        *map(str, objects),
        str(library),
        "-Wl,-rpath," + str(package),
        "-o",
        str(output),
    ]
    subprocess.run(command, check=True)
    commands.append(command)
    receipt = dict(
        mujoco=mujoco.__version__,
        source_sha256=sha256(native),
        library_sha256=sha256(output),
        dependencies=dependencies,
        source_files_sha256={
            str(path.relative_to(root)) if path.is_relative_to(root) else str(path): sha256(path)
            for path in sources
        },
        commands=commands,
        wall_seconds=time.monotonic() - started,
        native_contact_qualified=False,
        recording=False,
    )
    (target / "build.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(
        json.dumps(
            {"stage": "built", "library": str(output), "wall_seconds": receipt["wall_seconds"]}
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
