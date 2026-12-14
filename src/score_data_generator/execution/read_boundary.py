"""Deny known oracle/output and frozen/CAS reads in the active producer process.

This audit guard is a reproducibility assertion, not an operating-system sandbox.
Reference consumption happens only in the separate evaluator process/caller.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from score_data_generator.filesystem.locations import extra_roots


def install_producer_read_boundary(repository_root: Path, cas_root: Path,
                                   frozen_root: Path) -> None:
    denied = tuple(os.path.normcase(str(path.resolve())) for path in (
        cas_root, frozen_root, repository_root / "tests", repository_root / "oracles",
        repository_root / "fixtures", repository_root / "contracts/references",
        repository_root / "contracts/oracles",
    ))

    def audit(event, args):
        if event != "open" or not args or isinstance(args[0], int):
            return
        try:
            path = os.path.normcase(str(Path(os.fsdecode(args[0])).resolve()))
        except (TypeError, ValueError):
            return
        for root in denied:
            if path == root or path.startswith(root + os.sep):
                raise PermissionError("ACTIVE_PRODUCER_REFERENCE_READ_FORBIDDEN")

    sys.addaudithook(audit)


def install_general_read_boundary(repository_root: Path) -> None:
    """Everyday producer needs no oracle/CAS/frozen path arguments or payloads.

    Known local protected locations and repository compatibility fixtures are
    denied even if present. Native resources must be supplied pre-materialized.
    This remains an audit assertion, not an OS security sandbox.
    """
    install_producer_read_boundary(repository_root, repository_root.parent / "omr_assets/sha256",
        repository_root.parent / "class_omr_v8")
    extra = tuple(os.path.normcase(str(path.resolve())) for path in (
        *extra_roots(),
        repository_root / "contracts/capture", repository_root / "contracts/results",
        repository_root / "src/score_data_generator/reference",
    ))

    def audit(event, args):
        if event != "open" or not args or isinstance(args[0], int):
            return
        try:
            path = os.path.normcase(str(Path(os.fsdecode(args[0])).resolve()))
        except (TypeError, ValueError):
            return
        if (any(part.casefold() in {"class_omr_v8", "omr_assets"} for part in Path(path).parts)
                or any(path == root or path.startswith(root + os.sep) for root in extra)):
            raise PermissionError("GENERAL_PRODUCER_MIGRATION_READ_FORBIDDEN")

    sys.addaudithook(audit)
