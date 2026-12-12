import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from roboscenario.room_preview import cache_description, saved_view, show_overview


@pytest.mark.parametrize("room", ["living-room", "bedroom", "laundry"])
def test_saved_overview_requires_matching_receipt(tmp_path, room):
    assets = Path(__file__).parents[1] / "src/roboscenario/assets/room_detail"
    name = room.split("-")[0]
    identity = json.loads((assets / f"{name}-pbr-current.json").read_text())[
        "manual_native_model_sha256"
    ]
    prefix = "laundry-assets" if room == "laundry" else room
    folder = tmp_path / "runs" / f"{prefix}-preview-{identity[:16]}"
    folder.mkdir(parents=True)
    image = folder / "overview.png"
    image.touch()
    receipt = folder / "summary.json"
    doc = '<img id="frame" alt="Room" hidden><p id="empty">'
    receipt.write_text(json.dumps(dict(model_sha256=identity[:16], passed=True)))
    assert show_overview(doc, tmp_path, room) == doc
    receipt.write_text(json.dumps(dict(model_sha256=identity, passed=True)))
    assert saved_view(tmp_path, room, "overview") == image
    assert saved_view(tmp_path, room, "../overview") is None
    result = show_overview(doc, tmp_path, room)
    assert f'src="/api/{room}/saved/overview"' in result
    assert '<p id="empty" hidden>' in result
    image.unlink()
    image.symlink_to(receipt)
    assert saved_view(tmp_path, room, "overview") is None


def test_description_retries_failures_and_checks_explicit_layout(tmp_path):
    live = SimpleNamespace(server_rendered=True)
    calls = []

    @cache_description(live, tmp_path, "bedroom")
    def build(layout=None, assets="authored"):
        calls.append(layout)
        if len(calls) == 1 or layout == "bad":
            raise ValueError
        return dict(views=[])

    with pytest.raises(ValueError):
        live.prepare_description()
    live.prepare_description()
    assert build(layout=None, assets="authored") == dict(views=[])
    with pytest.raises(ValueError):
        build(layout="bad")
    assert calls == [None, None, "bad"]
