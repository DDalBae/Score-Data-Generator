"""Content-addressed resource access."""

from pathlib import Path
from typing import Any, Mapping

from .cas import AssetStore


def verify_live_toolchain(lock_path: Path) -> Mapping[str, Any]:
    """Load and verify the native rendering stack only when requested."""

    from .toolchain import verify_live_toolchain as _verify_live_toolchain

    return _verify_live_toolchain(lock_path)

__all__ = ["AssetStore", "verify_live_toolchain"]
