"""Portable v2 instance receipts: explicit plans, radiometric bounds and scope."""
import math

from score_data_generator.optics.policy import lens_roles
from score_data_generator.optics.splatter_policy import support_box
from score_data_generator.optics.light_pose import light_frame
from score_data_generator.optics.light_footprints import FOOTPRINT_MODELS
from score_data_generator.optics.sleeve_surface import plan_sleeve_surface
from .contract import require
from .optical_receipts import _COMMON, _keys, _same, _number, _count, _range

SCHEMAS={'area-sampled-compact-splatter-v1':'area_sampled_compact_splatter_v1',
    'metric-shadow-instances-v1':'metric_shadow_instances_v1',
    'mixed-compact-splatter-v2':'mixed_compact_splatter_v2',
    'procedural-shadow-instances-v2':'procedural_shadow_instances_v2',
    'thin-sleeve-pose-v2':'thin_sleeve_pose_v2'}


def splatter(component,policy,source):
    area=policy.get('policy_id')=='area-sampled-compact-splatter-v1'
    _keys(component,_COMMON|{'source_raster_size','drops','planned_drop_count','planned_cluster_count',
        'instance_order','stochastic_parameters','fluid_plan_calls','flow_distance_evaluations',
        'full_page_liquid_evaluations','support_kernel','union_definition','visible_glyph_ink',
        'roi_evaluated_pixels','sum_individual_support_pixels','union_support_pixels',
        'union_support_fraction','connected_groups'}|({'area_sampling'} if area else set()),'OPTICAL_SPLATTER_SCHEMA')
    plans=[{**drop,'support_box_uv':support_box(drop)} for drop in policy['drops']]
    require(_same(component['drops'],plans) and component['source_raster_size']==source
        and _same(component['planned_drop_count'],len(plans))
        and _same(component['planned_cluster_count'],len({d['cluster_id'] for d in plans}))
        and component['instance_order']=='ascending_drop_id' and component['stochastic_parameters']=='NONE'
        and all(_same(component[k],0) for k in ('fluid_plan_calls','flow_distance_evaluations','full_page_liquid_evaluations'))
        and component['support_kernel']=='compact_cubic_interior_and_polynomial_drying_rim_zero_outside_boundary'
        and component['union_definition']=='single_boolean_union_gt_1_over_255_not_sum_of_drop_areas'
        and component['visible_glyph_ink']=='NOT_COMPUTED','OPTICAL_SPLATTER_PLAN')
    w,h=source
    roi=sum((min(w,math.ceil(p['support_box_uv'][2]*w))-max(0,math.floor(p['support_box_uv'][0]*w)))
        *(min(h,math.ceil(p['support_box_uv'][3]*h))-max(0,math.floor(p['support_box_uv'][1]*h)))
        for p in plans) if policy['strength'] else 0
    require(_same(component['roi_evaluated_pixels'],roi),'OPTICAL_SPLATTER_ROI')
    if area:
        from score_data_generator.optics.splatter_policy import area_steps
        steps={p['drop_id']:area_steps(p,source) if policy['strength'] else 0 for p in plans}
        evaluated=sum((min(w,math.ceil(p['support_box_uv'][2]*w))-max(0,math.floor(p['support_box_uv'][0]*w)))
            *(min(h,math.ceil(p['support_box_uv'][3]*h))-max(0,math.floor(p['support_box_uv'][1]*h)))
            *steps[p['drop_id']]**2 for p in plans) if policy['strength'] else 0
        require(_same(component['area_sampling'],{'policy':'radius_bounded_midpoint_square_v1',
            'steps_by_drop':steps,'evaluated_positions':evaluated}),'OPTICAL_SPLATTER_AREA_BINDING')
    count=component['union_support_pixels'];summed=component['sum_individual_support_pixels']
    _count(summed,roi,'OPTICAL_SPLATTER_SUM');_count(count,min(w*h,summed),'OPTICAL_SPLATTER_UNION')
    _count(component['connected_groups'],count,'OPTICAL_SPLATTER_GROUPS')
    _number(component['union_support_fraction'],0,1,'OPTICAL_SPLATTER_UNION')
    require(component['union_support_fraction']==count/(w*h)
        and (count==0)==(component['connected_groups']==0),'OPTICAL_SPLATTER_UNION')


