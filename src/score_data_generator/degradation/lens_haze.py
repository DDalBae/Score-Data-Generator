"""Camera-frame oily film: spatial finite PSF mixtures and separate veiling."""
import math
import random
from score_data_generator.optics.camera_policy import normalize_lens,lens_roles
from score_data_generator.optics.validation import seed as validate_seed
from score_data_generator.optics.radiance import linear_rgb,count


def apply_lens(rgb_radiance,lens,*,seed,counters=None,logical_sensor_size=None):
    if type(lens) is dict and lens.get('policy_id')=='spatial-psf-lens-v2':
        validate_seed(seed)
        if logical_sensor_size is not None:raise ValueError('OPTICS_LENS_V2_REQUIRES_STORED_GRID')
        from .spatial_lens import apply_lens_v2
        return apply_lens_v2(rgb_radiance,lens,seed=seed,counters=counters)
    import numpy as np
    from score_data_generator.optics.filters import finite_blur,directional_smear
    image=linear_rgb(rgb_radiance);policy=normalize_lens(lens);validate_seed(seed)
    h,w=image.shape[:2];roles=lens_roles(policy)
    logical=[w,h] if logical_sensor_size is None else list(logical_sensor_size)
    if len(logical)!=2 or any(type(v) is not int or v<2 for v in logical) or logical[0]>w or logical[1]>h:
        raise ValueError('OPTICS_LENS_LOGICAL_SENSOR_SIZE')
    receipt={'schema_version':'camera_lens_haze_v1','policy':policy,'seed':seed,'frame':'CAMERA_RASTER_PX',
        'stored_raster_size':[w,h],'psf_reference_raster_size':logical,'roles':roles,
        'psf_reference_frame':'STORED_CAMERA_GRID' if logical_sensor_size is None else 'EXPLICIT_LOGICAL_GRID',
        'psf':'positive_normalized_three_box_mixture_and_bilinear_line_finite_bank_reflect_centers',
        'scope':'procedural_oily_lens_not_fingerprint_ink_or_calibrated_optics'}
    if policy is None:return image,{},receipt
    if policy['strength']==0:
        return image,{'lens_blur_support':np.zeros((h,w),np.float32),'lens_transmittance':np.ones((h,w),np.float32),
            'lens_veil_contribution_over_four':np.zeros((h,w),np.float32)},receipt
    rng=random.Random(seed);u=(np.arange(w)+.5)/w;v=(np.arange(h)+.5)/h
    union=np.zeros((h,w),np.float32);directional=np.zeros_like(union);regions=[]
    for index in range(policy['region_count']):
        cx=policy['center_uv'][0]+rng.uniform(-.38,.38)*policy['spread_uv']
        cy=policy['center_uv'][1]+rng.uniform(-.38,.38)*policy['spread_uv']
        rx=policy['spread_uv']*rng.uniform(.22,.6);ry=policy['spread_uv']*rng.uniform(.18,.5)
        region=np.exp(-.5*(((u-cx)/rx)[None,:]**2+((v-cy)/ry)[:,None]**2)).astype(np.float32)
        np.maximum(union,region,out=union)
        if index%2:np.maximum(directional,region,out=directional)
        regions.append({'center_camera_uv':[cx,cy],'radius_camera_uv':[rx,ry]})
    amount=policy['strength']*(policy['film']+(1-policy['film'])*union)
    scale_x,scale_y=w/logical[0],h/logical[1]
    sigma=[policy['sigma_sensor_px']*scale_x,policy['sigma_sensor_px']*scale_y]
    blurred=finite_blur(image,sigma,counters=counters)
    angle=math.radians(policy['smear_angle_degrees']);length=policy['smear_sensor_px']
    smeared=directional_smear(blurred,(length*math.cos(angle)*scale_x,length*math.sin(angle)*scale_y),counters=counters)
    mix=.2+.7*directional
    filtered=image*(1-amount[...,None])+(blurred*(1-mix[...,None])+smeared*mix[...,None])*amount[...,None]
    veil=policy['strength']*policy['veil']*(policy['film']+(1-policy['film'])*union)
    result=filtered*(1-veil[...,None])+veil[...,None]*policy['veil_radiance']
    count(counters,'lens_region_pixels',h*w*policy['region_count']);count(counters,'lens_evaluations')
    receipt.update(regions=regions,psf_sigma_stored_px=sigma,filter_bank_size=2,
        observed_blur_weight_range=[float(amount.min()),float(amount.max())])
    fields={'lens_blur_support':amount.astype(np.float32),'lens_transmittance':(1-veil).astype(np.float32),
        'lens_veil_contribution_over_four':(veil*policy['veil_radiance']/4).astype(np.float32)}
    return linear_rgb(result),fields,receipt
