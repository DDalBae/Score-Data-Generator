"""Serial, journaled folded-page capture over admitted immutable full scores."""
from copy import deepcopy
import io
from pathlib import Path
import time
from types import SimpleNamespace
import uuid

from .fold_request import validate_request, page_slots, planned_children
from score_data_generator.geometry.fold_capture_policy import REQUEST, REQUEST_V2, REQUEST_SMALL, slot_sampling_policy
from .capture_journal import CaptureJournal, code_binding, write_record
from .capture_product_store import CaptureProductBuilder
from .capture_tasks import clean_binding
from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.contracts.binary_array import encode_array, MEDIA_TYPE
from score_data_generator.dataset.contract import MASK_ROLES, canonical_digest, digest, require, read_file
from score_data_generator.dataset.capture_source import CAPTURE_SOURCE, CaptureSource, SourceDataset, referenced_paths, validate_capture_rows
from score_data_generator.dataset.fold_contract import FOLD_PRODUCT, CAPTURE_KIND, fold_counts
from score_data_generator.dataset.source_set import RunSourceSet, parse_source_selections
from score_data_generator.filesystem.records import safe_mkdir_chain
from score_data_generator.filesystem.safety import validate_external_root


def _admit_sources(value):
    source = RunSourceSet(parse_source_selections(value["sources"])).collect()
    dataset = SourceDataset(source)
    from score_data_generator.dataset.sample import load_sample
    # Required original quartet parts pass their actual graph and mask joins
    # before the narrower product selection can admit any capture child.
    for row in source.rows:
        if row["sample_id"] == row["clean_parent_id"]:
            load_sample(dataset, row, decode_images=True)
            dataset.cache.clear()
    return source, dataset


def preflight_fold_capture(request):
    """Read and verify every source view, then certify every selected geometry."""
    value = validate_request(request)
    source, dataset = _admit_sources(value)
    from score_data_generator.dataset.local_corner import source_binding
    from score_data_generator.geometry.fold_policy import realize_geometry
    from score_data_generator.geometry.fold_surface import build_surface
    from score_data_generator.geometry.fold_query import FoldQuery
    from score_data_generator.geometry.fold_sampling import FoldSamplingPlan
    from score_data_generator.geometry.sheet_camera import single_leaf_camera
    results = []
    for page in value["pages"]:
        row = dataset.by_id.get(page["sample_id"])
        require(row is not None and row["sample_id"] == row["clean_parent_id"]
            and row.get("view_id", "full_score") == "full_score"
            and source.files[row["roles"]["image"]]["sha256"] == page["clean_image_sha256"], "FOLD_SELECTED_CLEAN")
        binding = source_binding(dataset, row)
        size = binding["source_raster_size"]
        camera = single_leaf_camera(build_surface({"policy_id": "corner-crease-folds-v1", "folds": []}, *size))
        for slot in page_slots(value, page):
            realized = realize_geometry(slot["geometry"], instance_id=slot["capture_id"], source_width=size[0], source_height=size[1])
            surface = build_surface(realized["concrete_geometry"], *size)
            surface.validate_camera(camera)
            preservation = surface.validate_no_occlusion(camera) if value["schema_version"] == REQUEST_SMALL else None
            query = FoldQuery(surface, camera)
            sampling = FoldSamplingPlan(query, sampling_policy=slot_sampling_policy(slot, request_schema=value["schema_version"]))
            results.append({"sample_id": row["sample_id"], "capture_id": slot["capture_id"],
                "source_binding": binding, "realization": realized, "surface_counts": surface.counts,
                "camera": camera.as_mapping(), "sampling": sampling.as_mapping(),
                **({"corner_notation_preservation_geometry": preservation} if preservation is not None else {}),
                "crease_visibility": query.crease_visibility()})
    return {"status": "FOLD_GEOMETRY_AND_SOURCE_PREFLIGHT_VERIFIED", "conditions": results,
        "original_accepted_clean_views": sum(r["sample_id"] == r["clean_parent_id"] for r in source.rows),
        "selected_clean_pages": len(value["pages"]), "native_generation_loads": 0}


