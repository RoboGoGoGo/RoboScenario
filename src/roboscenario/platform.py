"""Installed component providers, exact references and explicit execution pairings."""

import copy
import hashlib
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.metadata import entry_points
from pathlib import Path
from typing import Protocol

from robogogogo_sdk.scenarios import (
    component_reference,
    scenario_hash,
    scenario_schema,
    validate_component,
    validate_composition,
    validate_resolution_lock,
)


class ExecutionDriver(Protocol):
    """Provider interface. Implementations import native runtimes only when executed."""

    def validate(self, resolved):
        raise NotImplementedError

    def task_config(self, resolved, request):
        raise NotImplementedError

    def make_binding(self, resolved, request):
        raise NotImplementedError

    def behavior_parameters(self, resolved, seed):
        return {}


def references(value):
    if isinstance(value, dict):
        if set(value) == {"kind", "id", "version", "sha256"}:
            yield value
        else:
            for child in value.values():
                yield from references(child)
    elif isinstance(value, list):
        for child in value:
            yield from references(child)


@dataclass
class Provider:
    """Trusted installed code supplies factories; component JSON never selects Python code."""

    id: str
    version: str
    components: list
    drivers: dict = field(default_factory=dict)
    implementation_files: dict = field(default_factory=dict)
    distribution: str | None = None
    runtime_requirement: str | None = None
    editable: bool = False

    def __post_init__(self):
        self.components = [validate_component(value) for value in self.components]
        if not self.implementation_files:
            raise ValueError("Providers must inventory their implementation source")
        self._sources = self._hash_sources()

    def _hash_sources(self):
        return {
            name: hashlib.sha256(Path(path).read_bytes()).hexdigest()
            for name, path in sorted(self.implementation_files.items())
        }

    def identity(self):
        if self._hash_sources() != self._sources:
            raise ValueError(f"Provider {self.id} changed; restart RoboScenario before running")
        return dict(
            id=self.id,
            version=self.version,
            source_sha256=dict(self._sources),
            implementation_sha256=scenario_hash(self._sources),
        )


@dataclass
class Resolved:
    composition: dict
    definitions: dict
    providers: list
    driver: object

    def component(self, reference):
        return copy.deepcopy(
            self.definitions[(reference["kind"], reference["id"], reference["version"])]
        )

    def lock(self):
        return dict(
            schema="roboscenario-resolution-v1",
            schemas_sha256=scenario_hash(
                {kind: scenario_schema(kind) for kind in ("component", "composition", "generation")}
            ),
            composition=copy.deepcopy(self.composition),
            composition_sha256=scenario_hash(self.composition),
            components=sorted(
                (component_reference(v) for v in self.definitions.values()),
                key=lambda r: (r["kind"], r["id"], r["version"]),
            ),
            providers=copy.deepcopy(self.providers),
        )


