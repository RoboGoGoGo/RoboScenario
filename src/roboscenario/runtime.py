"""Separate simulation runtime; opening the browser never installs a simulator."""

import hashlib
import importlib.metadata
import json
import platform
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse


def local_sources(checkout, cache):
    """Use public sibling package sources in a workspace; standalone uses public pins."""
    core = Path(checkout).parent / "robogogogo"
    sdk = core / "packages/robogogogo-sdk"
    if not all((path / "pyproject.toml").is_file() for path in (core, sdk)):
        return [], []
    overrides = Path(cache) / "local-packages.txt"
    overrides.write_text(f"robogogogo @ {core.as_uri()}\nrobogogogo-sdk @ {sdk.as_uri()}\n")
    return ["--overrides", str(overrides)], [core, sdk]


def source_signature(sources):
    """Local dependency copies must be refreshed when code or shared assets change."""
    digest = hashlib.sha256()
    for source in sources:
        digest.update(str(source).encode())
        digest.update((source / "pyproject.toml").read_bytes())
        for path in sorted((source / "src").rglob("*")):
            if (
                path.is_file()
                and "__pycache__" not in path.parts
                and "web" not in path.relative_to(source).parts
                and path.suffix in {".py", ".css", ".json", ".woff2", ".zip"}
            ):
                digest.update(str(path.relative_to(source)).encode())
                digest.update(path.read_bytes())
    return digest.hexdigest()


def refresh_sources(sources):
    flags = []
    for source in sources:
        name = "robogogogo-sdk" if source.name == "robogogogo-sdk" else "robogogogo"
        flags += ["--reinstall-package", name, "--refresh-package", name]
    return flags


def package_source(checkout, extra="sim"):
    if checkout:
        return str(checkout)
    direct = importlib.metadata.distribution("roboscenario").read_text("direct_url.json")
    if direct:
        value = json.loads(direct)
        parsed = urlparse(value["url"])
        if parsed.scheme == "file":
            path = Path(unquote(parsed.path))
            if path.exists():
                return str(path)
        vcs = value.get("vcs_info", {})
        if parsed.scheme == "https" and vcs.get("vcs") == "git":
            return f"roboscenario[{extra}] @ git+{value['url']}@{vcs['commit_id']}"
    raise ValueError(
        "Automatic simulator setup needs the source checkout or original wheel. "
        "Run ./roboscenario from the checkout, or install roboscenario[sim]."
    )


def ensure_simulator(workspace, *, checkout, run, provider="robosuite"):
    """run executes commands with the job's cancellable subprocess/log handling."""
    if provider == "maniskill" and (sys.platform != "linux" or platform.machine() != "x86_64"):
        raise ValueError(
            "The managed ManiSkill planning profile is qualified on Linux x86_64. "
            "Use a Linux workstation for these recipes, or choose a MuJoCo workcell."
        )
    # Explicitly installed extras can be used directly; inspect in a fresh process.
    probe = (
        "import robosuite,mujoco,numpy; assert robosuite.__version__=='1.5.2'; "
        "assert mujoco.__version__=='3.3.7'; assert numpy.__version__=='1.26.4'"
    )
    if provider == "maniskill":
        probe = "from importlib.metadata import version; " + "; ".join(
            f"assert version({name!r}) == {expected!r}"
            for name, expected in {
                "mani-skill": "3.0.1",
                "mplib": "0.1.1",
                "numpy": "1.26.4",
                "scipy": "1.16.3",
                "torch": "2.7.1",
            }.items()
        )
    if (
        subprocess.run(
            [sys.executable, "-c", probe],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        ).returncode
        == 0
    ):
        return sys.executable
    root = (
        Path(workspace)
        / "environments"
        / ("maniskill-planning" if provider == "maniskill" else "panda-lift")
    )
    python = root / "bin/python"
    cache = Path(workspace) / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    extra = "maniskill" if provider == "maniskill" else "sim"
    source = package_source(checkout, extra)
    signature = hashlib.sha256((source + extra).encode())
    if checkout:
        signature.update((Path(checkout) / "pyproject.toml").read_bytes())
    flags, siblings = local_sources(checkout, cache) if checkout else ([], [])
    signature.update(source_signature(siblings).encode())
    marker = root / ".roboscenario-installed"
    if not python.is_file():
        run([sys.executable, "-m", "uv", "venv", "--python", sys.executable, str(root)])
    if not marker.is_file() or marker.read_text() != signature.hexdigest():
        requirement = source if " @ " in source else source + f"[{extra}]"
        command = [sys.executable, "-m", "uv", "pip", "install", "--python", str(python)]
        if checkout:
            command += ["--editable", requirement]
        else:
            command.append(requirement)
        command += flags
        command += refresh_sources(siblings)
        run(command)
        marker.write_text(signature.hexdigest())
    return str(python)


def prepare_provider_runtime(scenario, python, run):
    """Copy only already installed, selected providers into an owned simulator runtime.

    Manifest JSON cannot request code installation. Provider origins are read from
    trusted installed distribution metadata; dependency profiles stay unchanged.
    """
    if scenario.composition is None or str(python) == sys.executable:
        return
    from .platform import get_registry

    registry = get_registry()
    for identity in scenario.resolution_lock["providers"]:
        provider = registry.providers[identity["id"]]
        if provider.distribution is None:
            continue
        command = [
            sys.executable,
            "-m",
            "uv",
            "pip",
            "install",
            "--python",
            str(python),
            "--no-deps",
            "--reinstall-package",
            provider.distribution,
        ]
        if provider.editable:
            command += ["--editable"]
        run(command + [provider.runtime_requirement])
