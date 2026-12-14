"""Export accepted products into a new bounded immutable portable package."""
from __future__ import annotations
from contextlib import nullcontext
from copy import deepcopy
import os

from pathlib import Path
from os import PathLike
import time
import uuid

from .archive import partition, write_shard
from .contract import (CODEC, DEFINITIONS, SCHEMA, canonical_digest, digest,
                       portable_text, require)
from .source import RunSource
from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict
from score_data_generator.filesystem.locations import protected_output_roots
from score_data_generator.filesystem.records import safe_mkdir_chain
from score_data_generator.filesystem.safety import directory, validate_external_root


def export_dataset(run_root, output_root, *, parent_ids=None, storage="tar",
                   max_shard_bytes=64 * 1024 * 1024, max_payload_bytes=1_500_000_000,
                   max_physical_bytes=None, resume=False, publication_quiescence=None, chord_grids=None):
    """Export normally, or explicitly recover a current-input shared-tar export.

    The existing package wires and default random-staging behavior are unchanged.
    Both paths cooperate with the same per-output lock. No existing package or
    unrelated staging directory is overwritten or adopted by --resume.
    """
    started = time.perf_counter()
    from .shared_storage import SHARED_MODE
    require(type(resume) is bool, "EXPORT_RESUME_FLAG")
    require(publication_quiescence is None or callable(publication_quiescence), "EXPORT_PUBLICATION_QUIESCENCE_CALLBACK")
    require(not resume or publication_quiescence is None, "EXPORT_RESUME_PUBLICATION_QUIESCENCE_UNSUPPORTED")
    require(not resume or storage == "shared-tar", "EXPORT_RESUME_REQUIRES_SHARED_STORAGE")
    shared = storage == SHARED_MODE
    require(storage in {"tar", "directory", SHARED_MODE}, "STORAGE_MODE")
    require(type(max_payload_bytes) is int and max_payload_bytes > 0, "PAYLOAD_BUDGET")
    require(shared or max_physical_bytes is None, "PHYSICAL_BUDGET_REQUIRES_SHARED_STORAGE")
    if shared:
        max_physical_bytes = max_payload_bytes if max_physical_bytes is None else max_physical_bytes
        require(type(max_physical_bytes) is int and max_physical_bytes > 0, "PHYSICAL_PACKAGE_BUDGET")
    if storage in {"tar", SHARED_MODE}:
        require(type(max_shard_bytes) is int and 10240 <= max_shard_bytes <= 256 * 1024 * 1024,
                "UNSUPPORTED_SHARD_BUDGET")
    single = isinstance(run_root, (str, PathLike))
    if single:
        roots = [Path(run_root)]
    else:
        require(parent_ids is None and type(run_root) in {tuple, list} and bool(run_root)
            and all(type(row) in {tuple, list} and len(row) == 2 for row in run_root), "SOURCE_SELECTION_SCHEMA")
        roots = [Path(root) for root, _ in run_root]
    grid_roots = ()
    if chord_grids is not None:
        require(single and not shared and isinstance(chord_grids, dict) and chord_grids,
            "CHORD_GRID_COMPLETE_RUN_STORAGE")
        grid_roots = tuple(Path(path) for path in chord_grids.values())
    protected = (*roots, *grid_roots, *protected_output_roots(Path(__file__).resolve().parents[3]))
    output = validate_external_root(Path(output_root), protected)
    validate_external_root(output.with_name(output.name + ".export-work"), protected)
    require(resume or not output.exists(), "OUTPUT_ALREADY_EXISTS")
    # Preserve historical preflight rejection without creating output-side files.
    # This collects source metadata once; every current payload alias is still
    # rehashed during writing/reuse under the destination lock.
    if single:
        if (roots[0] / "TEMPORAL_RUN.json").is_file():
            from .temporal_product import TemporalRunSource
            require(parent_ids is None,"TEMPORAL_COMPLETE_PARENT_REQUIRED")
            source=TemporalRunSource(roots[0]).collect()
        elif (roots[0] / "CAPTURE.json").is_file():
            from .capture_source import CaptureSource
            source = CaptureSource(roots[0], parent_ids).collect()
        else:
            source = RunSource(roots[0], parent_ids).collect()
    else:
        from .source_set import RunSourceSet
        source = RunSourceSet(run_root).collect()
    require(not shared or not getattr(source, "scenes", []), "SHARED_SCENES_UNSUPPORTED")
    from .fold_contract import CAPTURE_KIND
    identity = source.identity()
    fold = identity.get("capture_plan", {}).get("profile") == CAPTURE_KIND
    require(not shared or not fold, "SHARED_FOLDS_UNSUPPORTED")
    require(sum(item["size_bytes"] for item in source.files.values()) <= max_payload_bytes,
            "PAYLOAD_BUDGET_EXCEEDED")
    source_ms = (time.perf_counter() - started) * 1000
    safe_mkdir_chain(output.parent)
    from score_data_generator.filesystem.operation_lock import operation_lock
    with operation_lock(output, "export", protected=protected):
        return _export_dataset(source, output, roots=roots, single=single,
            started=started, source_ms=source_ms, parent_ids=parent_ids, storage=storage,
            max_shard_bytes=max_shard_bytes, max_payload_bytes=max_payload_bytes,
            max_physical_bytes=max_physical_bytes, resume=resume, publication_quiescence=publication_quiescence,
            chord_grids=chord_grids)


