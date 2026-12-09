"""Read the published Android release manifest from disk.

The manifest is written by the deploy script next to the served APK files and
contains ``version_code``, ``version_name``, ``apk_url`` and ``sha256``.
"""

import json
from pathlib import Path

from app.config import settings


def manifest_path() -> Path:
    """Path to the release manifest (relative to the working directory)."""
    return Path(settings.release_manifest)


def load_release() -> dict | None:
    """Return the parsed release manifest, or None when it is unavailable."""
    path = manifest_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("apk_url"):
        return None
    return data
