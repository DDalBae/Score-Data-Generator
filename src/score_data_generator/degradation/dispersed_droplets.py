"""Evaluate only conservative compact source-UV ROIs for dispersed liquids."""
import math
from score_data_generator.optics.appearance_policy import normalize_droplets,DROPLET_ROLES
from score_data_generator.optics.droplets import plan_droplets
from score_data_generator.optics.regions import support_components
from score_data_generator.optics.radiance import count


def apply_droplets(image,policy,*,seed,counters=None):
    import numpy as np
    policy=normalize_droplets(policy);h,w=image.shape[:2]
    fields={name:np.zeros((h,w),np.float32) for name in DROPLET_ROLES}
    receipt={'schema_version':'compact_dispersed_droplets_v1','policy':policy,'seed':seed,
        'source_raster_size':[w,h],'frame':'SOURCE_PAPER_UV','roles':dict(DROPLET_ROLES),
        'fluid_plan_calls':0,'flow_distance_evaluations':0,'full_page_liquid_evaluations':0,
        'support_kernel':'max((1-q)^2*(1+2q),729/16*q^4*(1-q)^2*drying_fraction)*strength; zero_for_q_ge_one',
        'visible_glyph_ink':'NOT_COMPUTED'}
    plans=[] if policy['strength']==0 else plan_droplets(policy,seed=seed,source_size=[w,h])
    if not plans:
        receipt.update(drops=[],roi_evaluated_pixels=0,union_support_pixels=0,connected_groups=0)
        return image,fields,receipt
    result=image.copy();count(counters,'droplet_plan_calls');evaluated=0
    color=np.asarray((.31,.14,.047) if policy['kind']=='coffee' else (.79,.86,.9),np.float32)
    opacity_gain=1. if policy['kind']=='coffee' else .22
    for plan in plans:
        bx0,by0,bx1,by1=plan['support_box_uv']
        x0,y0=max(0,math.floor(bx0*w)),max(0,math.floor(by0*h))
        x1,y1=min(w,math.ceil(bx1*w)),min(h,math.ceil(by1*h))
        u=(np.arange(x0,x1)+.5)/w;v=(np.arange(y0,y1)+.5)/h
        cx,cy=plan['center_uv'];rx,ry=plan['radius_uv']
        q=((u-cx)/rx)[None,:]**2+((v-cy)/ry)[:,None]**2
        inside=q<1;q=np.minimum(q,1)
        support=((1-q)**2*(1+2*q)*inside*policy['strength']).astype(np.float32)
        rim=(729/16*q**4*(1-q)**2*inside*policy['drying_fraction']*policy['strength']).astype(np.float32)
        alpha=np.minimum(1,opacity_gain*policy['concentration']*(.45*support+.55*rim)).astype(np.float32)
        window=np.s_[y0:y1,x0:x1]
        result[window]*=(1-alpha[...,None])+alpha[...,None]*color
        old=fields['droplet_pigment_opacity'][window]
        old[:]=1-(1-old)*(1-alpha)
        for name,value in (('droplet_union_support',np.maximum(support,rim)),('droplet_drying_rim',rim),
                ('droplet_moisture',support*policy['moisture'])):
            np.maximum(fields[name][window],value,out=fields[name][window])
        evaluated+=(x1-x0)*(y1-y0)
    active=fields['droplet_union_support']>1/255
    receipt.update(drops=plans,roi_evaluated_pixels=evaluated,union_support_pixels=int(active.sum()),
        union_support_fraction=float(active.mean()),connected_groups=support_components(active),
        union_definition='single_boolean_union_gt_1_over_255_not_sum_of_drop_areas')
    count(counters,'droplet_roi_pixels',evaluated);count(counters,'droplet_instances',len(plans))
    return result,fields,receipt
