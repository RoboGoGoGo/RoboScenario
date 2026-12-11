"""Private/current living-room PBR worker using original native controllers."""

import argparse
import contextlib
import json
import os
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("manual","robot"), default=os.environ.get("ROBOSCENARIO_PBR_ROOM_MODE","robot"))
    parser.add_argument("--seed",type=int,default=4101)
    parser.add_argument("--layout",choices=("rover-source-storage",),default="rover-source-storage")
    parser.add_argument("--assets",choices=("scanned",),default="scanned")
    parser.add_argument("--source-pillows",action="store_true")
    parser.add_argument("--current",action="store_true")
    args = parser.parse_args()
    room = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from .living_pbr_manual import PBRManualLiving
            from .living_pbr_view import PBRLivingView

            factory = PBRLivingView if args.mode=="robot" else PBRManualLiving
            room = factory(args.seed,current=args.current)
        for line in sys.stdin:
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    value = room.command(json.loads(line))
                value.update(current=args.current,candidate=not args.current,
                    native_backend="mujoco-3.3.1",recording=False,generated_episodes=0)
            except (ValueError,TypeError,KeyError) as error:
                value = dict(error=str(error))
            print(json.dumps(value,allow_nan=False),flush=True)
    except Exception as error:
        print(json.dumps(dict(unavailable=str(error))),flush=True)
    finally:
        if room is not None:
            room.close()


if __name__=="__main__":
    main()
