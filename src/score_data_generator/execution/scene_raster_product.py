"""Opt-in scene preparation using the shared geometric quadrature and material."""
from copy import deepcopy
from dataclasses import replace
import io
import math


def prepare_partial_scene(plan,pages,model,mappings):
    import numpy as np
    from PIL import Image
    from score_data_generator.degradation.sheet_material import build_sheet_material
    from score_data_generator.geometry.scene_query import SceneQuery
    from score_data_generator.geometry.scene_sampling import SceneSamplingPlan,SCENE_SAMPLING_POLICY,sample_scene_fields
    from score_data_generator.geometry.sheet_map import SheetMap
    from score_data_generator.dataset.contract import canonical_digest
    from score_data_generator.materials.policy import SHEET_ARRAY_ROLES
    from score_data_generator.supervision.staff_targets import _package

    query=SceneQuery(tuple((row["surface_id"],mapping) for row,mapping in zip(model["surfaces"],mappings,strict=True)))
    sampling=SceneSamplingPlan(query)
    sources,material={},{}
    for index,page in enumerate(pages):
        sid=index+1;mapping=dict(query.surfaces)[sid]
        with Image.open(io.BytesIO(page.clean_png)) as image:
            rgb=np.asarray(image.convert("RGB"),dtype=np.uint8)
        _,fields,receipt,components=build_sheet_material(rgb,plan["material"],mapping.surface,
            seed=(plan["seed"]+index)%(2**63),camera_position_mm=mapping.camera.position_mm(),return_light_components=True)
        for name,payload in (("amodal_staff_coverage",page.targets.amodal_staff_coverage_png),
            ("nonstaff_coverage",page.targets.nonstaff_foreground_coverage_png)):
            if payload is None: raise ValueError("SCENE_SOURCE_ISOLATED_FOREGROUND_REQUIRED")
            with Image.open(io.BytesIO(payload)) as image:
                fields[name]=np.asarray(image.convert("L"),dtype=np.float32)/255
        sources[sid]={**fields,**components};material[sid]=receipt
    light=np.asarray(plan["material"]["light_direction_world"],dtype=float)
    roles={row["surface_id"]:row["role"] for row in model["surfaces"]}
    def shade(sid,fields,u,v,normal,visibility):
        if sid in (1,2):
            return fields["ambient_rgb"]+fields["direct_rgb"]*visibility[:,None]
        base=np.asarray((.045,.065,.08))
        if "page_stack" in roles[sid]:
            strata=.80+.14*np.cos(v*math.pi*120)**12
            base=strata[:,None]*np.asarray((.86,.80,.66))
        diffuse=(.55+.45*np.maximum(normal@light,0.)*visibility)/(.55+.45*max(float(light[2]),0.))
        return base*diffuse[:,None]
    counters={}
    rgb,fields,directional=sample_scene_fields(sampling,sources,light=light,
        cast_shadow=plan["capture_policy"]["cast_shadow"],shade=shade,counters=counters)
    ids,coverage,boundary,depth,uv,valid=sampling.centers(counters)
    del depth,uv,sources
    result=[]
    query_key=canonical_digest({"geometry":model,"sampling_policy":SCENE_SAMPLING_POLICY})
    for index,page in enumerate(pages):
        sid=index+1;mapping=dict(query.surfaces)[sid];box=sampling.boxes[sid]
        local_camera=replace(mapping.camera,width=box[2]-box[0],height=box[3]-box[1],
            principal_point_px=(mapping.camera.principal_point_px[0]-box[0],mapping.camera.principal_point_px[1]-box[1]))
        local_map=SheetMap(mapping.surface,local_camera)
        values=fields[sid]
        staff,foreground=(np.rint(values[k]*255).clip(0,255).astype(np.uint8) for k in ("amodal_staff_coverage","nonstaff_coverage"))
        # The inherited amodal target stays on its full inverse-defined chart.
        # Visibility is separately named and never replaces this validity mask.
        staff[~valid[sid]]=0
        metadata=deepcopy(page.targets.metadata)
        metadata.update(coordinate_space="DEGRADED_PX",clean_to_degraded_frame=local_map.as_mapping(),
            clean_target_sha256=page.targets.metadata["payload_sha256"],
            antialiasing=SCENE_SAMPLING_POLICY,isolated_pass_count=0,source_isolated_passes_reused=True)
        metadata["definitions"]["overlap_ignore"]="binary_intersection_of_separately_geometrically_sampled_staff_and_nonstaff_ink_supports"
        targets=_package(Image.fromarray(staff),Image.fromarray(((staff>0)&(foreground>0)).astype(np.uint8)*255),
            Image.fromarray(valid[sid].astype(np.uint8)*255),metadata)
        amodal=float(values["leaf_coverage"].sum(dtype=float))
        visible=float(values["geometrically_visible_page_coverage"].sum(dtype=float))
        if amodal<=0 or visible/amodal<.6: raise ValueError("SCENE_BOUNDED_PAGE_VISIBILITY")
        receipt={"schema_version":"frontmost_scene_leaf_raster_v1","sampling_policy":SCENE_SAMPLING_POLICY,
            "sampling_context_key":query_key,"source_frame_size":[mapping.source_width,mapping.source_height],
            "target_frame_size":[box[2]-box[0],box[3]-box[1]],"material_parameters":material[sid],
            "coverage_role":"amodal_leaf_quadrature_separate_from_frontmost_visibility",
            "triangle_id_role":"exact_center_triangle_or_minus_one","depth_role":"exact_center_camera_depth_mm_background_infinite",
            "exact_visible_glyph_ink":"NOT_COMPUTED"}
        result.append({"fields":{k:values[k] for k in (*SHEET_ARRAY_ROLES,"leaf_coverage")},
            "visibility":{k:values[k] for k in ("geometrically_visible_page_coverage","geometrically_visible_staff_coverage")},
            "targets":targets,"receipt":receipt,"box":box,
            "projected_visible_page_fraction":visible/amodal})
    return {"query":query,"canvas":rgb,"surface_id":ids,"coverage":coverage,"boundary_ignore":boundary,
        "directional_light_visibility":directional,"pages":result,"query_counters":counters}
