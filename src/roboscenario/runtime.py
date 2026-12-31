"""Check the pickup stack against the same requirements that install it."""

import json
import re
import subprocess
import tomllib
from importlib import metadata
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urlparse

from . import __version__

PACKAGES = ("roboassets", "robophysics", "robographics")
ROOT = Path(__file__).resolve().parents[2]
CHECKOUT = (ROOT / "src/roboscenario").resolve() == Path(__file__).resolve().parent


def _requirements():
    if CHECKOUT:
        project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
        return project["dependencies"] + project["optional-dependencies"]["asset-camera"]
    return metadata.requires("roboscenario") or []


def pins(requirements):
    result = {}
    for req in requirements:
        name = re.split(r"[\s\[<>=@;]", req)[0].lower()
        if name not in PACKAGES:
            continue
        match = re.search(
            rf"@\s*git\+https://github.com/RoboGoGoGo/{name}\.git@([a-f0-9]{{40}})\s*(?:;|$)",
            req,
            re.I,
        )
        if not match or result.setdefault(name, match[1]) != match[1]:
            raise ValueError(f"Expected one exact Git revision for {name}")
    if missing := set(PACKAGES) - result.keys():
        raise ValueError(f"Missing pickup dependency pins for {sorted(missing)}")
    return result


def kitchen_revision(root, pinned):
    """Prefer a committed upgrade from the adjacent RoboAssets checkout."""
    assets = root.parent / "roboassets"
    if not (assets / ".git").exists():
        return pinned
    # Only follow forward revisions, never an older checkout or unrelated history.
    # Resolve HEAD once so the cache key and the archive refer to the same tree.
    git = ["git", "-C", str(assets)]
    head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    if head == pinned:
        return pinned
    ancestry = subprocess.run(
        [*git, "merge-base", "--is-ancestor", pinned, head],
        stderr=subprocess.DEVNULL,
    )
    return head if ancestry.returncode == 0 else pinned


def replay_path(source, checkout=ROOT if CHECKOUT else None):
    """Resolve gallery IDs consistently before and after choosing the replay environment."""
    if not re.fullmatch("[0-9a-f]{32}", str(source)):
        return Path(source).expanduser()
    workspace = (
        checkout / "runs/workspace" if checkout else Path.home() / ".local/share/roboscenario"
    )
    return workspace / "pickups/episodes" / source


def recorded_physics(meta):
    """Require both simulator packages before replaying an archived kitchen."""
    recorded = meta.get("runtime") or {}
    pins = {}
    for name in ("roboassets", "robophysics"):
        revision = (recorded.get(name) or {}).get("commit")
        if not isinstance(revision, str) or not re.fullmatch("[a-f0-9]{40}", revision):
            raise ValueError(f"Missing exact {name} recording revision")
        pins[name] = revision
    return pins


def package_commit(name, origin):
    """Read the direct URL provenance for a managed local or Git install."""
    url = urlparse(origin.get("url", ""))
    commit = origin.get("vcs_info", {}).get("commit_id")
    # scripts/launch.py exports git archive at this exact commit for local installs.
    if url.scheme == "file" and "archive_info" in origin:
        archive = re.fullmatch(rf"{name}-([a-f0-9]{{40}})\.tar\.gz", Path(url.path).name)
        commit = archive[1] if archive else None
    return commit


def _installed(name, expected):
    try:
        dist = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        raise ValueError(f"Missing {name}. Run ./roboscenario versions in the checkout.") from None
    spec = find_spec(name)
    if (
        not spec
        or not spec.origin
        or Path(spec.origin).resolve() != dist.locate_file(f"{name}/__init__.py").resolve()
    ):
        raise ValueError(f"{name} is shadowed. Check PYTHONPATH and PYTHON before collection.")
    commit = package_commit(name, json.loads(dist.read_text("direct_url.json") or "{}"))
    if commit != expected:
        raise ValueError(
            f"{name} requires {expected}, found {commit or 'unknown revision'}. "
            "Check PYTHON and run ./roboscenario versions with the managed environment."
        )
    return dict(version=dist.version, commit=commit)


def expected_revisions():
    """Resolve the local kitchen upgrade without importing a simulator."""
    expected = pins(_requirements())
    if CHECKOUT:
        expected["roboassets"] = kitchen_revision(ROOT, expected["roboassets"])
    return expected


def pickup_runtime(*, replay=None):
    """Use the current stack for recording and verify the original stack for physics replay."""
    expected = expected_revisions() if replay is None else recorded_physics(replay)
    packages = {name: _installed(name, rev) for name, rev in expected.items()}
    scenario = dict(version=__version__)
    if CHECKOUT and (ROOT / ".git").exists():

        def git(*args):
            return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()

        scenario.update(
            commit=git("rev-parse", "HEAD"),
            dirty=bool(
                git("status", "--porcelain", "--", "src", "pyproject.toml", "scripts/launch.py")
            ),
        )
    return dict(roboscenario=scenario, **packages)
