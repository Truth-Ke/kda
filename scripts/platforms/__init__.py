"""Backend factory.

One platform exists in the first version. A new platform adds one module and
one branch here; no plugin registry.
"""

from .base import EnvironmentSnapshot, PlatformBackend, ProfileResult, ProfileSpec
from .metax import MetaXBackend


def get_backend(name: str) -> PlatformBackend:
    if name == "metax":
        return MetaXBackend()
    raise ValueError(f"Unsupported platform: {name}")


__all__ = [
    "EnvironmentSnapshot",
    "PlatformBackend",
    "ProfileResult",
    "ProfileSpec",
    "MetaXBackend",
    "get_backend",
]