def illumination(component,policy,source,transform=None):
    metric=policy.get('policy_id')=='metric-shadow-instances-v1'
    grips = [s for s in policy['shadows'] if s['shape'] == 'phone_grip']
    _keys(component,_COMMON|{'shadow_scope','ambient_occlusion','geometry_visibility_change','scene_or_bvh_calls',
        'stochastic_parameters','instance_order','direct_visibility_definition','light_weight_semantics',
        'reflection_link','shadow_count','observed_gain_range','evaluated_shadow_pixels','per_light_visibility'}
        |({'paper_size_mm','shape_coordinates','silhouette_union'} if metric else set())
        |({'grip_scope','grip_projection','source_plane_proxy_limit'} if grips else set()),
        'OPTICAL_SHADOW_SCHEMA')
    require(component['shadow_scope']=='per_light_procedural_illumination_not_geometric_cast_shadow'
        and component['ambient_occlusion']==component['geometry_visibility_change']=='NONE'
        and _same(component['scene_or_bvh_calls'],0) and component['stochastic_parameters']=='NONE'
        and component['instance_order']=='ascending_shadow_id_then_light_id'
        and component['direct_visibility_definition']=='sum(weight*visibility)/sum(weight); one_when_zero_weight'
        and component['light_weight_semantics']=='explicit_diffuse_coefficients_no_hidden_normalization'
        and component['reflection_link']==policy['reflection_link']
        and _same(component['shadow_count'],len(policy['shadows'])),'OPTICAL_SHADOW_SCOPE')
    if metric:
        require(transform is not None,'OPTICAL_METRIC_SHADOW_MAP_REQUIRED')
        require(_same(component['paper_size_mm'],[float(transform.surface.width_mm),float(transform.surface.height_mm)])
            and component['shape_coordinates']=='paper_mm_from_source_uv_before_rotation'
            and component['silhouette_union']=='maximum_signed_interior_before_one_penumbra_and_strength',
            'OPTICAL_METRIC_SHADOW_FRAME')
    if grips:
        require(component['grip_scope']=='connected_silhouette_union_not_camera_occlusion'
            and component['grip_projection']=={s['shadow_id']:s['projection'] for s in grips}
            and component['source_plane_proxy_limit']=='flat_source_plane_not_ray_cast_on_curved_sheet',
            'OPTICAL_GRIP_PROJECTION_BINDING')
    active=policy['strength']>0
    evaluations = sum(len(s['light_ids']) if s.get('projection') == 'source_plane_directional_proxy' else 1 for s in policy['shadows'])
    require(_same(component['evaluated_shadow_pixels'],math.prod(source)*evaluations if active else 0),
        'OPTICAL_SHADOW_PIXELS')
    lower=1-policy['strength']+policy['strength']*policy['ambient']
    upper=lower+policy['strength']*sum(light['weight'] for light in policy['lights'])
    _range(component['observed_gain_range'],max(0,lower-3e-7),upper+3e-7,'OPTICAL_SHADOW_GAIN')
    _keys(component['per_light_visibility'],{light['light_id'] for light in policy['lights']} if active else set(),
        'OPTICAL_SHADOW_LIGHT_IDS')
    for name,bounds in component['per_light_visibility'].items():
        minimum=math.prod(1-shadow['strength'] for shadow in policy['shadows'] if name in shadow['light_ids'])
        _range(bounds,max(0,minimum-3e-7),1+3e-7,'OPTICAL_SHADOW_LIGHT_VISIBILITY')


