"""Small job ownership and a rebuildable disk index over authoritative batch runs."""
from pathlib import Path
import sqlite3

from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.filesystem.records import read_json, write_json, safe_mkdir_chain, publish_report
from score_data_generator.filesystem.safety import directory, hash_regular, IntegrityError


def require(condition, message):
    if not condition:
        raise IntegrityError("GENERATION_JOB_" + message)


def signed(value):
    return {**value, "record_sha256": canonical_sha256(value)}


def read_signed(path):
    value = read_json(path)
    digest = value.pop("record_sha256", None)
    require(digest == canonical_sha256(value), "RECORD_DIGEST")
    return value


class JobStore:
    def __init__(self, root, job, execution_binding, comparison_bindings):
        root = Path(root).absolute()
        safe_mkdir_chain(root)
        self.root, self.identity = directory(root, "generation job")
        self.owner = {"schema_version": "omr_generation_job_owner_v1", "job_id": job.job_id,
            "request": job.as_mapping(), "execution_binding": execution_binding,
            "comparison_bindings": comparison_bindings}
        path = root / "JOB.json"
        if path.exists():
            require(read_json(path) == self.owner, "IMMUTABLE_REQUEST_OR_EXECUTION_BINDING")
        else:
            require(not any(root.iterdir()), "UNOWNED_NONEMPTY_DESTINATION")
            write_json(path, self.owner)
        safe_mkdir_chain(root / "batches")
        self.check()

    def check(self):
        require(directory(self.root, "job owner")[1] == self.identity
                and read_json(self.root / "JOB.json") == self.owner, "OWNER_CHANGED")

    def batch_root(self, recipe_id, start):
        self.check()
        path = self.root / "batches" / recipe_id / f"{start:09d}"
        safe_mkdir_chain(path)
        return path

    def report(self, value):
        self.check()
        publish_report(self.root / "job_result.json", canonical_json_bytes(signed(value)))


class SelectionIndex:
    """Derived working state, never proof of a published or selected product.

    Every invocation reconstructs this index from independently checked batch
    payloads in ordinal order. SQLite cache is capped; membership does not retain
    all source fingerprints or copy full run journals into Python memory.
    """
    def __init__(self, path):
        path = self.path = Path(path)
        if path.exists() or path.is_symlink():
            hash_regular(path, "derived job index")
        self.db = sqlite3.connect(path)
        try:
            self.db.execute("PRAGMA trusted_schema=OFF")
            self.db.execute("PRAGMA cache_size=-2048")
            self.db.execute("PRAGMA temp_store=FILE")
            definitions = {
                "music": "CREATE TABLE music (fingerprint TEXT PRIMARY KEY, split TEXT, job_id TEXT, run_root TEXT, source_id TEXT)",
                "selected": "CREATE TABLE selected (recipe_index INTEGER, ordinal INTEGER, run_root TEXT, source_id TEXT, PRIMARY KEY(recipe_index, ordinal))"}
            expected = sorted([(kind, name, table, sql) for table, sql in definitions.items()
                for kind, name, sql in (("table", table, sql), ("index", "sqlite_autoindex_" + table + "_1", None))])
            schema = sorted(self.db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema").fetchall())
            # Clearing rows cannot neutralize a trigger or a weakened UNIQUE
            # constraint. Reject changed cache schema before the first mutation.
            require(not schema or schema == expected, "DERIVED_INDEX_SCHEMA_CHANGED")
            if not schema:
                for statement in definitions.values():
                    self.db.execute(statement)
            self.db.execute("DELETE FROM music")
            self.db.execute("DELETE FROM selected")
            self.db.commit()
        except BaseException:
            self.db.close()
            raise

    def winner(self, fingerprint):
        row = self.db.execute("SELECT split, job_id, run_root, source_id FROM music WHERE fingerprint=?", (fingerprint,)).fetchone()
        return None if row is None else dict(zip(("split", "job_id", "run_root", "source_id"), row))

    def remember(self, fingerprint, split, job_id, run_root, source_id, *, selection=None):
        self.db.execute("INSERT INTO music VALUES(?,?,?,?,?)", (fingerprint, split, job_id, str(run_root), source_id))
        if selection is not None:
            self.db.execute("INSERT INTO selected VALUES(?,?,?,?)", (*selection, str(run_root), source_id))
        self.db.commit()

    def write_selection(self, root):
        # At most one bounded batch's IDs are held while writing an ordinary
        # existing-export source-selection file. No all-parent list is created.
        target = root / "source-selection.json"
        temporary = root / "source-selection.pending.json"
        if temporary.exists():
            hash_regular(temporary, "interrupted selection output")
        with temporary.open("wb") as stream:
            stream.write(b"[\n")
            first = True
            cursor = self.db.execute("SELECT run_root, source_id FROM selected ORDER BY recipe_index, ordinal")
            current, ids = None, []
            def emit():
                nonlocal first
                if current is not None:
                    if not first:
                        stream.write(b",\n")
                    stream.write(canonical_json_bytes({"run_root": current, "parent_ids": ids}).rstrip())
                    first = False
            for run_root, source_id in cursor:
                if current != run_root:
                    emit()
                    current, ids = run_root, []
                ids.append(source_id)
            emit()
            stream.write(b"\n]\n")
        if target.exists():
            hash_regular(target, "previous derived selection")
        temporary.replace(target)

    def close(self):
        self.db.close()


def verify_batch_execution(result, plan, owner_execution):
    """Bind an otherwise valid batch to its immutable owning job runtime."""
    from .factory_runner import execution_binding
    require(owner_execution["resource_binding"] == plan.content["resource_binding"]
            and result.get("execution_binding") == execution_binding(plan, owner_execution["runtime_identity"]),
            "BATCH_EXECUTION_BINDING")


def verified_batch(run_root, expected_plan):
    """External/resumed bytes never inherit worker-local validated context."""
    from types import SimpleNamespace
    from score_data_generator.operations.run_records import run_observations, verified_payload_records
    from score_data_generator.execution.factory_runner import verify_success
    result, options = run_observations(run_root)
    plan = options["plan"]
    require(plan.as_mapping() == expected_plan.as_mapping(), "BATCH_PLAN_BINDING")
    completed = SimpleNamespace(plan_id=plan.plan_id,
        parents=tuple(parent for parent in plan.parents if parent["score_id"] in result["outcomes"]))
    records = verified_payload_records(run_root, completed, result)
    store = SimpleNamespace(sample_path=lambda identity: run_root / "samples" / identity)
    for parent in plan.parents:
        if parent["score_id"] in records:
            verify_success(records[parent["score_id"]], store, parent, plan.request(parent), plan,
                            result["execution_binding"]["runtime_identity"])
    return result, options, records


def product_counts(record):
    metadata = record["metadata"]
    products = [metadata, *(view["metadata"] for view in metadata.get("score_views", ()))]
    clean = sum(render["page_count"] for product in products for render in product["renders"])
    children = sum(len(product["children"]) for product in products)
    return {"accepted": 1, "clean_pages": clean, "capture_images": children,
        "score_images": clean + children, "payload_bytes": sum(row["size_bytes"] for row in record["files"])}
