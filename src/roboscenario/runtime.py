"""Separate simulation runtime; opening the browser never installs a simulator."""

import hashlib
import importlib.metadata
import json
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


def package_source(checkout):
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
            return f"roboscenario[sim] @ git+{value['url']}@{vcs['commit_id']}"
    raise ValueError(
        "Automatic simulator setup needs the source checkout or original wheel. "
        "Run ./roboscenario from the checkout, or install roboscenario[sim]."
    )


def ensure_simulator(workspace, *, checkout, run):
    """run executes commands with the job's cancellable subprocess/log handling."""
    # Explicitly installed extras can be used directly; inspect in a fresh process.
    probe = (
        "import robosuite,mujoco,numpy; assert robosuite.__version__=='1.5.2'; "
        "assert mujoco.__version__=='3.3.7'; assert numpy.__version__=='1.26.4'"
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
    root = Path(workspace) / "environments/panda-lift"
    python = root / "bin/python"
    cache = Path(workspace) / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    source = package_source(checkout)
    signature = hashlib.sha256(source.encode())
    if checkout:
        signature.update((Path(checkout) / "pyproject.toml").read_bytes())
    flags, siblings = local_sources(checkout, cache) if checkout else ([], [])
    signature.update(source_signature(siblings).encode())
    marker = root / ".roboscenario-installed"
    if not python.is_file():
        run([sys.executable, "-m", "uv", "venv", "--python", sys.executable, str(root)])
    if not marker.is_file() or marker.read_text() != signature.hexdigest():
        requirement = source if " @ " in source else source + "[sim]"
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
