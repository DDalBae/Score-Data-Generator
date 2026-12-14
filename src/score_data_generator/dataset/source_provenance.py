"""Portable source-set provenance joins, independent of run-store access."""
import re

from .contract import canonical_digest, require

SOURCE_SET = "accepted_run_source_set_v1"


def origin_id(origin):
    return "run-source-sha256-" + canonical_digest({k: v for k, v in origin.items() if k != "origin_id"})


def _digest(value):
    return type(value) is str and re.fullmatch("[a-f0-9]{64}", value) is not None


def _host_origin(identity):
    resources = identity.get("resource_binding", {})
    if "host_runtime_identity" in identity or "host_profile" in resources:
        from score_data_generator.contracts.host_profile import validate_host_runtime
        runtime = identity.get("host_runtime_identity")
        require(type(runtime) is dict and "host_profile" in resources, "SOURCE_HOST_RUNTIME_REQUIRED")
        validate_host_runtime(resources, runtime)
        require(canonical_digest(dict(algorithms=identity["algorithms"], resource_binding=resources,
            runtime_identity=runtime)) == identity["execution_binding_sha256"], "SOURCE_HOST_EXECUTION_DIGEST")


def validate_source_provenance(source, parents):
    """Old single-run source dictionaries stay unchanged; new sets bind all parents."""
    from .capture_source import CAPTURE_SOURCE, validate_capture_provenance
    from .scene_contract import SCENE_SOURCE, validate_scene_provenance
    if source.get("kind") == SCENE_SOURCE:
        return validate_scene_provenance(source, parents)
    if source.get("kind") == CAPTURE_SOURCE:
        return validate_capture_provenance(source, parents)
    if "kind" not in source and "runs" not in source and not any("source_origin_id" in p for p in parents):
        _host_origin(source)
        from .print_allocation import validate_origin_allocation
        validate_origin_allocation(source, parents)
        from .accompaniment_patterns import validate_origin_accompaniment
        validate_origin_accompaniment(source, parents)
        from .meter_timeline import validate_origin_meter_timeline
        validate_origin_meter_timeline(source, parents)
        from .measure_repeats import validate_origin_repeats
        validate_origin_repeats(source, parents)
        from .beat_repeats import validate_origin_repeats as validate_origin_beat_repeats
        validate_origin_beat_repeats(source, parents)
        from .piano_layout import validate_origin_layout
        validate_origin_layout(source, parents)
        from .text_lanes import validate_origin_text_lanes
        validate_origin_text_lanes(source, parents)
        from .part_labels import validate_origin_part_labels
        validate_origin_part_labels(source, parents)
        from .ensemble_interaction import validate_origin_interaction
        validate_origin_interaction(source, parents)
        from score_data_generator.notation.view_bundles import validate_origin_bundle
        validate_origin_bundle(source, parents)
        from .quartet_authority import validate_origin_authority
        validate_origin_authority(source, parents)
        from .instrumental_authority import validate_origin_authority as validate_instrumental_origin
        validate_instrumental_origin(source, parents)
        from .harmony_source_authority import validate_origin_authority as validate_harmony_origin
        validate_harmony_origin(source, parents)
        from .composition_source_authority import validate_origin_authority as validate_composition_origin
        validate_composition_origin(source, parents)
        from .pedal_timeline import validate_origin_authority as validate_pedal_origin
        validate_pedal_origin(source, parents)
        from .percussion_techniques import validate_origin_authority as validate_percussion_origin
        validate_percussion_origin(source, parents)
        from .fretted_source import validate_origin_authority as validate_fretted_origin
        validate_fretted_origin(source, parents)
        return
    require(type(source) is dict and set(source) == {"kind", "runs", "selected_parent_count"}
        and source["kind"] == SOURCE_SET and type(source["runs"]) is list and bool(source["runs"]), "SOURCE_SET_SCHEMA")
    require(type(source["selected_parent_count"]) is int and source["selected_parent_count"] == len(parents), "SOURCE_SET_PARENT_COUNT")
    parent_map = {p["parent_id"]: p for p in parents}
    require(len(parent_map) == len(parents), "SOURCE_SET_PARENT_IDS")
    origins, bound, run_digests = set(), set(), set()
    for origin in source["runs"]:
        require(type(origin) is dict and set(origin) == {"origin_id", "identity", "run_journal_sha256", "parent_records"}, "SOURCE_ORIGIN_SCHEMA")
        require(origin["origin_id"] == origin_id(origin) and origin["origin_id"] not in origins, "SOURCE_ORIGIN_DIGEST_OR_DUPLICATE")
        origins.add(origin["origin_id"])
        identity = origin["identity"]
        require(type(identity) is dict and all(_digest(identity.get(k)) for k in
            ("run_owner_sha256", "run_result_sha256", "execution_binding_sha256", "source_coverage_sha256"))
            and _digest(origin["run_journal_sha256"]), "SOURCE_ORIGIN_RUN_DIGEST")
        _host_origin(identity)
        run_key = (identity["run_owner_sha256"], identity["run_result_sha256"], origin["run_journal_sha256"])
        require(run_key not in run_digests, "SOURCE_ORIGIN_DUPLICATE_RUN")
        run_digests.add(run_key)
        records = origin["parent_records"]
        require(type(records) is list and bool(records) and type(identity.get("selected_parent_count")) is int
            and identity["selected_parent_count"] == len(records), "SOURCE_ORIGIN_SELECTED_COUNT")
        for record in records:
            require(type(record) is dict and set(record) == {"parent_id", "source_record_sha256", "source_content_sha256"}
                and all(_digest(record[k]) for k in ("source_record_sha256", "source_content_sha256")), "SOURCE_ORIGIN_RECORD_SCHEMA")
            parent_id = record["parent_id"]
            require(parent_id in parent_map and parent_id not in bound, "SOURCE_ORIGIN_PARENT_MEMBERSHIP")
            parent = parent_map[parent_id]
            require(parent.get("source_origin_id") == origin["origin_id"] and all(parent.get(k) == record[k]
                for k in ("source_record_sha256", "source_content_sha256")), "SOURCE_ORIGIN_PARENT_BINDING")
            bound.add(parent_id)
        from .print_allocation import validate_origin_allocation
        validate_origin_allocation(identity, [parent_map[r["parent_id"]] for r in records])
        from .accompaniment_patterns import validate_origin_accompaniment
        validate_origin_accompaniment(identity, [parent_map[r["parent_id"]] for r in records])
        from .meter_timeline import validate_origin_meter_timeline
        validate_origin_meter_timeline(identity, [parent_map[r["parent_id"]] for r in records])
        from .measure_repeats import validate_origin_repeats
        validate_origin_repeats(identity, [parent_map[r["parent_id"]] for r in records])
        from .beat_repeats import validate_origin_repeats as validate_origin_beat_repeats
        validate_origin_beat_repeats(identity, [parent_map[r["parent_id"]] for r in records])
        from .piano_layout import validate_origin_layout
        validate_origin_layout(identity, [parent_map[r["parent_id"]] for r in records])
        from .text_lanes import validate_origin_text_lanes
        validate_origin_text_lanes(identity, [parent_map[r["parent_id"]] for r in records])
        from .part_labels import validate_origin_part_labels
        validate_origin_part_labels(identity, [parent_map[r["parent_id"]] for r in records])
        from .ensemble_interaction import validate_origin_interaction
        validate_origin_interaction(identity, [parent_map[r["parent_id"]] for r in records])
        from score_data_generator.notation.view_bundles import validate_origin_bundle
        validate_origin_bundle(identity, [parent_map[r["parent_id"]] for r in records])
        from .quartet_authority import validate_origin_authority
        validate_origin_authority(identity, [parent_map[r["parent_id"]] for r in records])
        from .instrumental_authority import validate_origin_authority as validate_instrumental_origin
        validate_instrumental_origin(identity, [parent_map[r['parent_id']] for r in records])
        from .harmony_source_authority import validate_origin_authority as validate_harmony_origin
        validate_harmony_origin(identity, [parent_map[r["parent_id"]] for r in records])
        from .composition_source_authority import validate_origin_authority as validate_composition_origin
        validate_composition_origin(identity, [parent_map[r["parent_id"]] for r in records])
        from .pedal_timeline import validate_origin_authority as validate_pedal_origin
        validate_pedal_origin(identity, [parent_map[r['parent_id']] for r in records])
        from .percussion_techniques import validate_origin_authority as validate_percussion_origin
        validate_percussion_origin(identity, [parent_map[r['parent_id']] for r in records])
        from .fretted_source import validate_origin_authority as validate_fretted_origin
        validate_fretted_origin(identity, [parent_map[r['parent_id']] for r in records])
    require(bound == set(parent_map), "SOURCE_SET_UNBOUND_PARENT")
