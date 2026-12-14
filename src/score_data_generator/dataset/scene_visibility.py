"""Independent geometric partial-capture targets from packaged clean coverage."""
from .contract import require
from .sample import _array


def recompute_scene_visibility(query,clean_pages,plan,*,counters=None):
    import numpy as np
    from score_data_generator.geometry.scene_sampling import SceneSamplingPlan,sample_scene_fields
    sampling=SceneSamplingPlan(query)
    sources={index+1:{"amodal_staff_coverage":_array(page["amodal_staff_coverage"],"L",
        page["visual"]["raster_size"]).astype(np.float32)/255} for index,page in enumerate(clean_pages)}
    _,pages,directional=sample_scene_fields(sampling,sources,light=plan["material"]["light_direction_world"],
        cast_shadow=plan["capture_policy"]["cast_shadow"],counters=counters)
    ids,coverage,boundary,depth,uv,valid=sampling.centers(counters)
    w,h=query.surfaces[0][1].width,query.surfaces[0][1].height
    output=[]
    for sid in (1,2):
        fields=pages[sid];box=sampling.boxes[sid]
        amodal=float(fields["leaf_coverage"].sum(dtype=float))
        visible=float(fields["geometrically_visible_page_coverage"].sum(dtype=float))
        require(amodal>0 and visible/amodal>=.6,"SCENE_BOUNDED_PAGE_VISIBILITY")
        arrays={}
        for name in ("geometrically_visible_page_coverage","geometrically_visible_staff_coverage"):
            full=np.zeros((h,w),dtype=np.uint8)
            full[box[1]:box[3],box[0]:box[2]]=np.rint(fields[name]*255).clip(0,255).astype(np.uint8)
            arrays[name]=full
        domain=np.zeros((h,w),dtype=bool)
        domain[box[1]:box[3],box[0]:box[2]]=valid[sid]
        staff=np.zeros((h,w),dtype=np.uint8)
        staff[box[1]:box[3],box[0]:box[2]]=np.rint(fields["amodal_staff_coverage"]*255).clip(0,255).astype(np.uint8)
        staff[~domain]=0
        output.append({"arrays":arrays,"domain":domain,"amodal_staff_coverage":staff,
            "projected_visible_page_fraction":visible/amodal})
    return {"surface_id":ids,"coverage":coverage,"boundary_ignore":boundary,"depth_mm":depth,"page_uv":uv,
        "directional_light_visibility":np.rint(directional*255).clip(0,255).astype(np.uint8),"pages":output}
