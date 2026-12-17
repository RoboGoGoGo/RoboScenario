import json
from hashlib import sha256

import numpy as np
import pytest

from roboscenario.__main__ import main
from roboscenario.scara_trials import collect, replay

pytest.importorskip("roboassets")


def test_recording_replays_efforts_and_checks_outcome(tmp_path, capsys):
    out = tmp_path / "attempt"
    assert main(["scara", "collect", str(out), "--goal", "left-right"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["passed"] == 1
    assert main(["scara", "replay", str(out)]) == 0
    assert json.loads(capsys.readouterr().out) == {**result, "verified": True}
    with pytest.raises(FileExistsError):
        collect(out)
    header = out / "manifest.json"
    info = json.loads(header.read_bytes())
    info["initial"]["state"]["arm.q"][0] += 0.002
    header.write_text(json.dumps(info))
    with pytest.raises(ValueError, match="initial"):
        replay(out)
    info["initial"]["state"]["arm.q"][0] = 0.0
    header.write_text(json.dumps(info))
    file = out / "0.npz"
    with np.load(file, allow_pickle=False) as data:
        changed = dict(data)
    changed["position"][100, 0, 1] += 0.01
    np.savez_compressed(file, **changed)
    with pytest.raises(ValueError, match="Hash"):
        replay(out)
    info["attempts"][0]["sha256"] = sha256(file.read_bytes()).hexdigest()
    header.write_text(json.dumps(info))
    with pytest.raises(ValueError, match="position"):
        replay(out)


@pytest.mark.parametrize(
    "args", [["--grip-n", "1"], ["--goal", "unknown"], ["--goal", "left-left", "--grip-n", "nan"]]
)
def test_invalid_trial_has_no_record(tmp_path, args, capsys):
    out = tmp_path / "batch"
    assert main(["scara", "collect", str(out), *args]) == 2
    assert capsys.readouterr().err
    assert not out.exists()
