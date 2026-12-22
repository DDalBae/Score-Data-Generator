"""Bounded worker input and in-flight scheduling over indexed accepted sources."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from score_data_generator.dataset.contract import canonical_digest, digest, read_file, require
from score_data_generator.dataset.capture_source import referenced_paths
from score_data_generator.dataset.index import CaptureBindingsIndex
from score_data_generator.contracts.json_codec import parse_json_strict


@dataclass
class CaptureWorkSource:
    """One front parent and, when requested, its clean backside dependencies."""
    root: Path
    parents: list
    rows: list
    files: dict
    sources: list
    capture_index: object
    source_identity: dict
    donor_roots: dict | None = None

    def __post_init__(self):
        from score_data_generator.dataset.validation_session import ValidationSession
        self.file_roots = {path: self.root for path in self.files}
        if self.donor_roots:
            self.file_roots.update(self.donor_roots)
        # One immutable parent input in one worker operation. Page-local payload
        # sessions still re-read/hash their files; only calculations keyed by
        # complete actual source bytes share this bounded, nonpersisted scope.
        self.validation_session = ValidationSession()

    def read_payload(self, path):
        require(path in self.files, "CAPTURE_WORK_INPUT_MEMBERSHIP")
        return read_file(self.file_roots[path], path)

    def identity(self):
        # Keep the producer's actual algorithms at the independent sample join.
        return deepcopy(self.source_identity)


class CaptureWorkCatalog:
    def __init__(self, source, provenance, workspace, binding_sha256):
        self.source, self.workspace, self.binding = source, Path(workspace), binding_sha256
        self.provenance = provenance
        self.capture_index = CaptureBindingsIndex(provenance, source.parents)
        self.parents = {p["parent_id"]: p for p in source.parents}
        self.clean_rows = defaultdict(list)
        for row in source.rows:
            if row["sample_id"] == row["clean_parent_id"]:
                self.clean_rows[row["parent_id"]].append(row)
        self.origins = {}
        for store in source.sources:
            for parent in store.selected:
                self.origins[parent["score_id"]] = (store, parent)
        self.references = {}

    def _donor_inputs(self, parent_id):
        """Resolve selected P3 donors from the admitted, complete source catalog.

        The worker receives only their clean rows and required payload
        descriptors.  No caller-supplied path becomes a donor authority.
        """
        if not any("show_through" in slot.get("optics", {}).get("appearance", {})
                for slot in self.capture_index.slots.values()):
            return []
        from .show_through_selection import resolve_show_through
        pages = self.capture_index.clean_by_parent.get(parent_id, ())
        plan = self.provenance["capture_plan"]
        selected = {page["sample_id"]: page for page in plan["pages"]}
        by_parent = defaultdict(dict)
        for sample_id in pages:
            front_row = next(row for row in self.clean_rows[parent_id] if row["sample_id"] == sample_id)
            page = selected[sample_id]
            for slot_id in page.get("capture_ids", self.capture_index.slots):
                slot = self.capture_index.slots[slot_id]
                if "show_through" not in slot.get("optics", {}).get("appearance", {}):
                    continue
                _, donor_row = resolve_show_through(self.source, front_row, slot)
                by_parent[donor_row["parent_id"]][donor_row["sample_id"]] = donor_row
        donors = []
        for donor_parent_id in sorted(by_parent):
            donor_parent = self.parents[donor_parent_id]
            rows = [by_parent[donor_parent_id][key] for key in sorted(by_parent[donor_parent_id])]
            paths = referenced_paths([donor_parent], rows)
            store, producer_parent = self.origins[donor_parent_id]
            require(all(self.source.file_roots[path] == store.root for path in paths),
                    "CAPTURE_WORK_DONOR_ORIGIN")
            donors.append({"source_root": str(store.root), "parent": donor_parent, "rows": rows,
                "files": [self.source.files[path] for path in sorted(paths)],
                "producer_parent": producer_parent, "resource_binding": store.plan["resource_binding"],
                "outcome_metadata": store.result["outcomes"][donor_parent_id]["metadata"]})
        return donors

    def reference(self, parent_id):
        """Write a parent's small metadata input once, never the whole corpus."""
        if parent_id in self.references:
            return self.references[parent_id]
        from .capture_journal import write_record
        from score_data_generator.filesystem.records import safe_mkdir_chain
        from score_data_generator.contracts import canonical_json_bytes
        parent, rows = self.parents[parent_id], self.clean_rows[parent_id]
        paths = referenced_paths([parent], rows)
        store, producer_parent = self.origins[parent_id]
        require(all(self.source.file_roots[path] == store.root for path in paths),
                "CAPTURE_WORK_PARENT_ORIGIN")
        value = {"schema_version": "capture_worker_parent_v3", "binding_sha256": self.binding,
            "source_root": str(store.root), "parent": parent, "rows": rows,
            "files": [self.source.files[path] for path in sorted(paths)],
            "producer_parent": producer_parent, "resource_binding": store.plan["resource_binding"],
            "outcome_metadata": store.result["outcomes"][parent_id]["metadata"],
            "capture_bindings": self.capture_index.for_parent(parent_id).as_mapping()}
        donors = self._donor_inputs(parent_id)
        value["donors"] = donors
        origin_ids = {p["source_origin_id"] for p in [parent, *(d["parent"] for d in donors)]}
        value["source_identity"] = {"kind": "accepted_run_source_set_v1",
            "runs": [self.capture_index.origins[key] for key in sorted(origin_ids)]}
        path = self.workspace / "inputs" / (parent_id + ".json")
        safe_mkdir_chain(path.parent)
        if not path.exists():
            write_record(path, value)
        data = read_file(self.workspace, path.relative_to(self.workspace).as_posix())
        require(data == canonical_json_bytes({**value, "record_sha256": canonical_digest(value)}),
                "CAPTURE_WORK_INPUT_CHANGED")
        reference = (path.relative_to(self.workspace).as_posix(), digest(data), len(data))
        self.references[parent_id] = reference
        return reference


