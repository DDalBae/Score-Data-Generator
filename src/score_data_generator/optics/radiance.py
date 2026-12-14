"""Array admission and accounting at the new bounded linear-radiance boundary."""
from .policy import MAX_LINEAR_RADIANCE


def linear_rgb(value, *, bound=MAX_LINEAR_RADIANCE):
    import numpy as np
    array=np.asarray(value)
    if array.ndim!=3 or array.shape[2]!=3 or min(array.shape[:2])<2 or array.dtype.kind!='f':
        raise ValueError('OPTICS_LINEAR_RGB_FRAME_DTYPE')
    if not np.isfinite(array).all() or np.any(array<0) or np.any(array>bound):
        raise ValueError('OPTICS_LINEAR_RADIANCE_BOUND')
    return np.asarray(array,dtype=np.float32)


def world_frame(points,normals,shape,*,require_points=False):
    import numpy as np
    n=np.asarray(normals,dtype=np.float32)
    if n.shape!=(*shape,3) or not np.isfinite(n).all() or not np.allclose(np.linalg.norm(n,axis=-1),1,atol=1e-6):
        raise ValueError('OPTICS_WORLD_NORMAL_FRAME')
    p=None
    if require_points:
        p=np.asarray(points,dtype=np.float32)
        if p.shape!=n.shape or not np.isfinite(p).all():raise ValueError('OPTICS_WORLD_POINT_FRAME')
    return p,n


def count(counters,key,value=1):
    if counters is not None:counters[key]=counters.get(key,0)+int(value)
