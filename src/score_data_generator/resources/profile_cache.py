"""Read-only CAS to verified task cache; no historical case authority imports."""
from __future__ import annotations

import hashlib
from pathlib import Path

from score_data_generator.contracts import canonical_sha256
from score_data_generator.filesystem.locations import protected_output_roots
from score_data_generator.filesystem.records import read_json, safe_mkdir_chain, write_json
from score_data_generator.filesystem.safety import IntegrityError, directory, files, read_regular, validate_external_root
from score_data_generator.resources.profile import ActiveProfile


def verify_cache(profile: ActiveProfile, cache_root: Path) -> Path:
    directory(cache_root, "active cache root")
    owner = read_json(cache_root / "RESOURCE_CACHE.json")
    # Preparation records its active-profile provenance. Reuse is governed by
    # physical membership/toolchain, while every new plan binds and verifies its
    # current candidate/qualification policy separately. Font policy changes do
    # not change these already-verified resource bytes.
    if {key: owner.get(key) for key in profile.cache_binding()} != profile.cache_binding():
        raise IntegrityError("cache physical binding differs")
    resource_root = cache_root / "resources"
    expected = {row["logical_path"]: (row["sha256"], row["size_bytes"]) for row in profile.rows}
    actual = {}
    for path in files(resource_root):
        payload = read_regular(path, "cached resource")[0]
        actual[path.relative_to(resource_root).as_posix()] = (hashlib.sha256(payload).hexdigest(), len(payload))
    if actual != expected or {path.name for path in cache_root.iterdir()} != {"RESOURCE_CACHE.json", "resources"}:
        raise IntegrityError("cached resource tree differs")
    return resource_root


def wheel_resources() -> Path:
    """Locate installed data without importing the native extension."""
    from importlib.metadata import distribution
    dist = distribution("verovio")
    if dist.version != "6.2.1":
        raise IntegrityError("Expected verovio==6.2.1")
    path = Path(dist.locate_file("verovio/data")).absolute()
    return directory(path, "Verovio wheel data")[0]


def prepare_cache(profile: ActiveProfile, cas_root: Path | None, cache_root: Path) -> Path:
    """Verify each declared resource before writing, then read back the new cache."""
    wheel = cas_root is None
    source = wheel_resources() if wheel else directory(cas_root, "CAS root")[0]
    root = validate_external_root(cache_root, (*protected_output_roots(profile.repository),
                                  source.parent if wheel else source))
    if root.exists() and any(root.iterdir()):
        return verify_cache(profile, root)
    cached = {}
    for row in profile.rows:
        if wheel or row["sha256"] not in cached:
            relative = row["logical_path" if wheel else "cas_relpath"]
            payload = read_regular(source / relative, "source resource")[0]
            if hashlib.sha256(payload).hexdigest() != row["sha256"] or len(payload) != row["size_bytes"]:
                raise IntegrityError("Resource content differs: " + relative)
            cached[row["sha256"]] = payload
        elif len(cached[row["sha256"]]) != row["size_bytes"]:
            raise IntegrityError("duplicate source size differs")
    safe_mkdir_chain(root)
    write_json(root / "RESOURCE_CACHE.json", profile.execution_binding())
    resource_root = root / "resources"
    safe_mkdir_chain(resource_root)
    for row in profile.rows:
        path = resource_root / row["logical_path"]
        safe_mkdir_chain(path.parent)
        with path.open("xb") as stream:
            stream.write(cached[row["sha256"]])
        payload = read_regular(path, "resource readback")[0]
        if hashlib.sha256(payload).hexdigest() != row["sha256"] or len(payload) != row["size_bytes"]:
            raise IntegrityError("resource readback differs")
    return verify_cache(profile, root)


def verify_native(profile: ActiveProfile) -> dict:
    from score_data_generator.resources.toolchain import verify_live_toolchain
    from importlib.metadata import version
    result = dict(verify_live_toolchain(profile.repository / "assets/TOOLCHAIN_LOCK.json", host_profile=profile.host_profile))
    # Pillow is part of general raster/degradation truth, not just a convenience.
    expected = read_json(profile.repository / "assets/TOOLCHAIN_LOCK.json")["pillow"]["version"]
    if version("Pillow") != expected:
        raise IntegrityError("Pillow differs from the verified toolchain")
    result["pillow"] = expected
    result["svgpathtools"] = version("svgpathtools")
    result["numpy"] = version("numpy")
    for package, key, pinned in (("fonttools", "fonttools", "4.60.1"),
                                 ("Brotli", "brotli", "1.2.0")):
        if version(package) != pinned:
            raise IntegrityError(f"{package} differs from the bound text-outline runtime")
        result[key] = pinned
    result["identity"] = canonical_sha256(result)
    from score_data_generator.contracts.host_profile import validate_host_runtime
    validate_host_runtime(profile.execution_binding(), result)
    return result