_WORKER = None
_PARENT = None


def initialize_task_worker(shared_bytes, limit, workspace, binding_sha256, source_sha256):
    from .capture_tasks import initialize_budget
    global _WORKER, _PARENT
    initialize_budget(shared_bytes, limit)
    _WORKER = Path(workspace), binding_sha256, source_sha256
    _PARENT = None


def _source(reference):
    global _PARENT
    require(_WORKER is not None, "CAPTURE_WORKER_NOT_INITIALIZED")
    workspace, binding, source_sha = _WORKER
    path, expected, size = reference
    # Re-read and hash at every task boundary; path/mtime or a prior success is
    # never authority. Parsing may reuse only this exact immutable byte value.
    data = read_file(workspace, path)
    require(len(data) == size and digest(data) == expected, "CAPTURE_WORK_INPUT_CONTENT")
    if _PARENT is not None and _PARENT[0] == expected:
        return _PARENT[1]
    value = parse_json_strict(data)
    fields = {"schema_version", "binding_sha256", "source_root", "parent", "rows",
        "files", "producer_parent", "resource_binding", "outcome_metadata", "capture_bindings", "record_sha256"}
    version = value.get("schema_version")
    require(version == "capture_worker_parent_v3" and set(value) == fields | {"donors", "source_identity"}
        and value["binding_sha256"] == binding
        and value["record_sha256"] == canonical_digest({k: v for k, v in value.items() if k != "record_sha256"}),
        "CAPTURE_WORK_INPUT_BINDING")
    require(type(value["donors"]) is list, "CAPTURE_WORK_DONOR_INPUT")
    parent_id = value["parent"]["parent_id"]
    require(value["producer_parent"]["score_id"] == parent_id
        and all(row["parent_id"] == parent_id and row["sample_id"] == row["clean_parent_id"] for row in value["rows"]),
        "CAPTURE_WORK_PARENT_SCOPE")
    root = Path(value["source_root"])
    store = SimpleNamespace(root=root, selected=[value["producer_parent"]],
        plan={"resource_binding": value["resource_binding"]},
        result={"outcomes": {parent_id: {"metadata": value["outcome_metadata"]}}})
    files = {item["path"]: item for item in value["files"]}
    require(len(files) == len(value["files"]), "CAPTURE_WORK_FILE_DUPLICATE")
    index = CaptureBindingsIndex.from_mapping(value["capture_bindings"], source_sha256=source_sha)
    require(index.parent_id == parent_id, "CAPTURE_WORK_PARENT_SCOPE")
    parents, rows, stores = [value["parent"]], list(value["rows"]), [store]
    donor_roots = {}
    for donor in value["donors"]:
        require(type(donor) is dict and set(donor) == {"source_root", "parent", "rows", "files",
            "producer_parent", "resource_binding", "outcome_metadata"}, "CAPTURE_WORK_DONOR_INPUT")
        donor_id = donor["parent"]["parent_id"]
        require(donor_id != parent_id and donor_id not in {p["parent_id"] for p in parents}
            and donor["producer_parent"]["score_id"] == donor_id
            and type(donor["rows"]) is list and bool(donor["rows"])
            and all(row["parent_id"] == donor_id and row["sample_id"] == row["clean_parent_id"]
                and row["roles"]["transform"] is None for row in donor["rows"]),
            "CAPTURE_WORK_DONOR_SCOPE")
        require(len({row["sample_id"] for row in donor["rows"]}) == len(donor["rows"]),
            "CAPTURE_WORK_DONOR_ROW_DUPLICATE")
        donor_files = {item["path"]: item for item in donor["files"]}
        require(len(donor_files) == len(donor["files"])
            and not donor_files.keys() & files.keys()
            and referenced_paths([donor["parent"]], donor["rows"]) <= donor_files.keys(),
            "CAPTURE_WORK_DONOR_FILES")
        donor_root = Path(donor["source_root"])
        parents.append(donor["parent"])
        rows.extend(donor["rows"])
        stores.append(SimpleNamespace(root=donor_root, selected=[donor["producer_parent"]],
            plan={"resource_binding": donor["resource_binding"]},
            result={"outcomes": {donor_id: {"metadata": donor["outcome_metadata"]}}}))
        files.update(donor_files)
        donor_roots.update({path: donor_root for path in donor_files})
    require(len({row["sample_id"] for row in rows}) == len(rows), "CAPTURE_WORK_ROW_DUPLICATE")
    identity = value["source_identity"]
    require(type(identity) is dict and set(identity) == {"kind", "runs"}
        and identity["kind"] == "accepted_run_source_set_v1"
        and type(identity["runs"]) is list
        and all(type(row) is dict and type(row.get("origin_id")) is str for row in identity["runs"]),
        "CAPTURE_WORK_ORIGIN_IDENTITY")
    origins = {row["origin_id"]: row for row in identity["runs"]}
    require(len(origins) == len(identity["runs"])
        and set(origins) == {p["source_origin_id"] for p in parents}
        and all(origins.get(key) == row for key, row in index.origins.items()),
        "CAPTURE_WORK_ORIGIN_IDENTITY")
    source = CaptureWorkSource(root, parents, rows, files, stores, index, identity, donor_roots)
    _PARENT = expected, source
    return source