def png(array):
    from PIL import Image
    stream = io.BytesIO()
    Image.fromarray(array).save(stream, format="PNG")
    return stream.getvalue()


class _StagedSource:
    def __init__(self, builder, parents, provenance):
        self.builder, self.parents, self.record = builder, parents, {"source": provenance}
        self.rows, self.files = builder.rows, builder.files

    def identity(self):
        return deepcopy(self.record["source"])

    def read_payload(self, path):
        if (self.builder.stage / path).is_file():
            return read_file(self.builder.stage, path)
        return self.builder.source.read_payload(path)


def build_fold_child(verified, dataset, row, slot, camera, provenance, ordinal, journal):
    """One immutable child attempt. Failed directories are retained."""
    attempt = journal.root / "attempts" / (f"{ordinal:06d}-"+uuid.uuid4().hex)
    attempt.mkdir()
    write_record(attempt/"INPUT.json", {"ordinal": ordinal, "slot": slot,
        "clean_sample_id": row["sample_id"], "clean_image_sha256": dataset.files[row["roles"]["image"]]["sha256"],
        "binding_sha256": canonical_digest(journal.binding), "camera": camera.as_mapping()})
    try:
        return _build_fold_child(verified, dataset, row, slot, camera, provenance, ordinal, journal, attempt)
    except Exception as exc:
        if attempt.exists() and not (attempt/"FAILED.json").exists():
            write_record(attempt/"FAILED.json", {"ordinal": ordinal, "error_type": type(exc).__name__, "error": str(exc)[:4000]})
        raise


