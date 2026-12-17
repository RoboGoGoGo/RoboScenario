"""Programmable robot scenarios and synthetic data generation."""

__version__ = "0.1.0"

__all__ = ["PandaScene", "segment"]


def __getattr__(name):
    """Keep the Panda runtime out of unrelated CLI and room workflows."""
    if name in __all__:
        from . import panda_scene

        return getattr(panda_scene, name)
    raise AttributeError(name)
