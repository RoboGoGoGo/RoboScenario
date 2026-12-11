"""Portable native scenes and asset components; no simulator import or execution."""

import copy
import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET


def digest(value):
    return hashlib.sha256(value).hexdigest()


def json_hash(value):
    return digest(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    )


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked_file(root, relative):
    """Resource names are portable relative paths; links cannot escape a pack."""
    root = Path(root).resolve()
    path = Path(relative)
    if path.is_absolute() or not path.parts or any(p in ("..", ".") for p in path.parts):
        raise ValueError("Scene resources require relative paths within their package")
    candidate = root / path
    if not candidate.resolve().is_relative_to(root) or any(
        p.is_symlink()
        for p in (candidate, *candidate.parents)
        if p != root and p.is_relative_to(root)
    ):
        raise ValueError("Scene resources cannot use symbolic links: " + str(relative))
    if not candidate.is_file():
        raise ValueError("Missing scene resource: " + str(relative))
    return candidate


def verify_manifest(folder):
    """Verify prepared source bytes, including maps unused by the fast renderer."""
    folder = Path(folder)
    manifest = checked_file(folder, "manifest.json")
    value = json.loads(manifest.read_text())
    hashes = value.get("files")
    if not isinstance(hashes, dict) or not hashes:
        raise ValueError("Asset manifest must inventory its resources: " + str(folder))
    for name, expected in hashes.items():
        if not isinstance(expected, str) or file_hash(checked_file(folder, name)) != expected:
            raise ValueError("Asset resource checksum mismatch: " + str(folder / name))
    # Every referenced mesh/map must be covered by the manifest, including
    # optional PBR maps. File existence alone does not establish its identity.
    required = set(value.get("collision_meshes", []))
    for part in value.get("parts", []):
        required.update(
            part[k]
            for k in ("mesh", "texture", "normal_texture", "metallic_roughness_texture")
            if part.get(k)
        )
    if required - hashes.keys():
        raise ValueError("Asset references resources absent from its manifest")
    return value


def component(kind, identity, name, data, *, resources=None):
    return dict(
        schema="roboscenario-component-v1",
        kind=kind,
        id=identity,
        version="1.0.0",
        name=name,
        capabilities=[],
        requires=[],
        data=data,
        resources=resources or {},
    )


@dataclass
class NativeScene:
    """A frozen native model plus portable resources and registry definitions.

    Identity covers geometry, materials, resource bytes and explicit profile.
    Physical validation is a separate obligation; compilation grants no task
    capabilities. Native model hashes may differ across resource locations.
    """

    xml: str
    portable_xml: str
    resources: dict
    paths: dict
    definitions: list
    profile: dict
    provenance: dict

    def lock(self):
        from robogogogo_sdk.scenarios import component_reference

        content = dict(
            schema="roboscenario-native-scene-v1",
            profile=copy.deepcopy(self.profile),
            model_sha256=digest(self.portable_xml.encode()),
            resources=copy.deepcopy(self.resources),
            components=[component_reference(value) for value in self.definitions],
            provenance=copy.deepcopy(self.provenance),
        )
        return content | {"scene_sha256": json_hash(content)}

    def verify(self, expected_lock=None):
        for name, expected in self.resources.items():
            path = Path(self.paths[name])
            if path.is_symlink() or not path.is_file() or file_hash(path) != expected["sha256"]:
                raise ValueError("Scene resource bytes changed: " + name)
        if expected_lock is not None and self.lock() != expected_lock:
            raise ValueError("Scene identity changed; use the matching asset/profile lock")
        return self

    def provider(self):
        """Use the existing component registry without inventing a task binding."""
        from .platform import Provider

        return Provider(
            "roboscenario.scene." + self.lock()["scene_sha256"][:16],
            "1.0.0",
            copy.deepcopy(self.definitions),
            implementation_files={"scene_bundle.py": Path(__file__)},
        )

    def export(self, directory):
        self.verify()
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=False)
        (directory / "resources").mkdir()
        for name, source in self.paths.items():
            target = directory / name
            shutil.copyfile(source, target)
            if file_hash(target) != self.resources[name]["sha256"]:
                raise ValueError("Scene resource changed during export: " + name)
        (directory / "model.xml").write_text(self.portable_xml)
        (directory / "scene.json").write_text(
            json.dumps(dict(lock=self.lock(), components=self.definitions), indent=2) + "\n"
        )
        return directory


