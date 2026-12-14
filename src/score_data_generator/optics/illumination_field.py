"""Pure procedural normal-light field, preserving the original float order."""
import math


def illumination_fields(policy, normal, shape):
    import numpy as np
    h,w=shape
    u=(np.arange(w)+.5)/w-policy['center_uv'][0];v=(np.arange(h)+.5)/h-policy['center_uv'][1]
    angle=math.radians(policy['angle_degrees']);distance=u[None,:]*math.cos(angle)+v[:,None]*math.sin(angle)
    width,soft=policy['width_uv'],policy['softness_uv'];kind=policy['shadow_kind']
    if kind=='none':shadow=np.zeros((h,w),np.float32)
    elif kind=='broad':shadow=np.exp(-.5*(distance/(width/2))**2)
    else:
        edge=(width/2-np.abs(distance)) if kind=='band' else distance
        blend=np.clip(.5+edge/(2*soft),0,1);shadow=blend*blend*(3-2*blend)
    visibility=1-policy['shadow_strength']*shadow
    diffuse=np.maximum(normal@np.asarray(policy['light_direction_world'],np.float32),0)
    gain=1-policy['strength']+policy['strength']*(policy['ambient']+policy['direct']*diffuse*visibility)
    return visibility, gain
