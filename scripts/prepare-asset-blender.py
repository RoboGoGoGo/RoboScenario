"""Install a pinned, isolated Blender for preserving source asset articulation.

This converter does not change any simulation environment or Python package.
The upstream archive and its published SHA256 receipt stay in runs.
"""

import hashlib
import json
import subprocess
import tarfile
import urllib.request
from pathlib import Path


def main():
    version = "4.5.9"
    name = f"blender-{version}-linux-x64"
    folder = Path(__file__).resolve().parents[1] / "runs/asset-blender"
    folder.mkdir(parents=True, exist_ok=True)
    base = "https://download.blender.org/release/Blender4.5/"
    checksum = folder / f"blender-{version}.sha256"
    if not checksum.exists():
        urllib.request.urlretrieve(base + checksum.name, checksum)
    expected = next(
        line.split()[0]
        for line in checksum.read_text().splitlines()
        if line.split()[-1].lstrip("*") == name + ".tar.xz"
    )
    archive = folder / (name + ".tar.xz")
    if not archive.exists():
        partial = archive.with_suffix(".partial")
        urllib.request.urlretrieve(base + archive.name, partial)
        partial.replace(archive)
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != expected:
        raise ValueError("Blender archive checksum differs from the upstream receipt.")
    executable = folder / name / "blender"
    if not executable.exists():
        with tarfile.open(archive) as package:
            package.extractall(folder, filter="data")
    dependencies = folder / "debs"
    dependencies.mkdir(exist_ok=True)
    libraries = folder / "libraries"
    # Headless Blender still links these display libraries on a minimal host.
    # Extract Debian packages locally; do not alter the host or simulator envs.
    if not any(dependencies.glob("*.deb")):
        subprocess.run(
            ["apt-get", "download", "libsm6", "libice6", "libxfixes3", "libxi6"],
            cwd=dependencies,
            check=True,
        )
    packages = {}
    for package in dependencies.glob("*.deb"):
        subprocess.run(["dpkg-deb", "-x", str(package), str(libraries)], check=True)
        packages[package.name] = hashlib.sha256(package.read_bytes()).hexdigest()
    (folder / "manifest.json").write_text(
        json.dumps(
            dict(
                version=version,
                source=base + archive.name,
                sha256=digest,
                library_packages=packages,
            ),
            indent=2,
        )
        + "\n"
    )
    print(executable, flush=True)


if __name__ == "__main__":
    main()
