"""Portable actual-clean page occupancy, reconstructed from joined geometry."""
from .contract import canonical_digest, require


def load_page_occupancy(dataset, row, render, semantic, json, *, _inputs=None):
    if "page_occupancy" not in render:
        return None
    from score_data_generator.geometry.page_occupancy import measure_page_occupancy
    if _inputs is None:
        engraving = json(render["engraving"])
    else:
        from .clean_observation_inputs import CleanObservationInputs
        require(type(_inputs) is CleanObservationInputs, "CLEAN_OBSERVATION_INPUT_OWNER")
        owned = _inputs.values()
        semantic, engraving, visual, staff = (owned[k] for k in ("semantic", "engraving", "visual", "staff"))
    require(engraving.get("page_layout") is not None, "PAGE_OCCUPANCY_POLICY_REQUIRED")
    from .page_policy import selected_page_policy
    require(engraving["page_layout"] == selected_page_policy(dataset.parents[row["parent_id"]], row.get("view_id")),
        "PAGE_OCCUPANCY_SOURCE_POLICY_BINDING")
    from .page_policy import validate_page_engraving
    if _inputs is None:
        clean = dataset.by_id[row["clean_parent_id"]]
        visual, staff = json(clean["roles"]["visual"]), json(clean["roles"]["staff_truth"])
    recorded = render["page_occupancy"][row["page_no"] - 1]
    def verify():
        validate_page_engraving(engraving["page_layout"], engraving, semantic, render)
        actual = measure_page_occupancy(semantic, engraving, visual, staff,
            collision_status=recorded["destructive_collision_status"])
        require(actual["status"] == "PASSED" and canonical_digest(recorded) == canonical_digest(actual), "PAGE_OCCUPANCY_ACTUAL_GEOMETRY")
        return actual
    session = getattr(dataset, "session", None)
    if session is None:
        actual = verify()
    else:
        from .validation_session import clean_observation_binding
        key = clean_observation_binding(dataset, row, render, semantic, engraving, visual, staff, recorded, inputs=_inputs)
        actual = session.validated_json(("page_occupancy", key), verify)
    return {"measurement_frame": "CLEAN_PX", "clean_parent_id": row["clean_parent_id"],
        "engraving": engraving, "actual": actual}
