"""Portable scene readback, including exact source graph/frame transport.

Only pure geometry, packaged clean truth, Pillow and NumPy are required.
No score generator, rasterizer, resource cache or rendering module is loaded.
"""
from __future__ import annotations

from .contract import MASK_ROLES, canonical_digest, require
from .sample import _array, load_sample
from .scene_contract import SCENE_GEOMETRY
from .png import validate_png_header


def load_scene(dataset,row,*,decode_images=True,counters=None):
    from score_data_generator.geometry.book_scene import build_compiled_book_scene, scene_center_visibility
    from score_data_generator.geometry.capture_transport import warp_capture_modern_truth
    from score_data_generator.geometry.staff_transport import warp_staff_truth_v3
    geometry = dataset.json(row["roles"]["geometry"])
    require(type(geometry) is dict and set(geometry) == {"schema_version", "plan", "geometry", "leaf_receipts", "coverage_role", "boundary_role"}
        and geometry.get("schema_version") == SCENE_GEOMETRY,"SCENE_GEOMETRY_SCHEMA")
    require(geometry["coverage_role"] == "binary_center_geometric_occupancy_fractional_leaf_coverage_separate"
        and geometry["boundary_role"] == "adjacent_center_surface_transition_ignore_not_visible_ink", "SCENE_GEOMETRY_ROLES")
    plan = geometry["plan"]
    from score_data_generator.geometry.scene_policy import normalize_scene_plan
    require(normalize_scene_plan(plan) == plan,"SCENE_GEOMETRY_CANONICAL_POLICY")
    partial="capture_policy" in plan
    require(row.get("capture_policy")==plan.get("capture_policy",{}).get("policy_id"),"SCENE_CAPTURE_POLICY_BINDING")
    from .scene_contract import SCENE_ROLES,PARTIAL_SCENE_ROLES,GEOMETRIC_VISIBILITY_ROLES
    require(set(row["roles"])==set(PARTIAL_SCENE_ROLES if partial else SCENE_ROLES),"SCENE_ROLES")
    require(all(set(p.get("geometric_visibility",{}))==(set(GEOMETRIC_VISIBILITY_ROLES) if partial else set())
        for p in row["pages"]),"SCENE_GEOMETRIC_VISIBILITY_ROLES")
    require(plan["scene_id"] == row["scene_id"] and plan["pages"] == [
        {"sample_id":p["clean_sample_id"],"clean_image_sha256":p["clean_image_sha256"]} for p in row["pages"]],
        "SCENE_GEOMETRY_PAGE_BINDING")
    source = getattr(dataset,"manifest",{}).get("source",{})
    if source.get("kind") == "accepted_clean_capture_scene_source_v1":
        matched = [p for p in source["scene_plan"] if p["scene_id"] == row["scene_id"]]
        require(matched == [plan],"SCENE_GEOMETRY_REQUEST_BINDING")
    sizes = [dataset.by_id[p["clean_sample_id"]]["raster_size"] for p in row["pages"]]
    expected_model,mappings = build_compiled_book_scene(plan,sizes,counters=counters)
    model = geometry["geometry"]
    require(canonical_digest(expected_model) == canonical_digest(model),"SCENE_DECLARED_MODEL_RECOMPUTATION")
    require(model["raster_size"] == row["raster_size"] and len(geometry["leaf_receipts"]) == 2,"SCENE_OUTPUT_FRAME")
    payloads = {k:dataset.payload(path) for k,path in row["roles"].items() if k != "geometry"}
    for key, data in payloads.items():
        validate_png_header(data,"RGB" if key == "image" else "L",row["raster_size"])
    arrays = {k:_array(data,"RGB" if k == "image" else "L",row["raster_size"])
        for k,data in payloads.items()} if decode_images else payloads
    pages = []
    clean_pages=None;query=None
    if partial:
        from score_data_generator.geometry.scene_query import SceneQuery
        query=SceneQuery(tuple((surface["surface_id"],mapping) for surface,mapping in zip(expected_model["surfaces"],mappings,strict=True)))
        clean_pages=[load_sample(dataset,dataset.by_id[p["clean_sample_id"]],decode_images=False) for p in row["pages"]]
    if decode_images:
        import numpy as np
        if partial:
            from .scene_visibility import recompute_scene_visibility
            visibility_expected=recompute_scene_visibility(query,clean_pages,plan,counters=counters)
            ids,coverage,boundary,depth,uv=(visibility_expected[k] for k in ("surface_id","coverage","boundary_ignore","depth_mm","page_uv"))
            require(np.array_equal(arrays["directional_light_visibility"],visibility_expected["directional_light_visibility"]),
                "SCENE_DIRECTIONAL_LIGHT_VISIBILITY")
        else:
            ids,coverage,boundary,depth,uv = scene_center_visibility(model,mappings=mappings)
        for key,expected in (("surface_id",ids),("coverage",coverage),("boundary_ignore",boundary)):
            require(np.array_equal(arrays[key],expected),"SCENE_GEOMETRIC_ARRAY_RECOMPUTATION_"+key.upper())
    for index,page in enumerate(row["pages"]):
        clean_row = dataset.by_id[page["clean_sample_id"]]
        require(dataset.files[clean_row["roles"]["image"]]["sha256"] == page["clean_image_sha256"],"SCENE_PAGE_CONTENT_BINDING")
        clean = clean_pages[index] if partial else load_sample(dataset,clean_row,decode_images=False)
        mapping = mappings[index]
        truth = dataset.json(page["roles"]["truth"])
        require(type(truth) is dict and set(truth) == {"schema_version","scene_id","surface_id","clean_sample_id",
            "clean_image_sha256","staff_truth","visual_truth","document_fragments","geometry_visibility","visible_glyph_ink"} | ({"geometric_visibility"} if partial else set())
            and truth.get("schema_version") == "omr_scene_page_truth_v1" and truth["scene_id"] == row["scene_id"]
            and truth["surface_id"] == index+1 and truth["clean_sample_id"] == page["clean_sample_id"]
            and truth["clean_image_sha256"] == page["clean_image_sha256"],"SCENE_PAGE_TRUTH_LINEAGE")
        require(truth["geometry_visibility"] == ("AMODAL_PAGE_WITH_SEPARATE_GEOMETRIC_VISIBILITY" if partial else "AMODAL_PAGE_FULLY_FRONTMOST")
            and truth["visible_glyph_ink"] == "NOT_COMPUTED","SCENE_PAGE_TRUTH_MEANINGS")
        if partial:
            from score_data_generator.geometry.scene_fragments import geometric_visibility
            require(truth["geometric_visibility"]==geometric_visibility(truth,query,index+1),"SCENE_GEOMETRIC_FRAGMENT_RECOMPUTATION")
        staff = warp_staff_truth_v3(clean["staff_truth"],mapping)
        visual = warp_capture_modern_truth(clean["visual"],mapping)
        fragments = [f for c in clean["document"]["chains"] for f in c["fragments"] if f["page_no"] == page["page_no"]]
        fragments = warp_capture_modern_truth({"coordinate_space":"CLEAN_PX","fragments":fragments},mapping)["fragments"]
        require(canonical_digest(staff) == canonical_digest(truth["staff_truth"])
            and canonical_digest(visual) == canonical_digest(truth["visual_truth"])
            and canonical_digest(fragments) == canonical_digest(truth["document_fragments"]),"SCENE_FULL_GRAPH_TRANSPORT")
        metadata = dataset.json(page["roles"]["staff_metadata"])
        require(metadata["page_id"] == page["page_id"] and metadata["raster_size"] == row["raster_size"]
            and metadata["coordinate_space"] == "DEGRADED_PX"
            and canonical_digest(metadata["clean_to_degraded_frame"]) == canonical_digest(mapping.as_mapping())
            and metadata["clean_target_sha256"] == clean["staff_metadata"]["payload_sha256"],"SCENE_STAFF_TARGET_FRAME")
        require(metadata["training_admitted"] is False and metadata["recognition_prediction"] is False
            and metadata["visible_staff_ink"] == {"status":"NOT_COMPUTED"}
            and metadata["rendered_staff_contribution"] == {"status":"NOT_COMPUTED"}
            and metadata["source_isolated_passes_reused"] is True and metadata["isolated_pass_count"] == 0,
            "SCENE_STAFF_TARGET_SCOPE")
        require(metadata["source_strokes"] == clean["staff_metadata"]["source_strokes"]
            and metadata["final_svg_sha256"] == clean["staff_metadata"]["final_svg_sha256"]
            and metadata["staff_instance_count"] == len(staff["surfaces"]),"SCENE_STAFF_SOURCE_BINDING")
        if partial:
            from score_data_generator.geometry.scene_sampling import SCENE_SAMPLING_POLICY
            require(metadata["antialiasing"]==SCENE_SAMPLING_POLICY,"SCENE_STAFF_SAMPLING_POLICY")
        targets = {k:dataset.payload(page["roles"][k]) for k in MASK_ROLES}
        for k in MASK_ROLES:
            require(dataset.files[page["roles"][k]]["sha256"] == metadata["payload_sha256"][k],"SCENE_TARGET_CONTENT")
        appearance = {k:dataset.payload(path) for k,path in page["appearance"].items()}
        receipt = geometry["leaf_receipts"][index]
        from .scene_material import validate_scene_material_receipt, validate_scene_material_arrays
        validate_scene_material_receipt(receipt,page,plan,mapping,index,model=model)
        visible_arrays={k:dataset.payload(path) for k,path in page.get("geometric_visibility",{}).items()}
        box = page["crop"]["box_xyxy"]
        crop = dataset.payload(page["crop"]["image"])
        for data in (*targets.values(), *appearance.values(), *visible_arrays.values()):
            validate_png_header(data,"L",row["raster_size"])
        validate_png_header(crop,"RGB",[box[2]-box[0],box[3]-box[1]])
        if decode_images:
            from score_data_generator.geometry.sheet_locations import sheet_raster_locations
            targets = {k:_array(data,"L",row["raster_size"]) for k,data in targets.items()}
            appearance = {k:_array(data,"L",row["raster_size"]) for k,data in appearance.items()}
            validate_scene_material_arrays(appearance,plan["material"],row["raster_size"],box)
            crop = _array(crop,"RGB",[box[2]-box[0],box[3]-box[1]])
            require(np.array_equal(crop,arrays["image"][box[1]:box[3],box[0]:box[2]]),"SCENE_CROP_EXACT_RAW_PIXELS")
            if partial:
                valid=visibility_expected["pages"][index]["domain"]
                require(np.array_equal(targets["amodal_staff_coverage"],visibility_expected["pages"][index]["amodal_staff_coverage"]),
                    "SCENE_AMODAL_STAFF_RECOMPUTATION")
                visible_arrays={k:_array(data,"L",row["raster_size"]) for k,data in visible_arrays.items()}
                for name,expected in visibility_expected["pages"][index]["arrays"].items():
                    require(np.array_equal(visible_arrays[name],expected),"SCENE_GEOMETRIC_VISIBILITY_ARRAY_"+name.upper())
                require(not np.any(visible_arrays["geometrically_visible_staff_coverage"]>targets["amodal_staff_coverage"]),
                    "SCENE_VISIBLE_STAFF_AMODAL_BOUND")
            else:
                _,_,_,triangle = sheet_raster_locations(mapping)
                valid = triangle >= 0
            require(np.array_equal(targets["sampling_valid_mask"] != 0,valid)
                and (partial or not np.any(valid & (ids != index+1))),"SCENE_PAGE_VISIBLE_GEOMETRY")
            require(np.any(targets["amodal_staff_coverage"]) and not np.any((targets["amodal_staff_coverage"] > 0) & ~valid)
                and not np.any((targets["overlap_ignore"] > 0) & (targets["amodal_staff_coverage"] == 0)),"SCENE_STAFF_SUPPORT_DOMAIN")
            for key in MASK_ROLES[1:]:
                require(not np.any((targets[key] != 0) & (targets[key] != 255)),"SCENE_BINARY_TARGET")
        pages.append({**page,**targets,"truth":truth,"semantic":clean["semantic"],"alignment":clean["alignment"],
            "document":clean["document"],"mei":clean["mei"],"appearance_arrays":appearance,"crop_image":crop,
            "crop_frame":{"to_scene_translation_px":box[:2],"size_px":[box[2]-box[0],box[3]-box[1]],
                "truth_frame":"SCENE_PX","inverse":"crop_to_scene_then_surface_inverse_to_clean"},
            "staff_metadata":metadata,"transform":mapping.as_mapping(),"visible_glyph_ink":{"status":"NOT_COMPUTED"}})
        if partial:pages[-1]["geometric_visibility_arrays"]=visible_arrays
    return {"scene_id":row["scene_id"],**arrays,"geometry":geometry,"pages":pages,
        **({"depth_mm":depth,"page_uv":uv} if decode_images else {}),
        "array_roles":{"surface_id":"categorical_frontmost_surface_center","depth_mm":"derived_camera_depth_background_infinite",
            "page_uv":"derived_frontmost_printed_page_uv_background_nan","coverage":"binary_center_occupancy_fractional_leaf_coverage_separate",
            "boundary_ignore":"surface_transition_ignore_not_ink",**({"directional_light_visibility":
                "shared_AA_frontmost_directional_light_visibility_background_zero_not_ink"} if partial else {})},"visible_glyph_ink":{"status":"NOT_COMPUTED"}}
