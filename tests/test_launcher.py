"""Runtime provisioning chooses source correctly without changing another environment."""

import json
from types import SimpleNamespace

from roboscenario.runtime import local_sources, package_source


def test_standalone_source_uses_public_dependency_pins(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    assert local_sources(tmp_path / "RoboScenario", cache) == ([], [])


def test_workspace_override_is_explicit_and_editable(tmp_path):
    checkout = tmp_path / "roboscenario"
    cache = tmp_path / "cache"
    cache.mkdir()
    core = tmp_path / "robogogogo"
    sdk = core / "packages/robogogogo-sdk"
    sdk.mkdir(parents=True)
    for path in (core, sdk):
        (path / "pyproject.toml").write_text("[project]\n")
    flags, sources = local_sources(checkout, cache)
    assert sources == [core, sdk]
    assert flags == ["--overrides", str(cache / "local-packages.txt")]
    assert "file://" in (cache / "local-packages.txt").read_text()


def test_installed_git_source_preserves_exact_revision(monkeypatch):
    direct = {
        "url": "https://github.com/RoboGoGoGo/RoboScenario.git",
        "vcs_info": {"vcs": "git", "commit_id": "1234"},
    }
    monkeypatch.setattr(
        "roboscenario.runtime.importlib.metadata.distribution",
        lambda name: SimpleNamespace(read_text=lambda name: json.dumps(direct)),
    )
    assert package_source(None).endswith("RoboScenario.git@1234")


def test_cli_setup_does_not_start_server_or_create_workspace(tmp_path, capsys):
    from roboscenario.__main__ import main

    assert main(["--workspace", str(tmp_path / "absent"), "--check"]) == 0
    assert "8766" in capsys.readouterr().out
    assert not (tmp_path / "absent").exists()