def compile_native_scene(
    xml, *, identity, name, profile, provenance=None, asset_info=None, extra_resources=()
):
    """Inventory an explicit model and publish each top-level body as an asset.

    The first migration retains existing native recipes. Articulated child
    bodies remain together, and each asset includes its complete native body
    definition. No inferred graspability or material fidelity is advertised.
    """
    root = ET.fromstring(xml)
    if root.findall(".//include"):
        raise ValueError("Resolve native XML includes before compiling a scene")
    resources, paths = {}, {}

    def add_resource(path):
        path = Path(path)
        if not path.is_absolute() or path.is_symlink() or not path.is_file():
            raise ValueError("Resolve native resource paths before compiling: " + str(path))
        sha = file_hash(path)
        relative = "resources/" + sha + path.suffix.lower()
        resources[relative] = dict(sha256=sha, bytes=path.stat().st_size)
        paths[relative] = path
        return relative

    for element in root.iter():
        if "file" in element.attrib:
            element.set("file", add_resource(element.get("file")))
    for path in extra_resources:
        add_resource(path)
    compiler = root.find("compiler")
    if compiler is not None:
        for key in ("assetdir", "meshdir", "texturedir"):
            compiler.attrib.pop(key, None)
    portable = ET.tostring(root, encoding="unicode")
    definitions, placements = [], []
    native_assets = {e.get("name"): e for e in root.findall("./asset/*")}
    info = asset_info or {}
    for body in root.findall("./worldbody/body"):
        body_name = body.get("name")
        if not body_name:
            raise ValueError("Scene asset bodies require explicit names")
        metadata = info.get(body_name, {})
        local = copy.deepcopy(body)
        placement = {
            k: local.attrib.pop(k)
            for k in ("pos", "quat", "euler", "axisangle", "xyaxes", "zaxis")
            if k in local.attrib
        }
        # Body names and joint names remain native identifiers during this
        # migration; custom instancing/namespacing requires a later compiler.
        used = {}
        pending = [
            g.get(k) for g in local.iter("geom") for k in ("mesh", "material", "hfield") if g.get(k)
        ]
        while pending:
            key = pending.pop()
            if key in used:
                continue
            if key not in native_assets:
                raise ValueError("Scene asset references an undefined native resource: " + key)
            element = native_assets[key]
            used[key] = ET.tostring(element, encoding="unicode")
            pending.extend(element.get(k) for k in ("texture",) if element.get(k))
        files = {ET.fromstring(value).get("file") for value in used.values()} - {None}
        if metadata.get("source"):
            files.update(metadata["source"].get("file_resources", {}).values())
        if files - resources.keys():
            raise ValueError("Scene asset has unverified material or mesh resources")
        joints = [dict(j.attrib) for j in local.iter("joint")]
        definition = component(
            "asset",
            identity + "/assets/" + body_name,
            metadata.get("name", body_name.replace("-", " ")),
            dict(
                kind=metadata.get("kind", "fixture"),
                visual=dict(format="mjcf", native_assets=used, source=metadata.get("source")),
                collision=dict(format="mjcf", source="native_body_xml"),
                physics=dict(
                    format="roboscenario-native-body-v1",
                    native_body_xml=ET.tostring(local, encoding="unicode"),
                    native_defaults_xml=[
                        ET.tostring(e, encoding="unicode") for e in root.findall("default")
                    ],
                    joints=joints,
                    mass_calibration="authored-or-inferred; see source profile",
                    interaction_scope=metadata.get(
                        "interaction_scope",
                        "native contacts; operations require separate qualification",
                    ),
                ),
                license=metadata.get("license"),
            ),
            resources={f: resources[f] for f in sorted(files)},
        )
        definitions.append(definition)
        placements.append(dict(id=body_name, pose=placement))
    from robogogogo_sdk.scenarios import component_reference

    environment = component(
        "environment",
        identity,
        name,
        dict(
            frames={"world": None},
            gravity_m_s2=[float(v) for v in root.find("option").get("gravity", "0 0 -9.81").split()]
            if root.find("option") is not None
            else [0, 0, -9.81],
            workspace_m=None,
            room=profile["room"],
            native=dict(
                format="roboscenario-native-scene-v1",
                model_sha256=digest(portable.encode()),
                assets=[component_reference(value) for value in definitions],
                placements=placements,
                profile=copy.deepcopy(profile),
            ),
        ),
        resources=copy.deepcopy(resources),
    )
    return NativeScene(
        xml,
        portable,
        resources,
        paths,
        [environment, *definitions],
        copy.deepcopy(profile),
        copy.deepcopy(provenance or {}),
    )


def load_scene(directory, *, expected_lock=None):
    """Load an exported scene without its original checkout or authoring code."""
    directory = Path(directory)
    saved = json.loads(checked_file(directory, "scene.json").read_text())
    lock = saved["lock"]
    if lock.get("schema") != "roboscenario-native-scene-v1":
        raise ValueError("Unsupported native scene bundle")
    portable = checked_file(directory, "model.xml").read_text()
    root = ET.fromstring(portable)
    if root.findall(".//include"):
        raise ValueError("Native scene bundles must resolve XML includes")
    paths = {name: checked_file(directory, name) for name in lock["resources"]}
    for element in (e for e in root.iter() if "file" in e.attrib):
        name = element.get("file")
        if name not in paths:
            raise ValueError("Native model references an unverified scene resource")
        element.set("file", str(paths[name].resolve()))
    scene = NativeScene(
        ET.tostring(root, encoding="unicode"),
        portable,
        lock["resources"],
        paths,
        saved["components"],
        lock["profile"],
        lock["provenance"],
    )
    scene.verify(expected_lock=lock)
    scene.verify(expected_lock=expected_lock)
    return scene
