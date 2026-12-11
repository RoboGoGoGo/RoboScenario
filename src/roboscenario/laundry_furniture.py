"""Replace utility-room furniture with complete CAD assemblies and native joints."""

from .cad_contacts import attach_assembly


def install(root, config, checkout):
    world = root.find("worldbody")
    fixtures = []
    for entry in config.get("furniture", []):
        for name in [entry["id"], *entry.get("remove_bodies", [])]:
            old = world.find("body[@name='" + name + "']")
            if old is None:
                raise ValueError("Missing utility furniture: " + name)
            world.remove(old)
        for name in entry.get("remove_geoms", []):
            old = world.find("geom[@name='" + name + "']")
            if old is None:
                raise ValueError("Missing utility surface: " + name)
            world.remove(old)
        added = attach_assembly(
            root, checkout / entry["folder"], name=entry["id"], position=entry["position_m"]
        )
        for before, after in entry.get("joint_aliases", {}).items():
            joint = root.find(".//joint[@name='" + before + "']")
            if joint is None:
                raise ValueError("Missing furniture joint: " + before)
            joint.set("name", after)
        for before, after in entry.get("body_aliases", {}).items():
            body = root.find(".//body[@name='" + before + "']")
            if body is None:
                raise ValueError("Missing furniture link: " + before)
            body.set("name", after)
        for fixture in added:
            fixture["view"] = entry["view"]
        fixtures.extend(added)
    return fixtures
