"""Exact invocation-local transport of source geometry into serialized targets."""
from hashlib import sha256
from score_data_generator.contracts import canonical_json_bytes


def transported_payloads(staff, visual, document, targets, transform, lineage, *, context, source=None):
    from score_data_generator.degradation.capture_geometry import warp_capture_modern_truth
    from score_data_generator.degradation.staff_v3 import warp_staff_truth_v3
    from score_data_generator.supervision.staff_targets import transform_staff_targets
    from .capture_products import target_payloads

    with context.measure("geometry_input_binding"):
        if source is None:
            binding = sha256(canonical_json_bytes({"policy": "exact_source_geometry_payloads_v1",
                "staff": staff, "visual": visual, "document": document, "lineage": lineage,
                "transform": transform.as_mapping(), "target_metadata": targets.metadata,
                "target_bytes": {role: sha256(getattr(targets, role + "_png")).hexdigest()
                    for role in ("amodal_staff_coverage", "nonstaff_foreground_coverage", "overlap_ignore", "sampling_valid_mask")}})).hexdigest()
            context.count("geometry_full_input_bindings")
        else:
            from .geometry_inputs import GeometryInputs
            if not isinstance(source, GeometryInputs):
                raise ValueError("GEOMETRY_INPUT_SOURCE")
            binding = source.binding(transform, lineage)
            context.count("geometry_owned_input_bindings")

    def build():
        owned = source.inputs() if source is not None else None
        source_staff = owned["staff"] if owned is not None else staff
        source_visual = owned["visual"] if owned is not None else visual
        source_document = owned["document"] if owned is not None else document
        source_targets = source.targets() if source is not None else targets
        with context.measure("staff_target_sampling"):
            degraded = transform_staff_targets(source_targets, transform, context=context)
        with context.measure("vector_truth_transport"):
            transported_staff = warp_staff_truth_v3(source_staff, transform)
            modern = warp_capture_modern_truth(source_visual, transform)
            fragments = [fragment for chain in source_document["chains"] for fragment in chain["fragments"]
                if fragment["page_no"] == lineage["page_no"]]
            doc = warp_capture_modern_truth({"coordinate_space": "CLEAN_PX", "fragments": fragments}, transform)
        with context.measure("truth_and_target_serialization"):
            truth = {"schema_version": "omr_degraded_truth_core_v3", "staff_truth": transported_staff,
                "visual_truth": modern, "document_fragments": doc["fragments"], **lineage}
            return {"truth.json": canonical_json_bytes(truth),
                **{"staff_targets/" + name: value for name, value in target_payloads(degraded).items()}}

    return context.geometry_payloads(binding, build)