class Registry:
    def __init__(self, providers):
        self.providers, self.definitions, self.owners, self.drivers = {}, {}, {}, {}
        for provider in providers:
            if not isinstance(provider, Provider) or provider.id in self.providers:
                raise ValueError(
                    "Provider IDs must be unique and providers must implement Provider"
                )
            self.providers[provider.id] = provider
            for value in provider.components:
                key = (value["kind"], value["id"], value["version"])
                if key in self.definitions:
                    raise ValueError(f"Duplicate component: {key}")
                self.definitions[key] = copy.deepcopy(value)
                self.owners[key] = provider.id
            for identity, driver in provider.drivers.items():
                if identity in self.drivers:
                    raise ValueError(f"Duplicate execution driver: {identity}")
                if not any(
                    v["kind"] == "binding" and v["id"] == identity for v in provider.components
                ):
                    raise ValueError("Driver must belong to a binding declared by its provider")
                if not all(
                    callable(getattr(driver, name, None))
                    for name in ("validate", "task_config", "make_binding", "behavior_parameters")
                ):
                    raise ValueError("Execution driver does not implement the provider interface")
                self.drivers[identity] = driver
        # Validate every dependency, including inactive templates, without importing simulators.
        for value in self.definitions.values():
            self._closure([component_reference(value)])

    def get(self, reference):
        key = (reference["kind"], reference["id"], reference["version"])
        value = self.definitions.get(key)
        if value is None:
            raise ValueError(f"Missing component {key}; install its provider")
        if component_reference(value) != reference:
            raise ValueError(f"Component content changed: {reference['id']}")
        return copy.deepcopy(value)

    def find(self, kind, identity, version="1.0.0"):
        value = self.definitions.get((kind, identity, version))
        if value is None:
            raise ValueError(f"Unknown {kind}: {identity}@{version}")
        return copy.deepcopy(value)

    def reference(self, kind, identity, version="1.0.0"):
        return component_reference(self.find(kind, identity, version))

    def _closure(self, roots):
        found, visiting = {}, set()

        def visit(reference):
            key = (reference["kind"], reference["id"], reference["version"])
            if key in visiting:
                raise ValueError("Component dependency cycle")
            value = self.get(reference)
            if key in found:
                return
            visiting.add(key)
            for child in references(value["data"]):
                visit(child)
            visiting.remove(key)
            found[key] = value

        for root in roots:
            visit(root)
        return found

    def template(self, identity):
        value = self.find("scenario", identity)
        composition = copy.deepcopy(value["data"]["composition"])
        composition["template"] = component_reference(value)
        return composition

    def resolve(self, composition, *, expected_lock=None, _local=False):
        composition = validate_composition(composition)
        if composition.get("definitions") and not _local:
            overlay = object.__new__(Registry)
            overlay.providers, overlay.drivers = self.providers, self.drivers
            overlay.definitions, overlay.owners = dict(self.definitions), dict(self.owners)
            for value in composition["definitions"]:
                key = (value["kind"], value["id"], value["version"])
                if key in overlay.definitions:
                    raise ValueError("Inline definitions must not override installed components")
                overlay.definitions[key], overlay.owners[key] = value, None
            return overlay.resolve(composition, expected_lock=expected_lock, _local=True)
        definitions = self._closure(references(composition))
        binding = self.get(composition["binding"])["data"]
        selections = {
            kind: [composition[kind]] for kind in ("environment", "sensor_rig", "task", "program")
        }
        selections["robot"] = [v["component"] for v in composition["robots"].values()]
        if len(selections["robot"]) > binding["max_robots"]:
            raise ValueError("Binding does not support this number of robot instances")
        for kind, chosen in selections.items():
            generic = (
                kind == "program"
                and self.get(composition["program"])["data"]["format"]
                in binding["native"].get("program_formats", [])
            ) or (
                kind == "task"
                and self.get(composition["task"])["data"]["success"]["evaluator"]
                in binding["native"].get("evaluators", [])
            )
            if not generic and any(value not in binding["supports"][kind] for value in chosen):
                raise ValueError(
                    f"No native binding for selected {kind}; choose a declared pairing"
                )
        if self.get(composition["program"])["data"]["task"] != composition["task"]:
            raise ValueError("Program and task references are incompatible")
        frames = self.get(composition["environment"])["data"]["frames"]
        if any(row["pose"]["frame"] not in frames for row in composition["instances"]):
            raise ValueError("Scene instance uses an unknown coordinate frame")
        actors = set(composition["robots"])
        for step in self.get(composition["program"])["data"]["steps"]:
            if step["actor"] not in actors:
                raise ValueError("Program references an unknown robot actor")
        available = set()
        selected = [self.get(ref) for chosen in selections.values() for ref in chosen]
        selected += [self.get(row["asset"]) for row in composition["instances"]]
        for value in selected:
            available.update(value["capabilities"])
        for value in selected + [
            self.get(step["skill"]) for step in self.get(composition["program"])["data"]["steps"]
        ]:
            missing = set(value["requires"]) - available
            if missing:
                raise ValueError(
                    f"Missing capabilities for {value['id']}: {', '.join(sorted(missing))}"
                )
        identity = composition["binding"]["id"]
        if identity not in self.drivers:
            raise ValueError(f"Binding {identity} has no installed execution driver")
        from jsonschema import Draft202012Validator

        shared = set(self.get(composition["environment"])["capabilities"]) | set(
            self.get(composition["sensor_rig"])["capabilities"]
        )
        for step in self.get(composition["program"])["data"]["steps"]:
            skill = self.get(step["skill"])
            actor = self.get(composition["robots"][step["actor"]]["component"])
            if set(skill["requires"]) - (shared | set(actor["capabilities"])):
                raise ValueError("Selected actor does not implement the skill capabilities")
            error = next(
                Draft202012Validator(skill["data"]["parameters_schema"]).iter_errors(
                    step["arguments"]
                ),
                None,
            )
            if error:
                raise ValueError("Skill arguments: " + error.message)
        supported_skills = binding["native"].get("skills", [])
        if any(
            step["skill"] not in supported_skills
            for step in self.get(composition["program"])["data"]["steps"]
        ):
            raise ValueError("Binding does not implement a program skill")
        owners = sorted({self.owners[key] for key in definitions if self.owners[key]})
        resolved = Resolved(
            composition,
            definitions,
            [self.providers[key].identity() for key in owners],
            self.drivers[identity],
        )
        if expected_lock is not None and scenario_hash(resolved.lock()) != scenario_hash(
            validate_resolution_lock(expected_lock)
        ):
            raise ValueError(
                "Scenario resolution changed; original provider/component lock is required"
            )
        resolved.driver.validate(resolved)
        return resolved

    def catalog(self):
        return dict(
            schema="roboscenario-registry-v1",
            providers=[p.identity() for p in self.providers.values()],
            components=[
                dict(
                    component=copy.deepcopy(value),
                    reference=component_reference(value),
                    provider=self.owners[key],
                )
                for key, value in self.definitions.items()
            ],
        )


def discover_registry():
    from .providers import builtin_provider

    providers = [builtin_provider()]
    installed = entry_points(group="roboscenario.providers")
    for entry in sorted(installed, key=lambda e: (e.name, e.value)):
        try:
            provider = entry.load()()
            provider.distribution = entry.dist.metadata["Name"]
            import json
            from urllib.parse import unquote, urlparse

            direct = entry.dist.read_text("direct_url.json")
            value = json.loads(direct) if direct else {}
            url = value.get("url", "")
            if urlparse(url).scheme == "file":
                provider.runtime_requirement = unquote(urlparse(url).path)
                provider.editable = bool(value.get("dir_info", {}).get("editable"))
            elif value.get("vcs_info", {}).get("vcs") == "git":
                provider.runtime_requirement = "git+" + url + "@" + value["vcs_info"]["commit_id"]
            else:
                provider.runtime_requirement = provider.distribution + "==" + entry.dist.version
            providers.append(provider)
        except Exception as error:
            raise ValueError(f"Could not load installed provider {entry.name}: {error}") from error
    return Registry(providers)


@lru_cache(maxsize=1)
def get_registry():
    return discover_registry()
