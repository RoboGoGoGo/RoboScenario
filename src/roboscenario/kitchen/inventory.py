"""Count exported Home demos once per recorded physics trace across local batches."""

import json
from collections import Counter
from pathlib import Path

from ..room_rgbd_capture import local_file, sha256
from .station import TARGETS


def inventory(root, *, verify=False):
    sources = {}
    starts = {}
    missing = []
    duplicates = 0
    for path in sorted(Path(root).glob("*/manifest.json")):
        # The runs directory also holds unrelated recordings and live jobs.
        try:
            doc = json.loads(path.read_bytes())
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict) or doc.get("format") != "roboscenario.kitchen-pairs/2":
            continue
        if doc["robot"] != "mobile_panda":
            continue
        for e in doc["episodes"]:
            if e["room"] != "home_kitchen" or e["task"] not in TARGETS:
                continue
            try:
                data = local_file(path.parent, e["file"])
            except ValueError:
                missing.append(str(path.parent / e["file"]))
                continue
            if verify and sha256(data) != e["sha256"]:
                raise ValueError(f"Kitchen export checksum mismatch in {data}")
            source, split = e["source_sha256"], e["split"]
            if starts.setdefault(e["start"], split) != split:
                raise ValueError(f"Shared kitchen start across splits in {path}")
            values = (e["task"], split, e["pairs"])
            if source in sources:
                if sources[source] != values:
                    raise ValueError(f"Conflicting labels or splits for one trace in {path}")
                duplicates += 1
            sources[source] = values

    counts = Counter(task for task, _, _ in sources.values())
    return dict(
        demos=len(sources),
        pairs=sum(n for _, _, n in sources.values()),
        commands=len(counts),
        catalog=len(TARGETS),
        starts=len(starts),
        splits=dict(Counter(split for _, split, _ in sources.values())),
        duplicates=duplicates,
        missing=missing,
        checksums_verified=verify,
        per_command={task: counts[task] for task in sorted(TARGETS)},
    )


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("runs"))
    parser.add_argument(
        "--verify", action="store_true", help="Check each episode file against its export digest"
    )
    parser.add_argument(
        "--details", action="store_true", help="Include counts for every catalog command"
    )
    args = parser.parse_args()
    report = inventory(args.root, verify=args.verify)
    if not args.details:
        del report["per_command"]
    print(json.dumps(report, indent=2))
    if report["missing"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
