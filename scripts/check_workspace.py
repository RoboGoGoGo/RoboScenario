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

    def example(self, history, scene, task, populate):
        if task["kind"] not in ("arm", "kitchen") or task["goal"] == "hold":
            raise ValueError("Expected an object manipulation task")
        control = task["controls"][0]
        for row in history:
            if (row["scene"], row["task"], row["control"]) != (scene, task["id"], control):
                continue
            if row.get("ingredients") != task.get("ingredients"):
                continue
            if not row["vla"] or not row["passed"]:
                continue
            if task["kind"] == "kitchen" and row.get("seed") != task["seed"]:
                continue
            data = self.request("trials/" + row["id"])
            if data["sensors"]["trials"][0]["demos"]:
                return data
            if populate:
                return self.request("trials/render", {"id": data["id"]})
        if not populate:
            raise ValueError(
                "Missing passing manipulation recording with demo. Run with --populate."
            )
        options = {"seed": task["seed"]} if task["kind"] == "kitchen" else {"room": True}
        if task.get("ingredients"):
            options["ingredients"] = task["ingredients"]
        spec = dict(scene=scene, task=task["id"], control=control, record=dict(options, demo=True))
        result = self.request("trials", spec)
        return self.request("trials/" + result["id"])

    def verify(self, data, output):
        if not data["passed"] or not data["vla"] or data["action"] != "joint_effort":
            raise ValueError("Expected a passing manipulation trial with RGB and joint efforts")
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
    parser.add_argument(
        "--catalog-only", action="store_true", help="Verify every setup without running the robot"
    )
    options = parser.parse_args()
    if options.catalog_only and (options.populate or options.output):
        parser.error("Choose either catalog verification or recording")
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
        for shelf in scene["fridge_shelves"]:
            tasks.extend(client.request(f"scenes/{name}/fridge/{shelf}")["tasks"])
        for setup in ("stacked", "shuttle"):
            for foods in scene[setup + "_pairs"]:
                tasks.extend(
                    client.request(f"scenes/{name}/{setup}/items/" + ",".join(foods))["tasks"]
                )
        for route in sorted(set(scene["storage_goals"].values())):
            for foods in scene["storage_pairs"]:
                path = f"scenes/{name}/storage/{route}/items/" + ",".join(foods)
                tasks.extend(client.request(path)["tasks"])
        for foods in scene.get("food_sets", []):
            tasks.extend(client.request("scenes/" + name + "/items/" + ",".join(foods))["tasks"])
            tasks.extend(
                client.request("scenes/" + name + "/island/items/" + ",".join(foods))["tasks"]
            )
        for foods in scene.get("board_sets", []):
            board = client.request("scenes/" + name + "/board/items/" + ",".join(foods))
            tasks.extend(t for t in board["tasks"] if scene["board_goals"][t["id"]] == foods)
        for foods in scene.get("counter_sets", []):
            tasks.extend(
                client.request("scenes/" + name + "/counter/items/" + ",".join(foods))["tasks"]
            )
        if len(tasks) != scene["tasks"] or {t["id"] for t in tasks} != set(scene["goals"]):
            raise ValueError(f"Task count mismatch for {name}")
        if options.catalog_only:
            counts["verified"] += len(tasks)
            continue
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
