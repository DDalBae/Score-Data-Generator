"""Explicit camera-grid PSF regions with independent directional banks and veil."""
import math
from score_data_generator.optics.lens_policy import normalize_lens_v2
from score_data_generator.optics.camera_policy import LENS_ROLES
from score_data_generator.optics.radiance import linear_rgb, count
from score_data_generator.optics.validation import seed as validate_seed


def region_field(region,shape):
    import numpy as np
    h,w=shape;u=(np.arange(w)+.5)/w-region['center_uv'][0]
    v=(np.arange(h)+.5)/h-region['center_uv'][1];a=math.radians(region['angle_degrees'])
    x=(u[None,:]*math.cos(a)+v[:,None]*math.sin(a))/(region['size_uv'][0]/2)
    y=(-u[None,:]*math.sin(a)+v[:,None]*math.cos(a))/(region['size_uv'][1]/2)
    q=x*x+y*y if region['shape']=='ellipse' else (.16*x*x+(y+.12*np.sin(2*x))**2)
    return (region['weight']*np.exp(-.5*q)).astype(np.float32)


def apply_lens_v2(image,policy,*,seed,counters=None):
    import numpy as np
    from score_data_generator.optics.filters import finite_blur, directional_smear
    validate_seed(seed)
    image=linear_rgb(image);policy=normalize_lens_v2(policy);h,w=image.shape[:2]
    receipt={'schema_version':'spatial_psf_lens_v2','policy':policy,'seed':seed,
        'frame':'CAMERA_RASTER_PX','stored_raster_size':[w,h],'roles':dict(LENS_ROLES),
        'psf_reference_frame':'STORED_CAMERA_GRID','psf_reference_raster_size':[w,h],
        'psf':'positive_normalized_three_box_and_bilinear_line_per_explicit_bank_reflect_centers',
        'stochastic_parameters':'NONE','instance_order':'ascending_region_id_then_bank_id',
        'scope':'procedural_oily_lens_not_fingerprint_ink_or_calibrated_optics',
        'filter_bank_size':len(policy['banks']),
        'bank_parameters':[{**bank,'smear_vector_stored_px':[
            bank['smear_stored_px']*math.cos(math.radians(bank['smear_angle_degrees'])),
            bank['smear_stored_px']*math.sin(math.radians(bank['smear_angle_degrees']))]} for bank in policy['banks']]}
    if policy['strength']==0:
        receipt.update(observed_blur_weight_range=[0.,0.],evaluated_region_pixels=0)
        return image,{'lens_blur_support':np.zeros((h,w),np.float32),
            'lens_transmittance':np.ones((h,w),np.float32),
            'lens_veil_contribution_over_four':np.zeros((h,w),np.float32)},receipt
    weights={b['bank_id']:np.zeros((h,w),np.float32) for b in policy['banks']}
    for region in policy['regions']:weights[region['bank_id']]+=region_field(region,(h,w))
    total=sum(weights.values());amount=policy['strength']*np.minimum(total,1)
    filtered=image*(1-amount[...,None])
    denominator=np.maximum(total,np.finfo(np.float32).tiny)
    for bank in receipt['bank_parameters']:
        blurred=finite_blur(image,[bank['sigma_stored_px']]*2,counters=counters)
        blurred=directional_smear(blurred,bank['smear_vector_stored_px'],counters=counters)
        filtered+=blurred*(amount*weights[bank['bank_id']]/denominator)[...,None]
    veil=amount*policy['veil'];result=filtered*(1-veil[...,None])+veil[...,None]*policy['veil_radiance']
    receipt.update(observed_blur_weight_range=[float(amount.min()),float(amount.max())],
        evaluated_region_pixels=h*w*len(policy['regions']))
    count(counters,'lens_region_pixels',h*w*len(policy['regions']));count(counters,'lens_evaluations')
    return linear_rgb(result),{'lens_blur_support':amount,'lens_transmittance':1-veil,
        'lens_veil_contribution_over_four':veil*policy['veil_radiance']/4},receipt
