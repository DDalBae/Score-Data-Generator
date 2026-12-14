"""Independent camera-frame lens contamination and logical sensor controls."""
from .validation import fields,number,integer,vector

LENS_ROLES={
    'lens_blur_support':'camera_frame_weight_on_normalized_finite_psf_bank',
    'lens_transmittance':'camera_frame_coefficient_on_filtered_radiance_before_veil',
    'lens_veil_contribution_over_four':'camera_frame_added_veil_radiance_divided_by_four'}
SENSOR_ROLES={
    'sensor_saturation':'logical_sensor_any_channel_ge_one_before_final_clip_then_same_grid_restore',
    'sensor_effective_sampling':'minimum_logical_to_stored_axis_sample_ratio_constant_field'}


def normalize_lens(value):
    if value is None:return None
    if type(value) is dict and value.get('policy_id')=='spatial-psf-lens-v2':
        from .lens_policy import normalize_lens_v2
        return normalize_lens_v2(value)
    result=fields(value,{'strength':1.,'region_count':4,'center_uv':[.5,.5],'spread_uv':.55,
        'film':.2,'sigma_sensor_px':1.8,'smear_sensor_px':6.,'smear_angle_degrees':25.,
        'veil':.3,'veil_radiance':1.},'LENS')
    result['region_count']=integer(result['region_count'],1,12,'LENS_REGION_COUNT')
    result['center_uv']=vector(result['center_uv'],2,0,1,'LENS_CENTER')
    for name,lo,hi in (('strength',0,1),('spread_uv',.02,1),('film',0,1),('sigma_sensor_px',0,8),
            ('smear_sensor_px',0,20),('smear_angle_degrees',-180,180),('veil',0,1),('veil_radiance',0,4)):
        result[name]=number(result[name],lo,hi,'LENS_'+name.upper())
    return result


def normalize_sensor(value):
    if value is None:return None
    result=fields(value,{'strength':1.,'scale':1.,'focus_sigma_px':0.,'read_noise_std':0.,
        'shot_noise':0.,'exposure':1.,'jpeg_quality':None},'SENSOR')
    for name,lo,hi in (('strength',0,1),('scale',.125,1),('focus_sigma_px',0,4),('read_noise_std',0,.2),
            ('shot_noise',0,.2),('exposure',.25,4)):
        result[name]=number(result[name],lo,hi,'SENSOR_'+name.upper())
    if result['jpeg_quality'] is not None:
        result['jpeg_quality']=integer(result['jpeg_quality'],5,100,'SENSOR_JPEG_QUALITY')
    return result


def lens_roles(policy):
    return {} if normalize_lens(policy) is None else dict(LENS_ROLES)


def sensor_roles(policy):
    result={'sensor_saturation':SENSOR_ROLES['sensor_saturation']}
    if normalize_sensor(policy) is not None:result.update(SENSOR_ROLES)
    return result


def logical_sensor_size(stored_size, policy):
    if type(stored_size) not in (list,tuple) or len(stored_size)!=2:
        raise ValueError('OPTICS_SENSOR_STORED_SIZE')
    w,h=(integer(v,2,16384,'SENSOR_STORED_SIZE') for v in stored_size)
    policy=normalize_sensor(policy)
    scale=policy['scale'] if policy is not None and policy['strength']>0 else 1.
    return [max(2,round(w*scale)),max(2,round(h*scale))]
