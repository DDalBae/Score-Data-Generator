"""Bounded downstream capture of immutable accepted pages, without composition."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import time

from .clean_capture_request import validate_request
from .clean_capture_page import input_page as _input_page
from .capture_product_store import CaptureProductBuilder
from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.dataset.contract import canonical_digest, digest, require, read_file
from score_data_generator.dataset.capture_source import (CAPTURE_PRODUCT, CAPTURE_SOURCE,
    SourceDataset, referenced_paths, validate_capture_rows, validate_capture_sample)
from score_data_generator.dataset.source_set import RunSourceSet, parse_source_selections
from score_data_generator.filesystem.records import safe_mkdir_chain
from score_data_generator.filesystem.safety import validate_external_root


def execute_clean_capture(request, destination, *, protected=(), workers=1, resume=False, stop_after=None, extension=None):
    """Transactional page-group execution; runtime controls never change seeds."""
    from .fold_request import REQUESTS as FOLD_REQUESTS
    if type(request) is dict and request.get("schema_version") in FOLD_REQUESTS:
        require(extension is None, "FOLD_EXTENSION_UNSUPPORTED")
        from .fold_capture import execute_fold_capture
        return execute_fold_capture(request, destination, protected=protected, workers=workers,
            resume=resume, stop_after=stop_after)
    started = time.perf_counter()
    value = validate_request(request)
    from score_data_generator.optics.capture_policy import page_slots, planned_children
    require(not value.get("profile") or extension is None, "SINGLE_PAGE_SCENE_EXTENSION_UNSUPPORTED")
    require(type(workers) is int and 1 <= workers <= 4, "CLEAN_CAPTURE_WORKER_BOUND")
    require(type(resume) is bool and (stop_after is None or type(stop_after) is int and stop_after >= 0),
            "CLEAN_CAPTURE_RUNTIME_CONTROL")
    selections = parse_source_selections(value["sources"])
    protected = (*protected, *(root for root, _ in selections))
    output = validate_external_root(Path(destination).absolute(), protected)
    require(resume or not output.exists(), "CLEAN_CAPTURE_OUTPUT_EXISTS")
    # Run admission and the page worker reconstruct the same large allocation
    # graph for a single score. Share only its calculation in this process.
    transfer = None
    if (workers == 1 and not resume and extension is None
            and len(selections) == 1 and len(selections[0][1]) == 1):
        from score_data_generator.dataset.validation_session import ValidationSession
        transfer = ValidationSession()
    source = RunSourceSet(selections).collect(_capture_calculations=transfer)
    require(all(type(row.get("raster_size")) is list and len(row["raster_size"]) == 2
        and all(type(v) is int and v > 0 for v in row["raster_size"])
        and row["raster_size"][0] * row["raster_size"][1] <= 16_000_000 for row in source.rows),
        "CLEAN_CAPTURE_INPUT_PIXEL_BOUND")
    dataset = SourceDataset(source)
    selected = []
    for selection in value["pages"]:
        row = dataset.by_id.get(selection["sample_id"])
        require(row is not None and row["sample_id"] == row["clean_parent_id"], "CLEAN_CAPTURE_SELECTED_PAGE_MISSING")
        require(source.files[row["roles"]["image"]]["sha256"] == selection["clean_image_sha256"],
            "CLEAN_CAPTURE_SELECTED_PAGE_DIGEST")
        selected.append(row)
    # Admit every explicit backside against the complete verified clean catalog
    # before creating a transaction. A wrong/missing donor cannot become a
    # deferred child failure or be hidden by zero strength.
    from .show_through_selection import resolve_show_through, verified_donor_png
    checked_donors = set()
    checked_aging_sources = set()
    checked_corner_sources = set()
    for front, selection in zip(selected, value["pages"], strict=True):
        for slot in page_slots(value, selection):
            if slot["preset"] == "local_corner_curl" and front["sample_id"] not in checked_corner_sources:
                from score_data_generator.dataset.local_corner import source_binding
                source_binding(dataset, front)
                checked_corner_sources.add(front["sample_id"])
            if (slot.get('optics', {}).get('appearance', {}).get('paper_aging') is not None
                    or 'composition' in slot.get('optics', {})) \
                    and front['sample_id'] not in checked_aging_sources:
                from score_data_generator.dataset.paper_aging import source_binding, decode_clean
                binding = source_binding(dataset, front)
                # flat_page's existing certified chart is A4. Reject a foreign
                # source format before a journal or any capture child exists.
                require(binding['paper_size_mm'] == [210., 297.], 'PAPER_AGING_PHYSICAL_FRAME_BINDING')
                decode_clean(dataset, binding)
                checked_aging_sources.add(front['sample_id'])
            donor_binding, donor_row = resolve_show_through(source, front, slot)
            from score_data_generator.optics.paper_material_policy import supports_show_through_material
            neutral_required = supports_show_through_material(slot.get('optics', {}))
            if donor_binding is not None and (donor_binding["clean_sample_id"], neutral_required) not in checked_donors:
                verified_donor_png(source, donor_row, donor_binding,
                    neutral_required=neutral_required)
                checked_donors.add((donor_binding["clean_sample_id"], neutral_required))
    rows = deepcopy([r for r in source.rows if value["retain_existing_children"] or r["sample_id"] == r["clean_parent_id"]])
    clean_count = sum(r["sample_id"] == r["clean_parent_id"] for r in rows)
    require(clean_count <= value["budgets"]["max_clean_pages"] and len(rows) + len(planned_children(value))
        <= value["budgets"]["max_images"], "CLEAN_CAPTURE_ACTUAL_IMAGE_BUDGET")
    planned_ids = planned_children(value)
    require(not set(planned_ids) & {r["sample_id"] for r in rows}, "CLEAN_CAPTURE_EXISTING_CHILD_ID")
    needed = referenced_paths(source.parents, rows)
    files = {path: deepcopy(source.files[path]) for path in sorted(needed)}
    require(sum(item["size_bytes"] for item in files.values()) <= value["budgets"]["max_payload_bytes"],
            "CLEAN_CAPTURE_PAYLOAD_BUDGET")
    from .capture_journal import CaptureJournal, code_binding
    from .capture_tasks import clean_binding, verify_child
    from .capture_metrics import process_memory, thread_runtime
    safe_mkdir_chain(output.parent)
    validate_external_root(output.with_name(output.name + ".capture-work"), protected)
    binding = {"request": value, "source": source.identity(), "code": code_binding(),
        "extension": deepcopy(extension.binding) if extension is not None else None}
    journal = CaptureJournal(output, binding, resume=resume)
    if output.exists() or (journal.root / "TERMINAL.json").exists():
        terminal_root = output if output.exists() else journal.stage
        journal.terminal(terminal_root)
        from score_data_generator.dataset.capture_source import CaptureSource
        from score_data_generator.dataset.sample import load_sample
        finished = CaptureSource(terminal_root).collect()
        checked = SourceDataset(finished)
        for row in finished.rows:
            load_sample(checked, row, decode_images=True)
        if finished.record.get("scenes"):
            from score_data_generator.dataset.scene_sample import load_scene
            for scene in finished.record["scenes"]:
                load_scene(checked, scene, decode_images=True)
        recovered = terminal_root != output
        if recovered:
            require(not output.exists(), "CLEAN_CAPTURE_OUTPUT_APPEARED")
            terminal_root.rename(output)
        return {**deepcopy(finished.record["result"]), "new_capture_children": 0,
            "isolated_support_raster_passes": 0, "clean_raster_replay_passes": 0,
            "invocation": {"status": "TERMINAL_PUBLICATION_RECOVERED" if recovered else "TERMINAL_REUSED", "workers_started": 0, "new_capture_children": 0,
                "surface_builds": 0, "raster_passes": 0, "native_generation_loads": 0,
                "seconds": time.perf_counter()-started, "process_memory": process_memory()}}
    producer_parents = {parent["score_id"]: parent
        for store in source.sources for parent in store.selected}
    bindings = [clean_binding(source, dataset, row, producer_parent=producer_parents[row["parent_id"]])
        for row in selected]
    capture_plan = {"pages": value["pages"], "captures": value["captures"], "budgets": value["budgets"],
        "retain_existing_children": value["retain_existing_children"], "derived_sample_ids": planned_ids}
    if value.get("profile"):
        capture_plan["profile"] = value["profile"]
    provenance = {"kind": CAPTURE_SOURCE, "base": source.identity(), "capture_plan": capture_plan,
        "capture_plan_sha256": canonical_digest(capture_plan), "clean_bindings": bindings,
        "derived_rows_sha256": canonical_digest([]), "native_generation_loads": 0}
    from score_data_generator.dataset.index import CaptureBindingsIndex
    capture_index = CaptureBindingsIndex(provenance, source.parents)
    admission_seconds = time.perf_counter()-started
    completed, missing, reuse_seconds = {}, [], 0.
    ordinal = 0
    for row, selection in zip(selected, value["pages"], strict=True):
        jobs = []
        for slot in page_slots(value, selection):
            record = journal.completed(ordinal, verify_payloads=False)
            if record is not None:
                before = time.perf_counter()
                require(record["row"]["sample_id"] == planned_ids[ordinal], "CAPTURE_RESUME_CHILD_MEMBERSHIP")
                verify_child(source, record, journal.root / "children" / f"{ordinal:06d}", provenance,
                    dataset=dataset, capture_index=capture_index)
                reuse_seconds += time.perf_counter()-before
                completed[ordinal] = record
            else:
                jobs.append((ordinal, slot))
            ordinal += 1
        if jobs:
            missing.append((row, jobs))
    source_seconds = time.perf_counter()-started
    pending = sum(len(jobs) for _, jobs in missing)
    remaining = pending if stop_after is None else min(stop_after, pending)
    tasks = []
    for row, jobs in missing:
        chosen = jobs[:remaining]
        remaining -= len(chosen)
        if chosen:
            tasks.append((row, chosen))
    before = time.perf_counter()
    reports = []
    queue_observation = {"peak_in_flight": 0, "submitted_page_tasks": 0}
    if tasks:
        from .capture_work import (CaptureWorkCatalog, initialize_task_worker,
            compute_page_key, bounded_page_results)
        from multiprocessing import get_context
        process_context = get_context("spawn")
        shared_bytes = process_context.Value("q", sum(item["size_bytes"] for item in files.values())
            + sum(item["size_bytes"] for record in completed.values() for item in record["files"]))
        catalog = CaptureWorkCatalog(source, provenance, journal.root, canonical_digest(binding))
        # Each parent input is written once. Task serialization contains only
        # its verified reference plus one page's IDs, never the source corpus.
        args = ((catalog.reference(row["parent_id"]), row["sample_id"],
            [(ordinal, slot["capture_id"]) for ordinal, slot in jobs]) for row, jobs in tasks)
        worker_setup = (shared_bytes, value["budgets"]["max_payload_bytes"], journal.root,
            canonical_digest(binding), catalog.capture_index.source_sha256)
        if workers == 1:
            initialize_task_worker(*worker_setup)
            for arguments in args:
                queue_observation["peak_in_flight"] = 1
                queue_observation["submitted_page_tasks"] += 1
                reports.append(compute_page_key(*arguments, _capture_calculations=transfer))
                transfer = None
        else:
            from concurrent.futures import ProcessPoolExecutor
            with ProcessPoolExecutor(max_workers=min(workers, len(tasks)), mp_context=process_context,
                    initializer=initialize_task_worker, initargs=worker_setup) as pool:
                reports.extend(bounded_page_results(pool, args, max_in_flight=2*workers,
                    observation=queue_observation))
        reports.sort(key=lambda report: min(report["ordinals"]))
        for report in reports:
            for item in report["ordinals"]:
                completed[item] = journal.completed(item, verify_payloads=False)
    worker_wall = time.perf_counter()-before
    new_children = sum(len(report["ordinals"]) for report in reports)
    invocation = {"workers_requested": workers, "workers_started": min(workers, len(tasks)),
        "new_capture_children": new_children, "reused_capture_children": len(completed)-new_children,
        "native_generation_loads": 0, "worker_wall_seconds": worker_wall, "page_tasks": reports,
        "source_and_resume_verification_seconds": source_seconds,
        "queue": queue_observation,
        "resume_child_readback_seconds": reuse_seconds, "process_memory": process_memory(),
        "parent_thread_runtime": thread_runtime()}
    if len(completed) != len(planned_ids):
        return {"status": "CAPTURE_PAUSED", "new_compositions": 0, "native_generation_loads": 0,
            "new_capture_children": new_children, "completed_capture_children": len(completed),
            "planned_capture_children": len(planned_ids), "invocation": invocation}
    stage = journal.stage
    stage.mkdir(exist_ok=True)
    before = time.perf_counter()
    for path, item in files.items():
        data = source.read_payload(path)
        require(digest(data) == item["sha256"] and len(data) == item["size_bytes"], "CAPTURE_INPUT_CHANGED_DURING_COPY")
        target = stage / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            require(read_file(stage, path) == data, "CAPTURE_RESUME_STAGED_INPUT_CHANGED")
        else:
            with target.open("xb") as stream:
                stream.write(data)
    base_copy_seconds = time.perf_counter()-before
    before = time.perf_counter()
    builder = CaptureProductBuilder(stage, source, dataset, rows, files, value["budgets"]["max_payload_bytes"])
    builder.journal = journal
    derived, observed = [], []
    for ordinal in range(len(planned_ids)):
        record = completed[ordinal]
        for item in record["files"]:
            payload = read_file(journal.root / "children" / f"{ordinal:06d}", item["name"])
            require(len(payload) == item["size_bytes"] and digest(payload) == item["sha256"], "CAPTURE_CHILD_CHANGED_DURING_COPY")
            builder.add_payload(item["path"], payload)
        rows.append(deepcopy(record["row"]))
        derived.append(rows[-1])
        observed.append(record["observation"])
    write_seconds = time.perf_counter()-before
    source.identity()
    provenance["derived_rows_sha256"] = canonical_digest(derived)
    before = time.perf_counter()
    validate_capture_rows(provenance, source.parents, rows, files)
    provisional = SimpleNamespace(files=files, parents=source.parents, rows=rows,
        read_payload=lambda path: read_file(stage, path), identity=lambda: provenance)
    checked = SourceDataset(provisional)
    for row in derived:
        validate_capture_sample(provenance, checked.parents[row["parent_id"]], row,
            checked.json(row["roles"]["transform"]), index=capture_index)
    verification_seconds = time.perf_counter()-before
    result = {"status": "CAPTURE_COMPLETE", "new_compositions": 0, "source_parents": len(source.parents),
        "selected_clean_pages": len(selected), "included_clean_pages": clean_count, "new_capture_children": len(derived),
        "retained_children": len(rows)-clean_count-len(derived), "score_images": len(rows), "payload_bytes": builder.byte_count,
        "native_generation_loads": 0, "isolated_support_raster_passes": 2*len(tasks), "clean_raster_replay_passes": len(tasks),
        "observations": observed, "invocation": invocation, "timing_ms": {"source_content_and_copy": (admission_seconds+base_copy_seconds)*1000,
            "selected_clean_entry": sum(r["metrics"]["seconds"].get("selected_clean_entry", 0.) for r in reports)*1000,
            "capture_and_write": (write_seconds+sum(r["metrics"]["seconds"].get("capture_child", 0.)
                +r["metrics"]["seconds"].get("child_payload_write", 0.) for r in reports))*1000,
            "independent_child_readback": (reuse_seconds+verification_seconds+sum(r["metrics"]["seconds"].get("independent_child_readback", 0.) for r in reports))*1000,
            "total": (time.perf_counter()-started)*1000}}
    extras = extension.finish(builder, provenance, result) if extension is not None else {}
    require(type(extras) is dict and set(extras) <= {"schema_version", "source", "scenes"}, "CAPTURE_EXTENSION_KEYS")
    result["payload_bytes"] = builder.byte_count
    result["clean_raster_replay_passes"] += builder.page_admission_count
    result["isolated_support_raster_passes"] += 2*builder.page_admission_count
    result["timing_ms"]["total"] = (time.perf_counter()-started)*1000
    record = {"schema_version": CAPTURE_PRODUCT, "source": provenance, "parents": source.parents, "rows": rows,
        "files": [files[p] for p in sorted(files)], "result": result, **extras}
    record["record_sha256"] = canonical_digest(record)
    data = canonical_json_bytes(record)
    # A interrupted finalization may leave its prior complete record. It is
    # preserved in the owned journal instead of overwritten or trusted.
    if (stage / "CAPTURE.json").exists():
        import uuid
        (stage / "CAPTURE.json").rename(journal.root / ("prior-finalization-"+uuid.uuid4().hex+".json"))
    with (stage / "CAPTURE.json").open("xb") as stream:
        stream.write(data)
    from score_data_generator.filesystem.safety import files as tree_files
    require({p.relative_to(stage).as_posix() for p in tree_files(stage)} == {"CAPTURE.json", *files},
        "CAPTURE_STAGED_PRODUCT_MEMBERSHIP")
    require(not output.exists(), "CLEAN_CAPTURE_OUTPUT_APPEARED")
    journal.finish(data)
    stage.rename(output)
    return result
