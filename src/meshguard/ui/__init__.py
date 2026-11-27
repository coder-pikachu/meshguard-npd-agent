"""Static frontend bundle package for MeshGuard 3D Generative Studio."""

from __future__ import annotations

from pathlib import Path


def get_studio_ui_dir() -> Path:
    """Return the resolved directory containing Studio HTML, CSS, and ES module assets."""
    return Path(__file__).resolve().parent


__all__ = ["get_studio_ui_dir"]
