"""One bounded payload writer and verified-page owner for capture products."""
from score_data_generator.dataset.contract import digest, relative, require, read_file
from .clean_capture_page import load_verified_clean_page


class CaptureProductBuilder:
    def __init__(self, stage, source, dataset, rows, files, max_payload_bytes):
        self.stage, self.source, self.dataset = stage, source, dataset
        self.rows, self.files = rows, files
        self.max_payload_bytes = max_payload_bytes
        self.byte_count = sum(item["size_bytes"] for item in files.values())
        self._page = None
        self.page_admission_count = 0

    def verified_page(self, sample_id):
        """Keep at most one exact admitted page; callers may retain another."""
        if self._page is None or self._page.row["sample_id"] != sample_id:
            row = self.dataset.by_id.get(sample_id)
            require(row is not None and row["sample_id"] == row["clean_parent_id"],
                    "CLEAN_CAPTURE_SELECTED_PAGE_MISSING")
            self._page = load_verified_clean_page(self.source, self.dataset, row)
            self.page_admission_count += 1
        return self._page

    def add_payload(self, path, data, *, media_type=None):
        require(path not in self.files, "CLEAN_CAPTURE_PAYLOAD_COLLISION")
        target = relative(self.stage, path)
        require(self.byte_count + len(data) <= self.max_payload_bytes, "CLEAN_CAPTURE_PAYLOAD_BUDGET")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            require(read_file(self.stage, path) == data, "CAPTURE_RESUME_STAGED_PAYLOAD_CHANGED")
        else:
            with target.open("xb") as stream:
                stream.write(data)
        self.byte_count += len(data)
        self.files[path] = {"path": path, "size_bytes": len(data), "sha256": digest(data),
            "media_type": media_type or ("image/png" if path.endswith(".png") else "application/json")}
