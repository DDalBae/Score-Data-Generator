"""Exclusive HTML publication shared by single-run inspection and its hub."""
import os
import stat

from score_data_generator.filesystem.safety import absolute, directory, identity, is_reparse, require, safe_parts


def prepare_inspection_output(output_roots, destination):
    roots = [directory(absolute(root, "inspection run root"), "inspection run root") for root in output_roots]
    require(bool(roots) and len({root for root, _ in roots}) == len(roots), "inspection run roots must be distinct")
    destination = absolute(destination, "inspection destination")
    safe_parts(destination.name, "inspection destination filename")
    require(destination.suffix.lower() == ".html", "inspection destination must end in .html")
    parent, parent_identity = directory(destination.parent, "inspection destination parent")
    destination = parent / destination.name
    for root, _ in roots:
        for protected in (root / "samples", root / ".staging", root / "staging"):
            require(not destination.is_relative_to(protected), "inspection cannot modify a payload directory")
    require(not destination.exists() and not destination.is_symlink(), "inspection destination already exists")
    return roots, destination, parent_identity


def write_inspection_output(body, roots, destination, parent_identity):
    payload = body.encode("utf-8")
    for root, root_identity in roots:
        require(directory(root, "inspection run root")[1] == root_identity, "inspection run root changed")
    parent = destination.parent
    require(directory(parent, "inspection destination parent")[1] == parent_identity, "inspection destination parent changed")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(destination, flags, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and not is_reparse(info), "inspection destination must be regular")
        require(directory(parent, "inspection destination parent")[1] == parent_identity, "inspection parent changed during create")
        stream.write(payload)
    require(identity(destination.lstat()) == identity(info), "inspection destination changed")
    return destination
