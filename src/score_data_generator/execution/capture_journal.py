"""Bounded capture transactions bound to exact input, code and runtime."""
from importlib import metadata
from pathlib import Path
import platform
import uuid

from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.dataset.contract import canonical_digest, digest, read_file, read_json, require


def code_binding():
    root = Path(__file__).resolve().parents[1]
    return {"source_sha256": canonical_digest({p.relative_to(root).as_posix(): digest(p.read_bytes())
        for p in sorted(root.rglob("*.py"))}), "python": platform.python_version(),
        "runtime": {name: _version(name) for name in ("numpy", "Pillow", "resvg-py")}}


def _version(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "UNAVAILABLE"


def write_record(path, value):
    record = {**value, "record_sha256": canonical_digest(value)}
    temporary = path.with_name(path.name + ".pending-" + uuid.uuid4().hex)
    with temporary.open("xb") as stream:
        stream.write(canonical_json_bytes(record))
        stream.flush()
        import os
        os.fsync(stream.fileno())
    require(not path.exists(), "CAPTURE_JOURNAL_RECORD_EXISTS")
    temporary.rename(path)
    return record


def read_record(root, name):
    record = read_json(root, name)
    require(record.get("record_sha256") == canonical_digest({k: v for k, v in record.items()
        if k != "record_sha256"}), "CAPTURE_JOURNAL_RECORD_DIGEST")
    return record


class CaptureJournal:
    def __init__(self, output, binding, *, resume):
        self.root = output.with_name(output.name + ".capture-work")
        self.binding = binding
        if self.root.exists():
            require(resume, "CLEAN_CAPTURE_WORKSPACE_EXISTS")
            record = read_record(self.root, "REQUEST.json")
            require(record["binding"] == binding, "CAPTURE_RESUME_BINDING_CHANGED")
        else:
            require(not resume or not output.exists(), "CAPTURE_RESUME_JOURNAL_MISSING")
            self.root.mkdir()
            write_record(self.root / "REQUEST.json", {"schema_version": "omr_capture_journal_v1", "binding": binding})
        self.stage = self.root / "product"
        (self.root / "children").mkdir(exist_ok=True)
        (self.root / "attempts").mkdir(exist_ok=True)

    def completed(self, ordinal, *, verify_payloads=True):
        directory = self.root / "children" / f"{ordinal:06d}"
        if not directory.exists():
            return None
        record = read_record(directory, "CHILD.json")
        require(record["ordinal"] == ordinal and record["binding_sha256"] == canonical_digest(self.binding),
                "CAPTURE_RESUME_CHILD_BINDING")
        for item in record["files"] if verify_payloads else ():
            payload = read_file(directory, item["name"])
            require(len(payload) == item["size_bytes"] and digest(payload) == item["sha256"],
                    "CAPTURE_RESUME_CHILD_CONTENT")
        return record

    def terminal(self, output):
        terminal = read_record(self.root, "TERMINAL.json")
        require(terminal["binding_sha256"] == canonical_digest(self.binding)
            and digest(read_file(output, "CAPTURE.json")) == terminal["capture_sha256"], "CAPTURE_RESUME_TERMINAL_BINDING")

    def finish(self, capture_bytes):
        path = self.root / "TERMINAL.json"
        if path.exists():
            require(read_record(self.root, "TERMINAL.json")["capture_sha256"] == digest(capture_bytes),
                "CAPTURE_RESUME_TERMINAL_BINDING")
        else:
            write_record(path, {"binding_sha256": canonical_digest(self.binding), "capture_sha256": digest(capture_bytes)})
