"""Complete portable asset dependencies for native deformable components.

The original rigid scene compiler inventories geom references. Flexcomp uses
material references directly, so its independently consumable asset component
also needs those assets. This changes registry metadata, never native XML.
"""

from xml.etree import ElementTree as ET


def complete_deformable_assets(scene):
    root = ET.fromstring(scene.portable_xml)
    assets = {(element.tag, element.get("name")): element for element in root.findall("./asset/*")}
    completed = []
    for definition in scene.definitions[1:]:
        local = ET.fromstring(definition["data"]["physics"]["native_body_xml"])
        flexes = list(local.iter("flexcomp"))
        if not flexes:
            continue
        used = dict(definition["data"]["visual"]["native_assets"])
        emitted = {
            (ET.fromstring(value).tag, ET.fromstring(value).get("name")) for value in used.values()
        }
        pending = [
            (key, element.get(key))
            for element in flexes
            for key in ("material", "skin")
            if element.get(key)
        ]
        visited = set()
        while pending:
            key = pending.pop()
            if key in visited:
                continue
            visited.add(key)
            if key not in assets:
                raise ValueError("Deformable asset references an undefined resource: " + str(key))
            element = assets[key]
            if key not in emitted:
                tag, name = key
                storage_key = name if name not in used else tag + ":" + name
                used[storage_key] = ET.tostring(element, encoding="unicode")
                emitted.add(key)
            pending.extend(
                (attribute, element.get(attribute))
                for attribute in ("texture", "material")
                if element.get(attribute)
            )
        files = set(definition["resources"])
        files.update(ET.fromstring(value).get("file") for value in used.values())
        files.update(element.get("file") for element in local.iter())
        files.discard(None)
        if files - scene.resources.keys():
            raise ValueError("Deformable component has unverified resource bytes")
        definition["data"]["visual"]["native_assets"] = used
        definition["resources"] = {name: scene.resources[name] for name in sorted(files)}
        definition["data"]["kind"] = "deformable-textile"
        completed.append(definition["id"])
    if completed:
        from robogogogo_sdk.scenarios import component_reference

        scene.definitions[0]["data"]["native"]["assets"] = [
            component_reference(definition) for definition in scene.definitions[1:]
        ]
    return completed
