"""Compare a single frozen policy across donor and authored physical drawer pulls."""

import argparse
import json
from pathlib import Path

from robogogogo.workbench.episodes import Episode

from roboscenario.kitchen import digest, write_json
from roboscenario.kitchen_audit import audit, observation_hash


def compare(a,b,checkpoint):
    left,right = [json.loads((root/"plan.json").read_text()) for root in (a,b)]
    audits = [audit(root,split="evaluation",checkpoint=checkpoint) for root in (a,b)]
    if any(row["execution_errors"] for row in audits):
        raise ValueError("The matched hardware benchmark requires complete native archives")
    configs = [{row["id"]:row for row in plan["groups"]} for plan in (left,right)]
    episodes = [{(row["group"],row["seed"]):row for row in json.loads((root/"summary.json").read_text())["episodes"]}
                for root in (a,b)]
    if set(episodes[0])!=set(episodes[1]):
        raise ValueError("Holdout runs did not measure the same rooms and seeds")
    scored = []
    for (group,seed),ordinary in episodes[0].items():
        first,second = (cfg[group]["config"] for cfg in configs)
        hardware = second["kwargs"]["room_blueprint"].get("drawer_hardware")
        normalize = {**second,"kwargs":{**second["kwargs"],"room_blueprint":{
            k:v for k,v in second["kwargs"]["room_blueprint"].items() if k not in ("drawer_hardware","drawer_hardware_sha256")
        }}}
        if not hardware or normalize!=first or first["kwargs"]["room_blueprint"].get("drawer_hardware"):
            raise ValueError("A pair must change only the drawer hardware intervention")
        authored = episodes[1][group,seed]
        native = [Episode(root/row["archive_receipt"]["archive"]) for root,row in ((a,ordinary),(b,authored))]
        camera = [observation_hash(ep.observation(0)) for ep in native]
        scored.append({"room":ordinary["room"],"seed":seed,"native_wins":ordinary["success"],
                       "authored_wins":authored["success"],"observations_differ":camera[0]!=camera[1],
                       "room_geometry_sha256":first["kwargs"]["room_blueprint"]["sha256"],"hardware_sha256":digest(hardware)})
    return {"scope":"Same frozen public-observation policy; hardware intervention changes both collision and RGB",
            "paired_room_and_seed_conditions":len(scored),"native_pulls_successes":sum(r["native_wins"] for r in scored),
            "authored_pulls_successes":sum(r["authored_wins"] for r in scored),"weights_sha256":audits[0]["weights_sha256"],
            "cases":scored}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("control",type=Path)
    p.add_argument("authored",type=Path)
    p.add_argument("--checkpoint",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args = p.parse_args()
    write_json(args.output,compare(args.control,args.authored,args.checkpoint))


if __name__=="__main__":
    main()
