"""Positive normalized finite filters and explicit pixel-edge integration.

New policy only: a three-box finite PSF approximation is not the historical
Gaussian. Reflection extends sample centers without repeating boundary pixels.
"""
import math
from .radiance import count


def _box_axis(value,radius,axis):
    import numpy as np
    padding=[(0,0)]*value.ndim;padding[axis]=(radius,radius)
    extended=np.pad(value,padding,mode='reflect')
    prefix=np.cumsum(extended,axis=axis,dtype=np.float64)
    zero=list(prefix.shape);zero[axis]=1
    prefix=np.concatenate((np.zeros(zero),prefix),axis=axis)
    first=[slice(None)]*value.ndim;last=list(first)
    first[axis]=slice(0,value.shape[axis]);last[axis]=slice(2*radius+1,2*radius+1+value.shape[axis])
    return ((prefix[tuple(last)]-prefix[tuple(first)])/(2*radius+1)).astype(np.float32)


def finite_blur(value,sigma_xy,*,counters=None):
    """Three finite positive box-mixture passes per axis, target interior variance."""
    import numpy as np
    result=np.asarray(value,dtype=np.float32)
    if len(sigma_xy)!=2 or any(not math.isfinite(s) or not 0<=s<=64 for s in sigma_xy):
        raise ValueError('OPTICS_FINITE_FILTER_SIGMA')
    for axis,sigma in ((1,sigma_xy[0]),(0,sigma_xy[1])):
        if sigma==0:continue
        radius=max(1,math.ceil(math.sqrt(sigma*sigma+.25)-.5))
        mix=sigma*sigma/(radius*(radius+1))
        for _ in range(3):
            result=(result*(1-mix)+_box_axis(result,radius,axis)*mix).astype(np.float32)
            count(counters,'finite_box_passes');count(counters,'finite_filter_pixels',math.prod(result.shape[:2]))
    return result


def directional_smear(value,offset_xy,*,counters=None):
    """A finite uniform line PSF; each tap is positive bilinear interpolation."""
    import numpy as np
    dx,dy=offset_xy
    if not all(math.isfinite(v) and abs(v)<=160 for v in (dx,dy)):raise ValueError('OPTICS_SMEAR_BOUND')
    if dx==0 and dy==0:return value
    taps=min(33,max(3,math.ceil(math.hypot(dx,dy))+1))
    px,py=math.ceil(abs(dx)/2)+1,math.ceil(abs(dy)/2)+1
    extended=np.pad(value,((py,py),(px,px),(0,0)),mode='reflect')
    h,w=value.shape[:2];result=np.zeros_like(value,dtype=np.float32)
    for t in np.linspace(-.5,.5,taps):
        x,y=px+dx*t,py+dy*t;ix,iy=math.floor(x),math.floor(y);tx,ty=x-ix,y-iy
        row=(extended[iy:iy+h,ix:ix+w]*(1-tx)+extended[iy:iy+h,ix+1:ix+1+w]*tx)*(1-ty)
        row+=(extended[iy+1:iy+1+h,ix:ix+w]*(1-tx)+extended[iy+1:iy+1+h,ix+1:ix+1+w]*tx)*ty
        result+=row/taps
    count(counters,'directional_filter_taps',taps);count(counters,'finite_filter_pixels',h*w*taps)
    return result


def _integrate_axis(value,size,axis):
    import numpy as np
    original=value.shape[axis]
    if size==original:return value
    scale=original/size;edges=np.arange(size+1,dtype=np.float64)*scale
    indexes=np.minimum(np.floor(edges).astype(np.int64),original-1);fractions=edges-indexes
    shape=[1]*value.ndim;shape[axis]=size+1
    zero=list(value.shape);zero[axis]=1
    prefix=np.concatenate((np.zeros(zero),np.cumsum(value,axis=axis,dtype=np.float64)),axis=axis)
    integral=np.take(prefix,indexes,axis=axis)+np.take(value,indexes,axis=axis)*fractions.reshape(shape)
    return (np.diff(integral,axis=axis)/scale).astype(np.float32)


def sensor_integrate(value,size,*,counters=None):
    """Exact piecewise-constant area integration over target pixel edges."""
    w,h=size
    if w>value.shape[1] or h>value.shape[0] or min(w,h)<2:raise ValueError('OPTICS_SENSOR_INTEGRATION_SIZE')
    result=_integrate_axis(_integrate_axis(value,w,1),h,0)
    if result is not value:count(counters,'sensor_integration_passes')
    return result


def restore_grid(value,size,*,counters=None):
    """One bilinear restoration using centers (j+.5)*source/target-.5."""
    import numpy as np
    result=value
    for axis,target in ((1,size[0]),(0,size[1])):
        original=result.shape[axis]
        if original==target:continue
        coordinates=np.clip((np.arange(target)+.5)*original/target-.5,0,original-1)
        low=np.floor(coordinates).astype(np.int64);high=np.minimum(low+1,original-1)
        shape=[1]*result.ndim;shape[axis]=target
        weight=(coordinates-low).reshape(shape)
        result=(np.take(result,low,axis=axis)*(1-weight)+np.take(result,high,axis=axis)*weight).astype(np.float32)
    if result is not value:count(counters,'sensor_restore_passes')
    return result
