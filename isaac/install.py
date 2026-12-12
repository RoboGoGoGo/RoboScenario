"""Install NVIDIA's standalone Linux release on the user's home volume."""

import fcntl
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

# https://docs.isaacsim.omniverse.nvidia.com/6.0.1/installation/download.html
ARCHIVE = "isaac-sim-standalone-6.0.1-linux-x86_64.zip"
CHECKSUM = "65e2c2e83e2461ce0f33b0732d0ee4a3"
START = "isaac-sim.streaming.sh"


def verified(path):
    if not path.is_file():
        return False
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == CHECKSUM


def unpack(archive, destination):
    # Preserve executable bits and internal symlinks without requiring unzip.
    with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        root = Path(tmp)
        links = []
        size = sum(item.file_size for item in z.infolist())
        if shutil.disk_usage(root).free < size:
            raise ValueError(f"Need {size / 2**30:.1f} GiB to extract on {root.parent}")
        for item in z.infolist():
            path = root / item.filename
            if not path.resolve().is_relative_to(root):
                raise ValueError(f"Unexpected archive path {item.filename}")
            mode = item.external_attr >> 16
            if stat.S_ISLNK(mode):
                target = os.fsdecode(z.read(item))
                if os.path.isabs(target) or not (path.parent / target).resolve().is_relative_to(
                    root
                ):
                    raise ValueError(f"Unexpected link {item.filename}")
                links.append((path, target))
            else:
                extracted = Path(z.extract(item, root))
                if mode & 0o111 and not item.is_dir():
                    extracted.chmod(0o755)
        for path, target in links:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(target)
        if not os.access(root / START, os.X_OK):
            raise ValueError(f"Missing executable {START} in NVIDIA archive")
        root.rename(destination)


def install(destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with (destination.parent / ".install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.access(destination / START, os.X_OK):
            return
        if destination.exists():
            raise ValueError(f"Existing incomplete installation at {destination}. Left untouched.")
        archive = destination.parent / ARCHIVE
        if not verified(archive):
            print(f"Downloading Isaac Sim to {archive}", flush=True)
            subprocess.run(
                [
                    "curl",
                    "--fail",
                    "--location",
                    "--proto",
                    "=https",
                    "--retry",
                    "3",
                    "--continue-at",
                    "-",
                    "--output",
                    str(archive),
                    "https://downloads.isaacsim.nvidia.com/" + ARCHIVE,
                ],
                check=True,
            )
            if not verified(archive):
                raise ValueError(f"NVIDIA checksum mismatch. Move {archive} aside before retrying.")
        print(f"Extracting verified archive to {destination}", flush=True)
        unpack(archive, destination)
        archive.unlink()


if __name__ == "__main__":
    try:
        install(Path(sys.argv[1]).resolve())
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