def sleeve(component,policy,seed,source,transform):
    active=policy['strength']>0
    _keys(component,_COMMON|{'light_frames','surface_parameters','refraction_displacement_px','radiance_bound',
        'reflection_radiance_normalizer','scope','light_footprint','reflection_support'}|({'camera_position_mm',
        'energy_coefficient_max','observed_reflection_radiance_max','observed_output_radiance_max',
        'transmission_range'} if active else set()),'OPTICAL_SLEEVE_POSE_SCHEMA')
    require(_same(component['light_frames'],[light_frame(light) for light in policy['lights']])
        and _same(component['surface_parameters'],plan_sleeve_surface(policy['surface'],seed))
        and component['refraction_displacement_px']==0 and component['radiance_bound']==16.
        and component['reflection_radiance_normalizer']==12.
        and component['scope']=='Schlick_thin_layer_explicit_light_pose_shading_only_not_calibrated_BSDF'
        and component['light_footprint']=={light['light_id']:FOOTPRINT_MODELS[light['shape']] for light in policy['lights']},
        'OPTICAL_SLEEVE_POSE_REALIZATION')
    support=component['reflection_support']
    _keys(support,{'field','threshold','comparison','pixels','fraction'},'OPTICAL_SLEEVE_POSE_SUPPORT')
    require(support['field']=='sleeve_reflection_contribution_over_twelve' and support['threshold']==1/255
        and support['comparison']=='>','OPTICAL_SLEEVE_POSE_SUPPORT')
    _count(support['pixels'],math.prod(source) if active else 0,'OPTICAL_SLEEVE_POSE_COUNT')
    _number(support['fraction'],0,1,'OPTICAL_SLEEVE_POSE_COUNT')
    require(support['fraction']==support['pixels']/math.prod(source),'OPTICAL_SLEEVE_POSE_COUNT')
    if not active:return
    camera=component['camera_position_mm']
    require(type(camera) is list and len(camera)==3,'OPTICAL_SLEEVE_POSE_CAMERA')
    for value,expected in zip(camera,transform.camera.position_mm(),strict=True):
        _number(value,expected-1e-4,expected+1e-4,'OPTICAL_SLEEVE_POSE_CAMERA')
    _number(component['energy_coefficient_max'],0,1+2e-7,'OPTICAL_SLEEVE_POSE_ENERGY')
    bound=policy['strength']*max(sum(l['radiance']*l['color_rgb'][i] for l in policy['lights']) for i in range(3)) if policy['ior']!=1 else 0
    _number(component['observed_reflection_radiance_max'],0,bound+2e-6,'OPTICAL_SLEEVE_POSE_ENERGY')
    _number(component['observed_output_radiance_max'],0,16,'OPTICAL_SLEEVE_POSE_ENERGY')
    f0=((policy['ior']-1)/(policy['ior']+1))**2;lower=1-policy['strength']
    upper=lower+policy['strength']*policy['transmission']*(1-2*f0/(1+f0))
    if policy['ior']==1:lower=upper
    _range(component['transmission_range'],max(0,lower-3e-7),min(1,upper+3e-7),'OPTICAL_SLEEVE_POSE_TRANSMISSION')
    maximum=component['observed_reflection_radiance_max']/12
    require(maximum>=support['threshold']-2e-8 if support['pixels'] else maximum<=support['threshold']+2e-8,
        'OPTICAL_SLEEVE_POSE_SUPPORT_MAXIMUM')


def lens(receipt,policy,seed,target):
    _keys(receipt,_COMMON|{'stored_raster_size','psf_reference_frame','psf_reference_raster_size','psf',
        'stochastic_parameters','instance_order','scope','filter_bank_size','bank_parameters',
        'observed_blur_weight_range','evaluated_region_pixels'},'OPTICAL_SPATIAL_LENS_SCHEMA')
    require(receipt['schema_version']=='spatial_psf_lens_v2' and _same(receipt['policy'],policy)
        and _same(receipt['seed'],seed) and receipt['frame']=='CAMERA_RASTER_PX'
        and receipt['roles']==lens_roles(policy) and receipt['stored_raster_size']==receipt['psf_reference_raster_size']==target
        and receipt['psf_reference_frame']=='STORED_CAMERA_GRID'
        and receipt['psf']=='positive_normalized_three_box_and_bilinear_line_per_explicit_bank_reflect_centers'
        and receipt['stochastic_parameters']=='NONE' and receipt['instance_order']=='ascending_region_id_then_bank_id'
        and receipt['scope']=='procedural_oily_lens_not_fingerprint_ink_or_calibrated_optics'
        and _same(receipt['filter_bank_size'],len(policy['banks'])),'OPTICAL_SPATIAL_LENS_BINDING')
    parameters=[{**bank,'smear_vector_stored_px':[bank['smear_stored_px']*math.cos(math.radians(bank['smear_angle_degrees'])),
        bank['smear_stored_px']*math.sin(math.radians(bank['smear_angle_degrees']))]} for bank in policy['banks']]
    require(_same(receipt['bank_parameters'],parameters)
        and _same(receipt['evaluated_region_pixels'],math.prod(target)*len(policy['regions']) if policy['strength'] else 0),
        'OPTICAL_SPATIAL_LENS_REALIZATION')
    _range(receipt['observed_blur_weight_range'],0,policy['strength']+2e-7,'OPTICAL_SPATIAL_LENS_WEIGHT')
