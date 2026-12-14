"""Versioned general font/resource binding, independent of migration cases."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from score_data_generator.contracts import canonical_sha256
from score_data_generator.contracts.json_codec import parse_json_strict
from score_data_generator.filesystem.safety import IntegrityError, read_regular, safe_parts

PROFILE_PATH = "contracts/resources/core_v1_active_profile.json"
PROFILE_VERSION = "core-v1-existing-builtin-fonts-1"


@dataclass(frozen=True)
class ActiveProfile:
    repository: Path
    declaration: dict
    rows: tuple[dict, ...]
    host_profile: str | None = None

    @property
    def profile_id(self) -> str:
        identity = self.declaration if self.host_profile is None else {
            "declaration": self.declaration, "host_profile": self._host_binding()}
        return "active-resource-sha256-" + canonical_sha256(identity)

    def _host_binding(self):
        from score_data_generator.contracts.host_profile import host_binding
        return host_binding(self.host_profile, self.declaration["toolchain_lock_sha256"], self.declaration["text_policy"])

    def execution_binding(self) -> dict:
        return {"profile_id": self.profile_id,
            "resource_membership_sha256": self.declaration["resource_membership_sha256"],
            "toolchain_lock_sha256": self.declaration["toolchain_lock_sha256"],
            "font_candidates": self.declaration["candidate_fonts"],
            "text_policy": self.declaration["text_policy"],
            "qualification_policy": self.declaration["qualification_policy"],
            "provider_policy": self.declaration["provider_policy"],
            **({"host_profile": self._host_binding()} if self.host_profile is not None else {})}

    def cache_binding(self) -> dict:
        """Physical cache identity is independent of a scene's font selection."""
        return {"resource_membership_sha256": self.declaration["resource_membership_sha256"],
            "toolchain_lock_sha256": self.declaration["toolchain_lock_sha256"]}


def _locked_json(repository: Path, path: str, digest: str) -> dict:
    payload = read_regular(repository / path, "active resource lock")[0]
    normalized = payload.replace(b"\r\n", b"\n")
    if b"\r" in normalized or hashlib.sha256(normalized).hexdigest() != digest:
        raise IntegrityError("active source lock identity differs: " + path)
    return parse_json_strict(payload)


def load_profile(repository: Path, *, host_profile: str | None = None) -> ActiveProfile:
    """Read only active binding and immutable asset/toolchain locks, no reference."""
    repository = repository.resolve(strict=True)
    declaration = parse_json_strict(read_regular(repository / PROFILE_PATH, "active resource profile")[0])
    required = {"schema_version", "profile_version", "authority_scope", "asset_lock_sha256",
        "asset_decisions_sha256", "toolchain_lock_sha256", "resource_selector",
        "resource_membership_sha256", "source_bundle_id", "logical_entries", "source_blobs",
        "candidate_fonts", "text_policy", "qualification_policy", "provider_policy", "package_kind", "cas_mutation"}
    if set(declaration) != required or declaration["schema_version"] != "omr_active_resource_profile_v1":
        raise IntegrityError("unsupported active resource profile schema")
    if declaration["profile_version"] != PROFILE_VERSION or declaration["cas_mutation"] != "FORBID":
        raise IntegrityError("active resource policy version differs")
    if declaration["resource_selector"] != "verovio.resource:":
        raise IntegrityError("unsupported active membership selector")
    asset_lock = _locked_json(repository, "assets/ASSET_LOCK.json", declaration["asset_lock_sha256"])
    policy = _locked_json(repository, "assets/ASSET_DECISIONS.json", declaration["asset_decisions_sha256"])
    _locked_json(repository, "assets/TOOLCHAIN_LOCK.json", declaration["toolchain_lock_sha256"])
    entries = asset_lock["entries"]
    if (asset_lock.get("schema_version") != "public_verovio_resources_1"
            or policy.get("schema_version") != "public_asset_policy_1"
            or policy.get("selector") != declaration["resource_selector"]
            or policy.get("allowed_class") != "VERIFIED_REDISTRIBUTABLE"
            or not all(r["classification"] == policy["allowed_class"] for r in entries)):
        raise IntegrityError("public resource approval differs")
    fields = ("asset_id", "logical_path", "sha256", "size_bytes", "cas_relpath")
    selected = [row for row in entries if row["asset_id"].startswith(declaration["resource_selector"])]
    rows = tuple(sorted(({field: row[field] for field in fields} for row in selected),
        key=lambda row: tuple(row[field] for field in fields)))
    if canonical_sha256(list(rows)) != declaration["resource_membership_sha256"]:
        raise IntegrityError("active resource membership differs")
    if len(rows) != declaration["logical_entries"] or len({row["sha256"] for row in rows}) != declaration["source_blobs"]:
        raise IntegrityError("active resource count differs")
    paths = set()
    identifiers = {row["asset_id"] for row in entries}
    if (len(identifiers) != len(entries)
            or identifiers != {r["asset_id"] for r in selected} | set(policy["companions"])
            or set(policy["companions"]) != {m for r in selected for m in r["metadata_companion_ids"]}):
        raise IntegrityError("resource companion inventory differs")
    for source, row in zip(sorted(selected, key=lambda row: tuple(row[field] for field in fields)), rows):
        parts = safe_parts(row["logical_path"], "resource logical path")
        key = tuple(part.casefold() for part in parts)
        if key in paths or source["classification"] != "VERIFIED_REDISTRIBUTABLE":
            raise IntegrityError("duplicate or unqualified resource")
        paths.add(key)
        if safe_parts(row["cas_relpath"], "resource CAS path") != (row["sha256"][:2], row["sha256"]):
            raise IntegrityError("resource CAS identity differs")
        if not set(source["metadata_companion_ids"]) <= identifiers:
            raise IntegrityError("resource permission dependency is missing")
    if any(key[:i] in paths for key in paths for i in range(1, len(key))):
        raise IntegrityError("resource file/directory collision")
    for font_id, font in declaration["candidate_fonts"].items():
        matches = [row for row in rows if row["logical_path"] == font["family"] + ".xml"]
        if font_id != font["family"].lower() or len(matches) != 1 or matches[0]["sha256"] != font["manifest_sha256"]:
            raise IntegrityError("candidate font manifest binding differs")
    text = declaration["text_policy"]
    from .text_policy import validate_text_policy
    try:
        validate_text_policy(text)
    except ValueError as exc:
        raise IntegrityError("active text rendering policy differs") from exc
    matches = [row for row in rows if row["logical_path"] == text["logical_path"]]
    if (text["profile"] != "bundled-liberation-latin-outlines-v1" or text["system_fonts"] != "FORBID"
        or len(matches) != 1 or matches[0]["sha256"] != text["sha256"]):
        raise IntegrityError("text outline resource binding differs")
    if host_profile is not None:
        from score_data_generator.contracts.host_profile import host_binding
        host_binding(host_profile, declaration["toolchain_lock_sha256"], text)
    return ActiveProfile(repository, declaration, rows, host_profile)
