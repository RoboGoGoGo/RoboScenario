"""Exercise the same scene, recording, sensor, and export APIs as the workspace."""

import argparse
import io
import json
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

import numpy as np


class Workspace:
    def __init__(self, port):
        self.url = f"http://127.0.0.1:{port}"

    def request(self, path, body=None):
        req = Request(
            self.url + "/api/" + path,
            headers={"Content-Type": "application/json", "Origin": self.url},
            data=json.dumps(body).encode() if body is not None else None,
        )
        try:
            with urlopen(req, timeout=300) as response:
                raw = response.read()
        except HTTPError as exc:
            raise ValueError(f"{path} returned {exc.code}: {exc.read()[:200]}") from exc
        if path.endswith((".zip", ".png")):
            return raw
        return json.loads(raw)

    @staticmethod
    def usable(data):
        if not data["passed"] or not data["vla"]:
            return False
        # A pointing score alone cannot distinguish a visible link from an occluded one.
        if data["control"] in ("track", "follow"):
            frames = data["visibility"] if data["control"] == "follow" else data["visibility"][-1:]
            return all(max(f.get("inspection", {}).values(), default=0) >= 8 for f in frames)
        return True

    def example(self, history, scene, task, populate):
        options = {"demo": True, "room": True}
        if task["kind"] == "inspection":
            control = "track"
            options.update(target=task["target"], room=False, mount="left")
        elif "tracking" in task:
            control = "follow"
            options.update(room=False, rate=20, mount="front")
        elif "operator" in task:
            control = "push"
        else:
            control = "reference"
        tried = set()
        for row in history:
            if (row["scene"], row["task"], row["control"]) != (scene, task["id"], control):
                continue
            if not row["vla"] or row.get("target") != options.get("target"):
                continue
            data = self.request("trials/" + row["id"])
            if self.usable(data):
                if data["sensors"]["trials"][0]["demos"]:
                    return data
                if populate:
                    return self.request("trials/render", {"id": data["id"]})
            tried.add((data.get("mount"), data["settings"]["width"]))
        if not populate:
            raise ValueError("Missing usable robot recording with demo. Run with --populate.")
        views = [options]
        if control in ("follow", "track"):
            mounts = (
                ["above", "front", "side"] if control == "follow" else ["left", "right", "rear"]
            )
            views += [dict(options, mount=mount, width=320) for mount in mounts]
        for settings in views:
            if (settings.get("mount"), settings.get("width", 160)) in tried:
                continue
            spec = dict(scene=scene, task=task["id"], control=control, record=settings)
            result = self.request("trials", spec)
            data = self.request("trials/" + result["id"])
            if self.usable(data):
                return data
        raise ValueError("No passing reference with adequate target visibility")

    def verify(self, data, output):
        path = "trials/" + data["id"]
        sensors = data["sensors"]
        track = sensors["trials"][0]
        demo = track["demos"][0]
        ticks = data["frames"]
        if ticks[0] != 0 or ticks[-1] != len(data["commands"]):
            raise ValueError("Incomplete recording")
        if (demo["width"], demo["height"]) != (1920, 1080):
            raise ValueError("Missing 1080p demo")
        times = [tick / data["hz"] for tick in ticks]
        if times != track["times"] or times != [demo["times"][i] for i in demo["matched"]]:
            raise ValueError("Policy and demo clocks disagree")
        for index in (0, len(ticks) - 1):
            frame = self.request(f"sensors/{sensors['id']}/0/{index}")
            if not frame["cameras"] or not all(
                v.get("instance") for v in frame["cameras"].values()
            ):
                raise ValueError("Missing camera or evaluation labels")
            image = self.request(f"sensors/{demo['id']}/0/{demo['matched'][index]}/0.png")
            if not image.startswith(b"\x89PNG"):
                raise ValueError("Missing demo image")
        raw = self.request(path + "/vla.zip")
        with (
            ZipFile(io.BytesIO(self.request(path + "/capture.zip"))) as capture,
            ZipFile(io.BytesIO(raw)) as archive,
        ):
            if capture.testzip() is not None:
                raise ValueError("Corrupt sensor export")
            source = json.loads(capture.read("source/manifest.json"))
            if source["id"] != data["id"]:
                raise ValueError("Wrong source in export")
            doc = json.loads(archive.read("manifest.json"))
            if doc["trial"] != data["id"] or doc["instruction"] != data["instruction"]:
                raise ValueError("Wrong trial in VLA export")
            for i, pair in enumerate(doc["pairs"]):
                start, end = ticks[i : i + 2]
                if [pair["tick"], pair["end_tick"]] != [start, end]:
                    raise ValueError("Incorrect VLA interval")
                action = np.load(io.BytesIO(archive.read(pair["action"])), allow_pickle=False)
                np.testing.assert_array_equal(action, data["commands"][start:end])
                before = capture.read(f"observations/000/{start:06}.npz")
                with (
                    np.load(io.BytesIO(before), allow_pickle=False) as sensor,
                    np.load(
                        io.BytesIO(archive.read(pair["observation"])), allow_pickle=False
                    ) as obs,
                ):
                    if set(obs.files) != set(data["channels"]) or "previous_action" in obs.files:
                        raise ValueError("Unexpected VLA channels")
                    if set(sensor.files) - {"previous_action"} != set(obs.files):
                        raise ValueError("Capture and VLA inputs disagree")
                    for name in obs.files:
                        np.testing.assert_array_equal(sensor[name], obs[name], strict=True)
            if len(doc["pairs"]) != len(ticks) - 1 or archive.testzip() is not None:
                raise ValueError("Incomplete VLA export")
            if output is not None:
                filename = data["id"] + ".zip"
                with (output / filename).open("xb") as stream:
                    stream.write(raw)
                return dict(
                    scene=data["scene"],
                    task=data["task"],
                    method=data["method"],
                    robot=data["robot"],
                    instruction=doc["instruction"],
                    trial=data["id"],
                    start_group=doc["start_group"],
                    file=filename,
                    pairs=len(doc["pairs"]),
                    channels=data["channels"],
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--scene", help="Limit verification to a catalog scene")
    parser.add_argument(
        "--populate", action="store_true", help="Record missing examples on this machine"
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Save verified VLA ZIP files and a JSON index in a new directory",
    )
    options = parser.parse_args()
    if options.output is not None:
        options.output.mkdir(parents=True, exist_ok=False)
    entries = []
    client = Workspace(options.port)
    history = client.request("trials")
    counts = Counter()
    for scene in client.request("scenes"):
        name = scene["id"]
        if options.scene and name != options.scene:
            continue
        counts["scenes"] += 1
        tasks = client.request("scenes/" + name)["tasks"]
        if len(tasks) != scene["tasks"] or not tasks:
            raise ValueError(f"Task count mismatch for {name}")
        for task in tasks:
            try:
                data = client.example(history, name, task, options.populate)
                if (data["scene"], data["task"]) != (name, task["id"]):
                    raise ValueError("Wrong scene or task after reload")
                entries.append(client.verify(data, options.output))
                counts["verified"] += 1
                counts["pairs"] += len(data["frames"]) - 1
                print(name, task["id"], data["method"], data["id"], data["passed"], flush=True)
            except Exception as exc:
                counts["errors"] += 1
                print("ERROR", name, task["id"], str(exc)[:250], flush=True)
    print(json.dumps(counts, sort_keys=True))
    if counts["errors"] or not counts["verified"]:
        raise SystemExit(1)
    if options.output is not None:
        with (options.output / "index.json").open("x") as stream:
            json.dump(
                dict(format="roboscenario.scene-index/1", counts=counts, episodes=entries),
                stream,
                indent=2,
            )


if __name__ == "__main__":
    main()
