"""Programmable robot scenarios and synthetic data generation."""

__version__ = "0.1.0"

__all__ = ["PandaScene", "audit_paths", "generate_paths", "load_path", "segment"]


def __getattr__(name):
    """Keep the Panda runtime out of unrelated CLI and room workflows."""
    if name in ("PandaScene", "segment"):
        from . import panda_scene

        return getattr(panda_scene, name)
    if name in ("generate_paths", "audit_paths", "load_path"):
        from . import panda_paths

        return getattr(panda_paths, name)
    raise AttributeError(name)
