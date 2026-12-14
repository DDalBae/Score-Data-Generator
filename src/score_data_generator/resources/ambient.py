"""Check local-only ambient files. These files never enter the score font cache."""
import hashlib
from pathlib import Path

from score_data_generator.contracts.host_profile import AMBIENT_PINS, host_binding
from score_data_generator.filesystem.safety import read_regular
from .text_policy import TEXT_POLICY


def verify_ambient(lock, lock_bytes, host_profile=None):
    rows = [(row["path"], row["size_bytes"], row["sha256"]) for row in lock["ambient_host_dependencies"]]
    result = {"ambient_dependency_count": len(rows)}
    if host_profile is not None:
        base_digest = hashlib.sha256(lock_bytes.replace(b"\r\n", b"\n")).hexdigest()
        result["host_profile"] = host_binding(host_profile, base_digest, TEXT_POLICY)
        if [path for path, _, _ in rows] != [path for path, _, _ in AMBIENT_PINS]:
            raise ValueError("HOST_PROFILE_AMBIENT_MEMBERSHIP")
        rows = AMBIENT_PINS
    for location, size, digest in rows:
        path = Path(location)
        payload = read_regular(path, "pinned ambient host dependency")[0]
        if len(payload) != size or hashlib.sha256(payload).hexdigest() != digest:
            raise RuntimeError(f"ambient host dependency differs: {path}")
    return result
