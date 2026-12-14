"""Thin transparent-layer reflection with finite rectangular angular lights.

Schlick interface Fresnel plus a bounded two-interface coefficient is an
image-formation approximation, not a calibrated dielectric/path tracer.
No refractive displacement modifies source geometry.
"""
import math
import random
from score_data_generator.optics.appearance_policy import normalize_sleeve,SLEEVE_ROLES
from score_data_generator.optics.radiance import world_frame,count


def _cdf(value):
    import numpy as np
    t=np.clip(value*.5+.5,0,1)
    return t*t*(3-2*t)


def _basis(direction):
    import numpy as np
    helper=np.asarray((0.,0.,1.) if abs(direction[2])<.9 else (0.,1.,0.))
    first=np.cross(helper,direction);first/=np.linalg.norm(first)
    return first,np.cross(direction,first)


def apply_sleeve(image,policy,*,world_points,world_normals,camera_position_mm,seed,counters=None):
    import numpy as np
    policy=normalize_sleeve(policy);h,w=image.shape[:2]
    receipt={'schema_version':'thin_sleeve_angular_lights_v1','policy':policy,'seed':seed,
        'frame':'SOURCE_PAPER_UV','roles':dict(SLEEVE_ROLES),'refraction_displacement_px':0.,
        'scope':'Schlick_thin_layer_energy_coefficients_and_finite_angular_rectangles_not_calibrated_BSDF',
        'light_footprint':'rectangular_angular_footprint_convolved_with_normalized_compact_cubic_kernel',
        'radiance_bound':16.,'reflection_radiance_normalizer':12.,
        'reflection_support':{'field':'sleeve_reflection_contribution_over_twelve',
            'threshold':1/255,'comparison':'>','pixels':0,'fraction':0.}}
    if policy['strength']==0:
        return image,{'sleeve_reflection_contribution_over_twelve':np.zeros((h,w),np.float32),
            'sleeve_transmittance':np.ones((h,w),np.float32)},receipt
    points,normal=world_frame(world_points,world_normals,(h,w),require_points=True)
    camera=np.asarray(camera_position_mm,dtype=np.float32)
    if camera.shape!=(3,) or not np.isfinite(camera).all():raise ValueError('OPTICS_SLEEVE_CAMERA')
    view=camera-points;length=np.linalg.norm(view,axis=-1,keepdims=True)
    if np.any(length<1e-6):raise ValueError('OPTICS_SLEEVE_CAMERA_ON_SURFACE')
    view/=length
    phase=0.
    if policy['wrinkle_amplitude'] and policy['wrinkle_frequency']:
        phase=random.Random(seed).uniform(0,2*math.pi)
        u=(np.arange(w)+.5)/w;v=(np.arange(h)+.5)/h
        tilt=policy['wrinkle_amplitude']*np.sin(2*math.pi*policy['wrinkle_frequency']*(u[None,:]+.37*v[:,None])+phase)
        tangent=np.zeros_like(normal);tangent[...,0]=1
        tangent-=normal*normal[...,0,None]
        tangent/=np.maximum(np.linalg.norm(tangent,axis=-1,keepdims=True),1e-8)
        normal=normal+tangent*tilt[...,None];normal/=np.linalg.norm(normal,axis=-1,keepdims=True)
        count(counters,'sleeve_wrinkle_pixels',w*h)
    cosine=np.clip(np.sum(normal*view,axis=-1),0,1)
    reflected=2*cosine[...,None]*normal-view
    f0=((policy['ior']-1)/(policy['ior']+1))**2
    fresnel=f0+(1-f0)*(1-cosine)**5 if policy['ior']!=1 else np.zeros((h,w),np.float32)
    reflection=2*fresnel/(1+fresnel)
    transmission=(1-policy['strength'])+policy['strength']*policy['transmission']*(1-reflection)
    light_rgb=np.zeros_like(image);sigma=policy['roughness']
    for light in policy['lights']:
        if light['radiance']==0:continue
        direction=np.asarray(light['direction_world'],dtype=np.float32);a,b=_basis(direction)
        angle=math.radians(light['rotation_degrees']);first=a*math.cos(angle)+b*math.sin(angle);second=-a*math.sin(angle)+b*math.cos(angle)
        forward=reflected@direction
        x=np.arctan2(reflected@first,forward);y=np.arctan2(reflected@second,forward)
        hx,hy=(math.radians(size)/2 for size in light['angular_size_degrees'])
        footprint=(_cdf((x+hx)/sigma)-_cdf((x-hx)/sigma))*(_cdf((y+hy)/sigma)-_cdf((y-hy)/sigma))
        footprint*=forward>0
        light_rgb+=footprint[...,None]*np.asarray(light['color_rgb'],np.float32)*light['radiance']
        count(counters,'sleeve_light_pixels',w*h)
    contribution=light_rgb*(policy['strength']*reflection)[...,None]
    result=image*transmission[...,None]+contribution
    reflection_field=(contribution.max(axis=2)/12).astype(np.float32)
    support_pixels=int(np.count_nonzero(reflection_field>1/255))
    receipt['reflection_support'].update(pixels=support_pixels,fraction=support_pixels/(w*h))
    receipt.update(camera_position_mm=camera.tolist(),wrinkle_phase_radians=phase,
        energy_coefficient_max=float(np.max(transmission+policy['strength']*reflection)),
        observed_reflection_radiance_max=float(contribution.max()),observed_output_radiance_max=float(result.max()),
        transmission_range=[float(transmission.min()),float(transmission.max())])
    count(counters,'sleeve_evaluations')
    return result.astype(np.float32),{'sleeve_reflection_contribution_over_twelve':reflection_field,
        'sleeve_transmittance':transmission.astype(np.float32)},receipt
