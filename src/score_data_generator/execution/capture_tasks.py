"""Page-local worker tasks; complete children become durable only after readback."""
from copy import deepcopy
from pathlib import Path
import time
import uuid

from score_data_generator.dataset.contract import MASK_ROLES, canonical_digest, digest, read_file, require
from score_data_generator.dataset.capture_source import SourceDataset
from .capture_journal import write_record

_BUDGET = None
_LIMIT = None


def _loaded_native_modules():
    import sys
    return {name for name, module in tuple(sys.modules.items())
        if (name == "verovio" or name.startswith("verovio.")) and module is not None}


def initialize_budget(shared_bytes, limit):
    global _BUDGET, _LIMIT
    _BUDGET, _LIMIT = shared_bytes, limit


def _claim_payload_bytes(amount):
    require(_BUDGET is not None, "CAPTURE_WORKER_BUDGET_MISSING")
    with _BUDGET.get_lock():
        require(_BUDGET.value + amount <= _LIMIT, "CLEAN_CAPTURE_PAYLOAD_BUDGET")
        _BUDGET.value += amount


def clean_binding(source, dataset, row, *, producer_parent=None):
    from score_data_generator.dataset.views_graph import selected_view
    source_parent = dataset.parents[row["parent_id"]]
    view = selected_view(source_parent, row.get("view_id"))
    if producer_parent is None:
        source_root = source.file_roots[row["roles"]["image"]]
        store = next(s for s in source.sources if s.root == source_root)
        producer_parent = next(p for p in store.selected if p["score_id"] == row["parent_id"])
    return {**{k: row[k] for k in ("sample_id", "parent_id", "font_id", "page_id", "page_no")},
        "view_id": row.get("view_id", "full_score"), "clean_image_sha256": source.files[row["roles"]["image"]]["sha256"],
        "clean_roles_sha256": canonical_digest({k: source.files[v]["sha256"] if v else None for k, v in row["roles"].items()}),
        "source_semantic_sha256": source.files[source_parent["semantic"]]["sha256"],
        "view_semantic_sha256": source.files[view["semantic"]]["sha256"],
        "paired_capture_seeds": producer_parent["paired_capture_seeds"]}


def child_row(clean_row, parent, slot, child):
    from score_data_generator.dataset.source import RunSource
    prefix = "samples/" + clean_row["parent_id"] + "/"
    if clean_row.get("view_id", "full_score") != "full_score":
        prefix += "views/" + clean_row["view_id"] + "/"
    prefix += child["directory"]
    roles = {"image": prefix + "/page.png", "visual": prefix + "/truth.json", "staff_truth": prefix + "/truth.json",
        "alignment": clean_row["roles"]["alignment"], "transform": prefix + "/transform.json",
        "staff_metadata": prefix + "/staff_targets/metadata.json",
        **{role: prefix + "/staff_targets/" + role + ".png" for role in MASK_ROLES}}
    row = RunSource._row(parent, clean_row["font_id"], clean_row, child["child_id"], clean_row["sample_id"],
                        slot["preset"], roles, clean_row.get("view_id"))
    if "raster_size" in child:
        row["raster_size"] = child["raster_size"]
    if "paper_geometry_quality" in child or child.get("sheet_geometry"):
        row["paper_appearance"] = {name: prefix + "/appearance/" + name + ".png" for name in child["appearance_maps"]}
    return row, prefix


def verify_child(source, record, directory, provenance, *, dataset=None, capture_index=None):
    """No renderer is imported while rechecking a completed transaction."""
    from score_data_generator.dataset.sample import load_sample
    from score_data_generator.dataset.index import CaptureBindingsIndex
    dataset = dataset if dataset is not None else SourceDataset(source)
    capture_index = capture_index if capture_index is not None else CaptureBindingsIndex(provenance, source.parents)
    files = {}
    local = {}
    for item in record["files"]:
        files[item["path"]] = {k: item[k] for k in ("path", "size_bytes", "sha256", "media_type")}
        local[item["path"]] = item["name"]
    row = record["row"]
    resolver = lambda path: read_file(directory, local[path])
    checked = dataset.with_overlay(row=row, files=files, read_payload=resolver,
        provenance=provenance, capture_index=capture_index)
    # Hash every completed file once, including raw diagnostics not exposed by
    # the portable row, and let graph/array decoding consume these same bytes.
    for path, name in local.items():
        checked.session.payload(checked._payload_namespace, path, files[path], resolver,
            code="CAPTURE_RESUME_CHILD_CONTENT")
    load_sample(checked, row, decode_images=True)


