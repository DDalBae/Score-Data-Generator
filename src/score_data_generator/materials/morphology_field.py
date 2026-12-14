"""Continuous source-mm morphology; texture cannot change the support shape."""
import math

from .liquid_field import _flow_distance
from .texture import correlated_field


def _union(x, y, blobs):
    import numpy as np
    signed = np.full(np.broadcast_shapes(x.shape,y.shape), -20.)
    for cx,cy,r,stretch,angle in blobs:
        a=(x-cx)*math.cos(angle)+(y-cy)*math.sin(angle)
        b=(-(x-cx)*math.sin(angle)+(y-cy)*math.cos(angle))/stretch
        distance=(r-np.hypot(a,b))*min(1.,stretch)
        blend=np.clip(.5+.5*(distance-signed)/.035,0,1)
        signed=signed*(1-blend)+distance*blend+.035*blend*(1-blend)
    return signed


def _smooth(value):
    import numpy as np
    value=np.clip(value,0,1)
    return value*value*(3-2*value)


def liquid_fields(u,v,plan,*,return_components=False):
    import numpy as np
    shape=plan['morphology'];radius=plan['radius_page_width'];aspect=plan['page_aspect']
    x=(u-plan['center_uv'][0])/radius;y=(v-plan['center_uv'][1])*aspect/radius
    broad=correlated_field(x,y,plan['stream_seeds']['texture'],1.6)
    fine=correlated_field(x,y,plan['stream_seeds']['texture']+81,8.)
    if plan['effect']=='coffee_ring':
        theta=np.arctan2(y/shape['ring_aspect'],x)
        center=1+sum(a*np.sin((i+2)*theta+shape['ring_phase']) for i,a in enumerate(shape['ring_waves']))
        shore=np.hypot(x,y/shape['ring_aspect'])-center
        width=shape['ring_width_mm']/(radius*210.)*(1+.20*np.sin(3*theta+shape['ring_phase']))
        contact=_smooth(1-np.abs(shore)/width)
        gap=np.ones_like(contact)
        for angle,half in shape['ring_gaps']:
            delta=np.abs(np.arctan2(np.sin(theta-angle),np.cos(theta-angle)))
            gap=np.minimum(gap,_smooth((delta-half)/.08))
        support=contact*gap
        pigment=support*(.45+.55*fine)
        deposited=support*(.70+.30*broad)
        if return_components:
            empty=np.zeros_like(support)
            return support,pigment,deposited,{'origin':support,'tube':empty,'end_pool':empty}
        return support,pigment,deposited
    signed=np.full(np.broadcast_shapes(x.shape,y.shape),-20.)
    if plan['effect'] not in ('poured_trail','edge_spill'):
        signed=_union(x,y,shape['blobs'])
        if shape['satellites']:
            signed=np.maximum(signed,_union(x,y,shape['satellites']))
    origin_signed=signed.copy() if return_components else None
    tube_signed=end_signed=None
    if plan['flow']:
        points=plan['flow']['points_uv']
        distance,progress=_flow_distance(u,v,points,aspect,return_progress=True)
        width=shape['width_fraction']*(1+shape['width_modulation']*np.sin(
            progress*2*math.pi*shape['width_cycles']+shape['width_phase']))
        tube_signed=width-distance/radius
        signed=np.maximum(signed,tube_signed)
        end=points[-1];scale=shape['end_pool_scale']
        pool=_union((u-end[0])/(radius*scale),(v-end[1])*aspect/(radius*scale),shape['end_blobs'])*scale
        end_signed=pool
        signed=np.maximum(signed,pool)
    boundary=correlated_field(x,y,plan['stream_seeds']['shape'],2.)
    if return_components:
        correction=.014*(boundary-.5)
        signed+=correction
    else:
        signed+=.014*(boundary-.5)
    width=shape['shore_fraction']*(.8+.4*boundary)
    support=_smooth(.5+signed/(2*width))
    # Compact shores and irregular retreat; no infinite Gaussian tails.
    shore=_smooth(1-np.abs(signed-width*.35)/(width*1.6))
    retreat=_smooth(1-np.abs(signed-shape['retreat_fraction']*(.7+.6*boundary))/(width*1.5))
    deposited=np.maximum(shore,retreat*shape['retreat_amount'])*support
    interior=.065 if plan['effect']=='water_tide' else .46
    pigment=np.minimum(support,support*interior*(.55+.40*broad+.20*fine)+deposited*.52)
    if return_components:
        empty=np.zeros_like(support)
        component=lambda raw: _smooth(.5+(raw+correction)/(2*width))
        return support,pigment,deposited,{'origin':component(origin_signed),
            'tube':component(tube_signed) if tube_signed is not None else empty,
            'end_pool':component(end_signed) if end_signed is not None else empty}
    return support,pigment,deposited