def _build_fold_child(verified, dataset, row, slot, camera, provenance, ordinal, journal, attempt):
    from score_data_generator.geometry.fold_policy import realize_geometry
    from score_data_generator.geometry.fold_surface import build_surface
    from score_data_generator.geometry.fold_query import FoldQuery
    from score_data_generator.geometry.fold_sampling import FoldSamplingPlan
    from score_data_generator.optics.fold_image import render_fold
    from score_data_generator.dataset.fold_capture import source_binding, make_fold_capture, make_fold_staff_metadata
    from score_data_generator.dataset.fold_visibility import build_fold_truth
    receipt = realize_geometry(slot["geometry"], instance_id=slot["capture_id"],
        source_width=row["raster_size"][0], source_height=row["raster_size"][1])
    surface = build_surface(receipt["concrete_geometry"], *row["raster_size"])
    surface.validate_camera(camera)
    query = FoldQuery(surface, camera)
    binding = source_binding(dataset, row)
    from score_data_generator.dataset.sample import _array
    foreground = _array(dataset.payload(row["fold_clean_fields"]["nonstaff_foreground"]), "L", row["raster_size"])
    sample = verified.sample
    counters = {}
    request_schema = provenance["capture_plan"].get("request_schema", REQUEST)
    sampling_policy = slot_sampling_policy(slot, request_schema=request_schema)
    if request_schema == REQUEST_SMALL:
        from score_data_generator.optics.corner_preservation import validate_small_corner_preservation
        validate_small_corner_preservation(query, sample["image"], sample["amodal_staff_coverage"], foreground)
    rendered = render_fold(sample["image"], query, source_fields={
        "amodal_staff_coverage": sample["amodal_staff_coverage"], "nonstaff_foreground": foreground,
        "sampling_valid_mask": sample["sampling_valid_mask"].astype("uint8")*255}, counters=counters, sampling_policy=sampling_policy)
    preservation = None
    if request_schema == REQUEST_SMALL:
        from score_data_generator.optics.corner_preservation import validate_small_corner_preservation
        preservation = validate_small_corner_preservation(query, sample["image"],
            sample["amodal_staff_coverage"], foreground, rendered=rendered)
    capture = make_fold_capture(query, slot, binding, row, verified.resource_binding,
        FoldSamplingPlan(query, sampling_policy=sampling_policy).as_mapping(), request_schema=request_schema)
    truth = build_fold_truth(sample, query, staff_coverage=sample["amodal_staff_coverage"])
    prefix = "samples/" + row["parent_id"] + "/folds/" + row["font_id"] + "/" + row["page_id"] + "/" + slot["capture_id"]
    masks = {"amodal_staff_coverage": png(rendered["amodal_staff_coverage"]),
        "overlap_ignore": png(rendered["overlap_ignore_mask"]), "sampling_valid_mask": png(rendered["sampling_valid_mask"])}
    payloads = {"page.png": (png(rendered["rgb"]), "image/png"),
        "transform.json": (canonical_json_bytes(capture), "application/json"),
        "truth.json": (canonical_json_bytes(truth), "application/json"),
        "staff_metadata.json": (canonical_json_bytes(make_fold_staff_metadata(sample["staff_metadata"], capture, masks)), "application/json"),
        **{role+".png": (payload, "image/png") for role, payload in masks.items()},
        **{role+".arr": (encode_array(array), MEDIA_TYPE) for role, array in rendered["fold_arrays"].items()}}
    roles = {"image": prefix+"/page.png", "visual": prefix+"/truth.json", "staff_truth": prefix+"/truth.json",
        "alignment": row["roles"]["alignment"], "transform": prefix+"/transform.json", "staff_metadata": prefix+"/staff_metadata.json",
        **{role: prefix+"/"+role+".png" for role in MASK_ROLES}}
    child = {**{key: deepcopy(value) for key, value in row.items() if key not in {"fold_clean_fields", "roles", "role_frames", "raster_size"}},
        "sample_id": row["sample_id"]+"."+slot["capture_id"], "variant": CAPTURE_KIND, "coordinate_frame": "DEGRADED_PX",
        "raster_size": [query.width, query.height], "roles": roles,
        "role_frames": {role: "CLEAN_PX" if role == "alignment" else "DEGRADED_PX" for role in roles},
        "capture_kind": CAPTURE_KIND, "fold_truth": roles["staff_truth"],
        "fold_arrays": {role: prefix+"/"+role+".arr" for role in rendered["fold_arrays"]}}
    try:
        files = []
        for name, (payload, media) in payloads.items():
            with (attempt/name).open("xb") as stream:
                stream.write(payload)
            files.append({"name": name, "path": prefix+"/"+name, "size_bytes": len(payload), "sha256": digest(payload), "media_type": media})
        record = write_record(attempt / "CHILD.json", {"ordinal": ordinal,
            "binding_sha256": canonical_digest(journal.binding), "row": child, "files": files,
            "observations": {"surface_counts": surface.counts, "sampling_counters": counters,
                    **({"corner_notation_preservation": preservation} if preservation is not None else {}),
                    "geometric_visibility": {key: truth[key] for key in ("geometrically_exposed_crease_count",
                    "crease_visibility_policy", "fragment_count", "staff_witness_policy")}
                    | {"qualified_staff_target_centers": len(truth["staff_occlusion_witnesses"])}, "native_generation_loads": 0}})
        attempt.rename(journal.root / "children" / f"{ordinal:06d}")
        return record
    except Exception as exc:
        if attempt.exists():
            write_record(attempt / "FAILED.json", {"error_type": type(exc).__name__, "error": str(exc)[:4000], "ordinal": ordinal})
        raise


