"""Normal diffuse light plus declared procedural shadows; no scene queries."""
import math
from score_data_generator.optics.appearance_policy import normalize_illumination,ILLUMINATION_ROLES
from score_data_generator.optics.radiance import world_frame,count


def apply_illumination(image,policy,*,world_normals,seed,counters=None):
    import numpy as np
    policy=normalize_illumination(policy);h,w=image.shape[:2]
    receipt={'schema_version':'procedural_page_illumination_v1','policy':policy,'seed':seed,
        'frame':'SOURCE_PAPER_UV','roles':dict(ILLUMINATION_ROLES),
        'shadow_scope':'declared_procedural_illumination_not_geometric_cast_shadow',
        'geometry_visibility_change':'NONE','scene_or_bvh_calls':0,'stochastic_parameters':'NONE'}
    if policy['strength']==0:
        return image,{'illumination_direct_visibility':np.ones((h,w),np.float32),
            'illumination_gain_over_two':np.full((h,w),.5,np.float32)},receipt
    from score_data_generator.optics.illumination_field import illumination_fields
    _,normal=world_frame(None,world_normals,(h,w))
    visibility,gain=illumination_fields(policy,normal,(h,w))
    result=image*gain[...,None]
    receipt['observed_gain_range']=[float(gain.min()),float(gain.max())]
    count(counters,'illumination_pixels',w*h);count(counters,'illumination_evaluations')
    return result.astype(np.float32),{'illumination_direct_visibility':visibility.astype(np.float32),
        'illumination_gain_over_two':(gain/2).astype(np.float32)},receipt
