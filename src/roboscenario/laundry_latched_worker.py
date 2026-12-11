"""Isolated native latched-laundry interaction worker; no recording."""

import argparse
import contextlib
import json
import sys

from .laundry_latched_interactive import InteractiveLatchedLaundryRoom
from .laundry_model import SEEDS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("interact",), required=True)
    parser.add_argument("--seed", type=int, choices=SEEDS, default=3101)
    parser.add_argument("--layout", choices=("rover",), default="rover")
    parser.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    from .laundry_latched_release import implementation_hashes, verify

    if not args.candidate:
        verify()
    hashes = implementation_hashes()
    room = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            room = InteractiveLatchedLaundryRoom(args.seed)
        for line in sys.stdin:
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    result = room.command(json.loads(line))
                result.update(
                    implementation_sha256=hashes,
                    current_latch_release=not args.candidate,
                    candidate=args.candidate,
                    generated_episodes=0,
                    recording=False,
                )
            except (ValueError, KeyError, TypeError) as exc:
                result = dict(error=str(exc))
            print(json.dumps(result, allow_nan=False), flush=True)
    except Exception as exc:
        print(json.dumps(dict(unavailable=str(exc))), flush=True)
    finally:
        if room:
            room.close()


if __name__ == "__main__":
    main()