def compute_page_key(reference, sample_id, jobs, *, _capture_calculations=None):
    from .capture_tasks import compute_page
    from score_data_generator.dataset.validation_session import source_validation_scope
    source = _source(reference)
    rows = {row["sample_id"]: row for row in source.rows}
    require(sample_id in rows and sample_id in source.capture_index.clean, "CAPTURE_WORK_PAGE_MEMBERSHIP")
    selected = [(ordinal, source.capture_index.slots[slot]) for ordinal, slot in jobs]
    workspace, binding, _ = _WORKER
    session = source.validation_session
    before = dict(session.counters)
    if _capture_calculations is not None:
        _capture_calculations.transfer_voicing_calculations(session)
    with source_validation_scope(session):
        result = compute_page(source, rows[sample_id], selected, workspace, binding, None)
    result['source_validation_cache'] = {
        'scope': 'EXACT_ACTUAL_SOURCE_BYTES_WITHIN_ONE_WORKER_PARENT',
        'max_bytes': session.max_bytes, 'max_entries': session.max_entries,
        'retained_bytes': session.retained_bytes,
        'delta': {k: v-before.get(k, 0) for k, v in session.counters.items()},
    }
    return result


def bounded_page_results(pool, arguments, *, max_in_flight, observation=None):
    """Submit a finite window and refill after completion, without head blocking.

    Callers publish in canonical ordinal order, independent of completion order.
    """
    from concurrent.futures import wait, FIRST_COMPLETED
    require(type(max_in_flight) is int and 1 <= max_in_flight <= 8, "CAPTURE_IN_FLIGHT_BOUND")
    pending = set()
    iterator = iter(arguments)
    exhausted = False
    while pending or not exhausted:
        while len(pending) < max_in_flight and not exhausted:
            try:
                args = next(iterator)
            except StopIteration:
                exhausted = True
                break
            pending.add(pool.submit(compute_page_key, *args))
            if observation is not None:
                observation["peak_in_flight"] = max(observation.get("peak_in_flight", 0), len(pending))
                observation["submitted_page_tasks"] = observation.get("submitted_page_tasks", 0) + 1
        if pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                yield future.result()