def _export_dataset(source, output, *, roots, single, started, source_ms,
                    parent_ids=None, storage="tar",
                    max_shard_bytes=64 * 1024 * 1024, max_payload_bytes=1_500_000_000,
                    max_physical_bytes=None, resume=False, publication_quiescence=None, chord_grids=None):
    """No original mutation. Tar and readable-directory modes never duplicate payloads.

    On failure the new staging folder is retained, without a published manifest.
    It is never silently reused or deleted by the next invocation.
    """
    from .shared_storage import SHARED_MODE, SHARED_SCHEMA, SHARED_ORDERING, storage_counts
    shared = storage == SHARED_MODE
    from .fold_contract import CAPTURE_KIND, FOLD_PACKAGE, FOLD_DEFINITIONS, fold_counts
    source_identity = source.identity()
    fold = source_identity.get("capture_plan", {}).get("profile") == CAPTURE_KIND
    require(not shared or not fold, "SHARED_FOLDS_UNSUPPORTED")
    # Another operation may have published after preflight but before this lock.
    require(resume or not output.exists(), "OUTPUT_ALREADY_EXISTS")
    items = [dict(item) for item in source.files.values()]
    grid_assets, charts = {}, []
    if chord_grids is not None:
        from .chord_grid_product import collect_products
        from .capture_source import CaptureSource
        require(type(source) in (RunSource, CaptureSource) and not fold and not getattr(source, 'scenes', []),
            "CHORD_GRID_COMPLETE_LEAD_SOURCE")
        grid_assets, charts = collect_products(source, chord_grids)
        items.extend(item for _, _, item in grid_assets.values())
        items.sort(key=lambda item: item['path'])
    payload_bytes = sum(item["size_bytes"] for item in items)
    require(payload_bytes <= max_payload_bytes, "PAYLOAD_BUDGET_EXCEEDED")
    groups = partition(items, max_shard_bytes) if storage == "tar" else []
    safe_mkdir_chain(output.parent)
    directory(output.parent, "dataset output parent")
    journal = None
    if resume:
        from .export_journal import SharedExportJournal, export_binding
        binding = export_binding(source, items, roots=roots, parent_ids=parent_ids,
            max_shard_bytes=max_shard_bytes, max_payload_bytes=max_payload_bytes,
            max_physical_bytes=max_physical_bytes)
        journal = SharedExportJournal(output, binding)
        stage = journal.stage
    else:
        stage = output.parent / (output.name + ".staging-" + uuid.uuid4().hex)
        stage.mkdir()
    if shared:
        from .validation_session import ValidationSession
        from .shared_writer import write_durable, write_shared_shards
        validation = ValidationSession()

    def payload(item):
        if item['path'] in grid_assets:
            from .contract import read_file
            root, name, _ = grid_assets[item['path']]
            value = read_file(root, name, expected_size=item['size_bytes'], single_link=True)
        else:
            value = source.read_payload(item["path"])
        require(digest(value) == item["sha256"] and len(value) == item["size_bytes"], "SOURCE_CHANGED_DURING_EXPORT")
        if item["media_type"] == "application/json":
            if shared:
                validation.validate_json_bytes(value)
            else:
                portable_text(parse_json_strict(value))
        elif item["media_type"] == "application/mei+xml":
            portable_text(value.decode("utf-8"))
        return value

    shards = []
    if shared:
        blobs, shards = write_shared_shards(stage, items, payload, max_shard_bytes=max_shard_bytes,
            max_physical_bytes=max_physical_bytes, **({"journal": journal} if journal is not None else {}))
    elif storage == "tar":
        (stage / "shards").mkdir()
        for number, group in enumerate(groups):
            path = f"shards/part-{number:05d}.tar"
            written = write_shard(stage / path, group, payload)
            require(written["size_bytes"] <= max_shard_bytes, "ACTUAL_SHARD_BUDGET")
            shards.append({"path": path, **written, "codec": CODEC, "member_count": len(group)})
            for item in group:
                item["storage"] = {"path": path, "member": item["path"]}
    else:
        for item in items:
            path = "data/" + item["path"]
            destination = stage / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(payload(item))
            item["storage"] = {"path": path}
    index = b"".join(canonical_json_bytes(row) + b"\n" for row in source.rows)
    if journal is not None:
        journal.metadata("index.jsonl", index)
    elif shared:
        write_durable(stage / "index.jsonl", index)
    else:
        (stage / "index.jsonl").write_bytes(index)
    clean = sum(row["sample_id"] == row["clean_parent_id"] for row in source.rows)
    manifest = {"schema_version": SCHEMA, "status": "PACKAGE_VERIFIED",
        "status_definition": "bytes/schema/lineage verified; not global feature coverage or corpus admission",
        "source": source_identity, "storage_policy": {"mode": storage, "codec": CODEC if storage == "tar" else "regular-files-v1",
            "ordering": ("lexical payload path; source plan parent then font/page/variant row order" if single else
                "lexical payload path; explicit source selection then plan parent/font/page/variant row order"),
            "max_shard_bytes": max_shard_bytes, "max_payload_bytes": max_payload_bytes},
        "role_definitions": DEFINITIONS, "files": items, "shards": shards, "parents": source.parents,
        "index": {"path": "index.jsonl", "size_bytes": len(index), "sha256": digest(index), "rows": len(source.rows)},
        "counts": {"parents": len(source.parents), "clean_images": clean, "capture_children": len(source.rows) - clean,
            "score_images": len(source.rows), "staff_masks": len(source.rows) * 3, "payload_bytes": payload_bytes,
            "score_png_bytes": sum(source.files[r["roles"]["image"]]["size_bytes"] for r in source.rows)},
        "training_admitted": False, "recognition_prediction": False}
    if fold:
        manifest["schema_version"] = FOLD_PACKAGE
        manifest["role_definitions"] = FOLD_DEFINITIONS
        extra = fold_counts(source.rows, source.files)
        manifest["counts"].update(extra)
        manifest["counts"]["staff_masks"] += extra["fold_masks"]
    from .temporal_product import SOURCE_KIND as TEMPORAL_SOURCE,PACKAGE_SCHEMA as TEMPORAL_PACKAGE,ROLE_DEFINITIONS as TEMPORAL_DEFINITIONS
    if source_identity.get('kind')==TEMPORAL_SOURCE:
        require(not shared and not fold,'TEMPORAL_STORAGE_SCOPE')
        manifest['schema_version']=TEMPORAL_PACKAGE
        manifest['role_definitions']=TEMPORAL_DEFINITIONS
    if shared:
        manifest["schema_version"] = SHARED_SCHEMA
        manifest["storage_policy"].update(codec=CODEC, ordering=SHARED_ORDERING, max_physical_bytes=max_physical_bytes)
        manifest["blobs"] = blobs
        manifest["physical_storage"] = storage_counts(items, blobs, shards)
    if getattr(source, "scenes", []):
        from .scene_contract import SCENE_PACKAGE, scene_counts
        manifest["schema_version"] = SCENE_PACKAGE
        manifest["scenes"] = source.scenes
        extra = scene_counts(source.scenes, source.files)
        manifest["counts"].update(extra)
        manifest["counts"]["score_images"] += extra["raw_scenes"] + extra["page_crops"]
        manifest["counts"]["staff_masks"] += extra["scene_staff_masks"]
        manifest["counts"]["score_png_bytes"] += extra["scene_score_png_bytes"]
    if charts:
        from .chord_grid_product import GRID_PACKAGE, counts
        manifest['schema_version'] = GRID_PACKAGE
        manifest['chord_grids'] = charts
        manifest['counts'].update(counts(charts))
    portable_text(manifest)
    manifest["package_id"] = "dataset-sha256-" + canonical_digest(manifest)
    manifest_bytes = canonical_json_bytes(manifest)
    if shared:
        actual_bytes = manifest["physical_storage"]["physical_shard_bytes"] + len(index) + len(manifest_bytes)
        require(actual_bytes <= max_physical_bytes, "PHYSICAL_PACKAGE_BUDGET_EXCEEDED")
        if journal is not None:
            manifest_name = journal.metadata("manifest.pending.json", manifest_bytes)
        else:
            write_durable(stage / "manifest.pending.json", manifest_bytes)
            manifest_name = "manifest.pending.json"
    else:
        (stage / "manifest.pending.json").write_bytes(manifest_bytes)
        manifest_name = "manifest.pending.json"
    written_ms = (time.perf_counter() - started) * 1000 - source_ms
    from .reader import verify_package
    verify_started = time.perf_counter()
    if journal is not None:
        journal.validate_members(shards, manifest_name)
    verified = verify_package(stage, decode_images=False, _manifest_name=manifest_name,
        **({'_decode_chart_images': True} if charts else {}))
    if journal is not None:
        journal.finish(manifest_bytes)
    else:
        from score_data_generator.filesystem.operation_lock import held_operation_lock
        stage_stat = stage.lstat()
        context = {"operation": "dataset_package_publication_v1", "stage_root": str(stage),
            "output_root": str(output), "package_id": manifest["package_id"],
            "manifest_sha256": digest(manifest_bytes), "index_sha256": digest(index),
            "rename_pairs": [[str(stage / "manifest.pending.json"), str(stage / "manifest.json")],
                [str(stage), str(output)]]}
        if publication_quiescence is not None:
            context.update(stage_inode=[stage_stat.st_dev, stage_stat.st_ino],
                writer_lock=held_operation_lock(output, "export"))
        # The optional cooperating scanner hook covers only the original short
        # rename operations. Verification, writers and all payload reads remain
        # outside it; omitting the hook preserves the existing publication path.
        with (nullcontext() if publication_quiescence is None else publication_quiescence(deepcopy(context))) as ack:
            if publication_quiescence is not None:
                now = time.time()
                require(type(ack) is dict and set(ack) == {"context_sha256", "worker_pid", "expires_at",
                    "open_task_readers", "active_task_scans", "ownership_token"}
                    and ack["context_sha256"] == canonical_digest(context) and ack["worker_pid"] == os.getpid()
                    and type(ack["expires_at"]) in {int, float} and now < ack["expires_at"] <= now + 30
                    and type(ack["open_task_readers"]) is int and ack["open_task_readers"] == 0
                    and type(ack["active_task_scans"]) is int and ack["active_task_scans"] == 0
                    and type(ack["ownership_token"]) is str and bool(ack["ownership_token"]), "EXPORT_PUBLICATION_QUIESCENCE_ACK")
                directory(stage, "export publication stage")
                current = stage.lstat()
                require([current.st_dev, current.st_ino] == context["stage_inode"]
                    and held_operation_lock(output, "export") == context["writer_lock"]
                    and digest((stage / "manifest.pending.json").read_bytes()) == context["manifest_sha256"]
                    and digest((stage / "index.jsonl").read_bytes()) == context["index_sha256"], "EXPORT_PUBLICATION_QUIESCENCE_BINDING")
            (stage / "manifest.pending.json").rename(stage / "manifest.json")
            require(not output.exists(), "OUTPUT_APPEARED_DURING_EXPORT")
            stage.rename(output)
    return {**verified, "counts": manifest["counts"], "storage": storage,
        **({"recovery": journal.metrics} if journal is not None else {}),
        "timing_ms": {"source_content_verification": source_ms, "export_write": written_ms,
            "package_verification": (time.perf_counter() - verify_started) * 1000,
            "total": (time.perf_counter() - started) * 1000}}