def compute_page(source, row, jobs, workspace, binding_sha256, provenance):
    native_before = _loaded_native_modules()
    from .clean_capture_page import load_verified_clean_page
    from .capture_products import build_child
    from .capture_metrics import CaptureMetrics
    from score_data_generator.degradation.sampling_context import CaptureSamplingContext
    started = time.perf_counter()
    metrics = CaptureMetrics()
    capture_index = getattr(source, "capture_index", None)
    dataset = SourceDataset(source, capture_index=capture_index,
        render_session=getattr(source, 'validation_session', None))
    corner_source = None
    if any(slot["preset"] == "local_corner_curl" for _, slot in jobs):
        from score_data_generator.dataset.local_corner import source_binding
        corner_source = source_binding(dataset, row)
    with metrics.measure("selected_clean_entry"):
        page = load_verified_clean_page(source, dataset, row, metrics=metrics,
            geometry_reuse=any(slot.get("profile") == "single-page-optics-v1" for _, slot in jobs))
    metrics.count("clean_raster_replay_passes")
    metrics.count("isolated_support_raster_passes", 2)
    context = CaptureSamplingContext(metrics=metrics)
    records = []
    for ordinal, slot in jobs:
        donor_kwargs = {}
        if "show_through" in slot.get("optics", {}).get("appearance", {}):
            from .show_through_selection import resolve_show_through, verified_donor_png
            from score_data_generator.optics.paper_material_policy import supports_show_through_material
            binding, donor_row = resolve_show_through(source, row, slot)
            donor_path = donor_row["roles"]["image"]
            donor_png = dataset.payload(donor_path)
            require(donor_png == verified_donor_png(source, donor_row, binding,
                neutral_required=supports_show_through_material(slot.get('optics', {}))),
                    "CAPTURE_WORK_DONOR_CONTENT_CHANGED")
            donor_kwargs = {"donor_png": donor_png, "show_through_source_binding": binding}
        attempt = Path(workspace) / "attempts" / (f"{ordinal:06d}-" + uuid.uuid4().hex)
        attempt.mkdir()
        with metrics.measure("capture_child"):
            child, payloads = build_child(page.clean_png, page.sample["staff_truth"], page.sample["visual"],
                page.targets, page.parent, slot, row["font_id"], row["page_no"], page.resource_binding,
                page.sample["document"], context=context, geometry_source=page.geometry_source,
                source_frame_binding=corner_source if slot["preset"] == "local_corner_curl" else None,
                **donor_kwargs)
        derived_row, prefix = child_row(row, page.parent, slot, child)
        _claim_payload_bytes(sum(len(data) for data in payloads.values()))
        files = []
        with metrics.measure("child_payload_write"):
            for name, data in payloads.items():
                target = attempt / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as stream:
                    stream.write(data)
                    stream.flush()
                    import os
                    os.fsync(stream.fileno())
                files.append({"name": name, "path": prefix + "/" + name, "size_bytes": len(data),
                    "sha256": digest(data), "media_type": "image/png" if name.endswith(".png") else "application/json"})
        record = {"ordinal": ordinal, "binding_sha256": binding_sha256, "row": derived_row, "files": files,
            "observation": {"sample_id": derived_row["sample_id"], "clean_parent_id": row["sample_id"], "child": child,
                "page_occupancy": page.page_meta.get("page_occupancy", {"status": "NOT_RECORDED"}),
                "music_density": page.parent.get("complexity", "not recorded")}}
        with metrics.measure("independent_child_readback"):
            verify_child(source, record, attempt, provenance, dataset=dataset, capture_index=capture_index)
        metrics.count("new_capture_children")
        write_record(attempt / "CHILD.json", record)
        destination = Path(workspace) / "children" / f"{ordinal:06d}"
        require(not destination.exists(), "CAPTURE_CHILD_TRANSACTION_EXISTS")
        attempt.rename(destination)
        records.append(ordinal)
    import os
    native_after = _loaded_native_modules()
    require(not native_after - native_before, "CAPTURE_NATIVE_GENERATION_LOADED")
    for key, value in dataset.session.counters.items():
        metrics.count(key, value)
    return {"ordinals": records, "metrics": metrics.as_mapping(), "wall_seconds": time.perf_counter()-started,
        "process_id": os.getpid(), "native_generation_module_loaded": bool(native_after),
        "native_generation_modules_preexisting": sorted(native_before), "native_generation_modules_newly_loaded": []}