def execute_fold_capture(request, destination, *, protected=(), workers=1, resume=False, stop_after=None):
    """Complete all required source views before the explicit product selection."""
    value = validate_request(request)
    require(type(workers) is int and workers == 1 and type(resume) is bool and stop_after is None, "FOLD_SERIAL_RUNTIME")
    protected = (*protected, *(root for root, _ in parse_source_selections(value["sources"])))
    output = validate_external_root(Path(destination).absolute(), protected)
    validate_external_root(output.with_name(output.name+".capture-work"), protected)
    safe_mkdir_chain(output.parent)
    from score_data_generator.filesystem.operation_lock import operation_lock
    with operation_lock(output, "capture", protected=protected):
        return _execute_fold_capture(request, output, protected=protected, workers=workers,
            resume=resume, stop_after=stop_after)


def _execute_fold_capture(request, destination, *, protected=(), workers=1, resume=False, stop_after=None):
    started = time.perf_counter()
    value = validate_request(request)
    require(type(workers) is int and workers == 1 and type(resume) is bool and stop_after is None, "FOLD_SERIAL_RUNTIME")
    selections = parse_source_selections(value["sources"])
    protected = (*protected, *(root for root, _ in selections))
    output = validate_external_root(Path(destination).absolute(), protected)
    require(resume or not output.exists(), "FOLD_OUTPUT_EXISTS")
    source, dataset = _admit_sources(value)
    selected = []
    for page in value["pages"]:
        row = dataset.by_id.get(page["sample_id"])
        require(row is not None and row["sample_id"] == row["clean_parent_id"]
            and row.get("view_id", "full_score") == "full_score"
            and source.files[row["roles"]["image"]]["sha256"] == page["clean_image_sha256"], "FOLD_SELECTED_CLEAN")
        require(row["raster_size"][0]*row["raster_size"][1] <= 16_000_000, "FOLD_SOURCE_PIXELS")
        selected.append(row)
    from score_data_generator.dataset.view_selection import make_view_selection
    parents, selection = make_view_selection(source.parents, selected)
    rows = deepcopy(selected)
    needed = referenced_paths(parents, rows)
    files = {path: deepcopy(source.files[path]) for path in sorted(needed)}
    require(sum(item["size_bytes"] for item in files.values()) <= value["budgets"]["max_payload_bytes"], "FOLD_INITIAL_PAYLOAD_BUDGET")
    bindings = [clean_binding(source, dataset, row) for row in selected]
    plan = {key: deepcopy(value[key]) for key in ("profile", "pages", "captures", "budgets", "retain_existing_children")}
    if value["schema_version"] in (REQUEST_V2, REQUEST_SMALL):
        plan["request_schema"] = value["schema_version"]
    plan["derived_sample_ids"] = planned_children(value)
    provenance = {"kind": CAPTURE_SOURCE, "base": source.identity(), "view_selection": selection,
        "capture_plan": plan, "capture_plan_sha256": canonical_digest(plan), "clean_bindings": bindings,
        "derived_rows_sha256": canonical_digest([]), "native_generation_loads": 0}
    safe_mkdir_chain(output.parent)
    validate_external_root(output.with_name(output.name+".capture-work"), protected)
    journal = CaptureJournal(output, {"request": value, "source": source.identity(), "code": code_binding()}, resume=resume)
    if output.exists() or (journal.root/"TERMINAL.json").exists():
        terminal = output if output.exists() else journal.stage
        journal.terminal(terminal)
        finished = CaptureSource(terminal).collect()
        checked = SourceDataset(finished)
        from score_data_generator.dataset.sample import load_sample
        for row in finished.rows:
            load_sample(checked, row, decode_images=True)
        if terminal != output:
            terminal.rename(output)
        return {**finished.record["result"], "invocation": {"status": "TERMINAL_REUSED", "new_capture_children": 0, "native_generation_loads": 0}}
    journal.stage.mkdir(exist_ok=True)
    builder = CaptureProductBuilder(journal.stage, source, dataset, rows, files, value["budgets"]["max_payload_bytes"])
    staged = _StagedSource(builder, parents, provenance)
    ordinal = 0
    for clean, page in zip(rows[:], value["pages"], strict=True):
        verified = builder.verified_page(clean["sample_id"])
        foreground = verified.targets.nonstaff_foreground_coverage_png
        require(type(foreground) is bytes, "FOLD_ACTUAL_FOREGROUND_REQUIRED")
        path = "samples/"+clean["parent_id"]+"/fold_sources/"+clean["font_id"]+"/"+clean["page_id"]+"/nonstaff_foreground.png"
        builder.add_payload(path, foreground)
        clean["fold_clean_fields"] = {"nonstaff_foreground": path}
        from score_data_generator.geometry.fold_surface import build_surface
        from score_data_generator.geometry.sheet_camera import single_leaf_camera
        camera = single_leaf_camera(build_surface({"policy_id": "corner-crease-folds-v1", "folds": []}, *clean["raster_size"]))
        for slot in page_slots(value, page):
            record = journal.completed(ordinal)
            if record is None:
                record = build_fold_child(verified, SourceDataset(staged), clean, slot, camera, provenance, ordinal, journal)
            require(record["row"]["sample_id"] == plan["derived_sample_ids"][ordinal], "FOLD_RESUME_MEMBERSHIP")
            for item in record["files"]:
                builder.add_payload(item["path"], read_file(journal.root/"children"/f"{ordinal:06d}", item["name"]), media_type=item["media_type"])
            builder.rows.append(deepcopy(record["row"]))
            ordinal += 1
    derived = [row for row in rows if row["sample_id"] != row["clean_parent_id"]]
    provenance["derived_rows_sha256"] = canonical_digest(derived)
    validate_capture_rows(provenance, parents, rows, files)
    for path in sorted(needed):
        target = journal.stage/path
        payload = source.read_payload(path)
        require(digest(payload) == files[path]["sha256"] and len(payload) == files[path]["size_bytes"], "FOLD_SOURCE_CHANGED")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            require(read_file(journal.stage, path) == payload, "FOLD_STAGE_CHANGED")
        else:
            with target.open("xb") as stream:
                stream.write(payload)
    # The narrower output selection does not weaken admission of the required
    # original quartet views. Recheck current bytes of the complete admitted
    # source inventory before publishing, including unselected part siblings.
    for path, descriptor in source.files.items():
        payload = source.read_payload(path)
        require(len(payload) == descriptor["size_bytes"] and digest(payload) == descriptor["sha256"],
            "FOLD_ADMITTED_SOURCE_CHANGED_BEFORE_PUBLICATION")
    source.identity()
    result = {"status": "CAPTURE_COMPLETE", "clean_pages": len(selected), "capture_children": len(derived),
        "score_images": len(rows), "staff_masks": len(rows)*3+len(derived)*6, **fold_counts(rows, files),
        "payload_bytes": builder.byte_count, "native_generation_loads": 0, "workers": 1, "max_in_flight": 1,
        "timing_ms": {"total": (time.perf_counter()-started)*1000}}
    record = {"schema_version": FOLD_PRODUCT, "source": provenance, "parents": parents, "rows": rows,
        "files": [files[path] for path in sorted(files)], "result": result}
    record["record_sha256"] = canonical_digest(record)
    capture_bytes = canonical_json_bytes(record)
    if (journal.stage/"CAPTURE.json").exists():
        (journal.stage/"CAPTURE.json").rename(journal.root/("prior-finalization-"+uuid.uuid4().hex+".json"))
    with (journal.stage/"CAPTURE.json").open("xb") as stream:
        stream.write(capture_bytes)
    finished = CaptureSource(journal.stage).collect()
    from score_data_generator.dataset.sample import load_sample
    checked = SourceDataset(finished)
    for row in finished.rows:
        load_sample(checked, row, decode_images=False)
    journal.finish(capture_bytes)
    require(not output.exists(), "FOLD_OUTPUT_APPEARED")
    journal.stage.rename(output)
    return result
