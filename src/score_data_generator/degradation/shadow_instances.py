"""Explicit per-light source-UV shadows, independent of geometric visibility."""
import math
from score_data_generator.optics.shadow_policy import normalize_illumination_v2
from score_data_generator.optics.appearance_policy import ILLUMINATION_ROLES
from score_data_generator.optics.radiance import world_frame, count


def shadow_field(shadow, shape):
    import numpy as np
    h,w=shape
    u=(np.arange(w)+.5)/w-shadow['center_uv'][0]
    v=(np.arange(h)+.5)/h-shadow['center_uv'][1]
    angle=math.radians(shadow['angle_degrees'])
    x=u[None,:]*math.cos(angle)+v[:,None]*math.sin(angle)
    y=-u[None,:]*math.sin(angle)+v[:,None]*math.cos(angle)
    from .shadow_shapes import primitive_distance
    rx,ry=(n/2 for n in shadow['size_uv'])
    distance=primitive_distance(shadow,x,y,rx,ry)
    blend=np.clip(.5+distance/(2*shadow['softness_uv']),0,1)
    return (shadow['strength']*blend*blend*(3-2*blend)).astype(np.float32)


def apply_illumination_v2(image,policy,*,world_normals,seed,counters=None,paper_size_mm=None):
    import numpy as np
    metric=policy.get('policy_id')=='metric-shadow-instances-v1'
    if metric:
        from score_data_generator.optics.metric_shadow_policy import normalize_metric_illumination
        from score_data_generator.optics.validation import vector, seed as validate_seed
        seed=validate_seed(seed)
        policy=normalize_metric_illumination(policy)
        paper_size_mm=vector(paper_size_mm,2,1,2000,'SHADOW_PAPER_MM')
    else:policy=normalize_illumination_v2(policy)
    h,w=image.shape[:2]
    receipt={'schema_version':'procedural_shadow_instances_v2','policy':policy,'seed':seed,
        'frame':'SOURCE_PAPER_UV','roles':dict(ILLUMINATION_ROLES),
        'shadow_scope':'per_light_procedural_illumination_not_geometric_cast_shadow',
        'ambient_occlusion':'NONE','geometry_visibility_change':'NONE','scene_or_bvh_calls':0,
        'stochastic_parameters':'NONE','instance_order':'ascending_shadow_id_then_light_id',
        'direct_visibility_definition':'sum(weight*visibility)/sum(weight); one_when_zero_weight',
        'light_weight_semantics':'explicit_diffuse_coefficients_no_hidden_normalization',
        'reflection_link':policy['reflection_link'],'shadow_count':len(policy['shadows'])}
    if metric:
        receipt.update(schema_version='metric_shadow_instances_v1',paper_size_mm=paper_size_mm,
            shape_coordinates='paper_mm_from_source_uv_before_rotation',
            silhouette_union='maximum_signed_interior_before_one_penumbra_and_strength')
    grips = [s for s in policy['shadows'] if s['shape'] == 'phone_grip']
    if grips:
        receipt['grip_scope'] = 'connected_silhouette_union_not_camera_occlusion'
        receipt['grip_projection'] = {s['shadow_id']: s['projection'] for s in grips}
        receipt['source_plane_proxy_limit'] = 'flat_source_plane_not_ray_cast_on_curved_sheet'
    if policy['strength']==0:
        receipt.update(observed_gain_range=[1.,1.],evaluated_shadow_pixels=0,per_light_visibility={})
        return image,{'illumination_direct_visibility':np.ones((h,w),np.float32),
            'illumination_gain_over_two':np.full((h,w),.5,np.float32)},receipt
    _,normal=world_frame(None,world_normals,(h,w))
    visibility={light['light_id']:np.ones((h,w),np.float32) for light in policy['lights']}
    for shadow in policy['shadows']:
        if metric and shadow['shape'] == 'phone_grip' and shadow['projection'] == 'source_plane_directional_proxy':
            from .shadow_silhouettes import metric_shadow_field
            for light in policy['lights']:
                if light['light_id'] not in shadow['light_ids']:
                    continue
                lx, ly, lz = light['direction_world']
                height = shadow['caster_height_mm']
                center = [shadow['center_uv'][0]-height*lx/lz/paper_size_mm[0],
                    shadow['center_uv'][1]-height*ly/lz/paper_size_mm[1]]
                attenuation = 1-metric_shadow_field({**shadow, 'center_uv': center}, (h, w), paper_size_mm)
                visibility[light['light_id']] *= attenuation
            continue
        if metric:
            from .shadow_silhouettes import metric_shadow_field
            attenuation=1-metric_shadow_field(shadow,(h,w),paper_size_mm)
        else:attenuation=1-shadow_field(shadow,(h,w))
        for light_id in shadow['light_ids']:visibility[light_id]*=attenuation
    direct=np.zeros((h,w),np.float32);weighted=np.zeros_like(direct)
    for light in policy['lights']:
        field=visibility[light['light_id']]
        direct+=light['weight']*np.maximum(normal@np.asarray(light['direction_world'],np.float32),0)*field
        weighted+=light['weight']*field
    total=sum(light['weight'] for light in policy['lights'])
    if total:weighted/=total
    else:weighted.fill(1)
    gain=1-policy['strength']+policy['strength']*(policy['ambient']+direct)
    evaluations = sum(len(s['light_ids']) if s.get('projection') == 'source_plane_directional_proxy' else 1
        for s in policy['shadows'])
    receipt.update(observed_gain_range=[float(gain.min()),float(gain.max())],
        evaluated_shadow_pixels=h*w*evaluations,
        per_light_visibility={name:[float(v.min()),float(v.max())] for name,v in visibility.items()})
    count(counters,'illumination_pixels',w*h);count(counters,'illumination_evaluations')
    count(counters,'shadow_instance_pixels',h*w*evaluations)
    return (image*gain[...,None]).astype(np.float32),{
        'illumination_direct_visibility':weighted,'illumination_gain_over_two':(gain/2).astype(np.float32)},receipt
