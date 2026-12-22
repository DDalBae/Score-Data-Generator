"""Explicit accepted-parent selections across real run stores; no merged journal."""
from pathlib import Path

from .contract import digest, portable_text, read_file, require, root_directory
from .source import RunSource
from .source_provenance import SOURCE_SET, origin_id, validate_source_provenance


def selections_from_roots(roots, parent_ids=None):
    """Global IDs must have exactly one accepted origin among supplied roots."""
    sources = [RunSource(root) for root in roots]
    require(len({s.root for s in sources}) == len(sources), "DUPLICATE_SOURCE_ROOT")
    if parent_ids is None:
        return [(s.root, None) for s in sources]
    require(type(parent_ids) in {list, tuple} and bool(parent_ids)
        and len(parent_ids) == len(set(parent_ids)), "DUPLICATE_REQUESTED_PARENT")
    memberships = {identity: [] for identity in parent_ids}
    for source in sources:
        for parent in source.selected:
            if parent["score_id"] in memberships:
                memberships[parent["score_id"]].append(source)
    require(all(len(sources) == 1 for sources in memberships.values()), "REQUESTED_PARENT_ORIGIN_NOT_UNIQUE")
    selected = {}
    for identity in parent_ids:
        selected.setdefault(memberships[identity][0].root, []).append(identity)
    return [(s.root, selected[s.root]) for s in sources if s.root in selected]


def parse_source_selections(value):
    require(type(value) is list and bool(value) and all(type(row) is dict
        and set(row) == {"run_root", "parent_ids"} and type(row["run_root"]) is str
        and type(row["parent_ids"]) is list and bool(row["parent_ids"])
        and all(type(i) is str for i in row["parent_ids"]) for row in value), "SOURCE_SELECTION_SCHEMA")
    return [(Path(row["run_root"]), row["parent_ids"]) for row in value]


class RunSourceSet:
    def __init__(self, selections):
        require(type(selections) in {list, tuple} and bool(selections)
            and all(type(row) in {list, tuple} and len(row) == 2 for row in selections), "SOURCE_SELECTION_SCHEMA")
        selections = [(root_directory(root), parents) for root, parents in selections]
        self.sources = [RunSource(root, parents) for root, parents in selections]
        self.snapshots = {source.root: dict(source.snapshots) for source in self.sources}
        require(len({s.root for s in self.sources}) == len(self.sources), "DUPLICATE_SOURCE_ROOT")
        ids = [p["score_id"] for s in self.sources for p in s.selected]
        require(len(ids) == len(set(ids)), "DUPLICATE_SELECTED_SOURCE_PARENT")
        self.files, self.parents, self.rows, self.origins, self.file_roots = {}, [], [], [], {}

    def collect(self, *, _capture_calculations=None):
        fingerprints = {}
        for source in self.sources:
            if _capture_calculations is None:
                source.collect()
            else:
                source.collect(_capture_calculations=_capture_calculations)
            origin = {"identity": source.identity(), "run_journal_sha256": self.snapshots[source.root]["OUTCOMES.json"],
                "parent_records": [{k: p[k] for k in ("parent_id", "source_record_sha256", "source_content_sha256")}
                    for p in source.parents]}
            origin["origin_id"] = origin_id(origin)
            self.origins.append(origin)
            for parent in source.parents:
                fingerprint = parent["semantic_fingerprint"]
                require(fingerprint not in fingerprints or fingerprints[fingerprint] == parent["split"], "CROSS_SPLIT_SEMANTIC_DUPLICATE")
                fingerprints[fingerprint] = parent["split"]
                self.parents.append({**parent, "source_origin_id": origin["origin_id"]})
            require(not self.files.keys() & source.files.keys(), "DUPLICATE_SOURCE_PAYLOAD_PATH")
            self.files.update(source.files)
            self.file_roots.update({path: source.root for path in source.files})
            self.rows.extend(source.rows)
        self.files = dict(sorted(self.files.items()))
        validate_source_provenance(self.identity(), self.parents)
        return self

    def read_payload(self, path):
        require(path in self.file_roots, "SOURCE_PAYLOAD_ORIGIN")
        return read_file(self.file_roots[path], path)

    def identity(self):
        for root, snapshot in self.snapshots.items():
            require(all(digest(read_file(root, name)) == expected for name, expected in snapshot.items()), "SOURCE_SET_CHANGED_DURING_EXPORT")
        result = {"kind": SOURCE_SET, "runs": self.origins, "selected_parent_count": len(self.parents)}
        portable_text(result)
        return result
