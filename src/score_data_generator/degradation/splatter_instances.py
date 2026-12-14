"""Stable explicit mixed liquid instances evaluated in conservative compact ROIs."""
import math
from score_data_generator.optics.splatter_policy import normalize_splatter, support_box
from score_data_generator.optics.appearance_policy import DROPLET_ROLES
from score_data_generator.optics.regions import support_components
from score_data_generator.optics.radiance import count


def drop_plans(policy):
    return [{**drop,'support_box_uv':support_box(drop)} for drop in policy['drops']]


def apply_splatter(image,policy,*,seed,counters=None):
    import numpy as np
    area=policy.get('policy_id')=='area-sampled-compact-splatter-v1'
    if area:
        from score_data_generator.optics.splatter_policy import normalize_area_splatter,area_steps
        from score_data_generator.optics.validation import seed as validate_seed
        seed=validate_seed(seed)
        policy=normalize_area_splatter(policy)
    else:policy=normalize_splatter(policy)
    h,w=image.shape[:2]
    fields={name:np.zeros((h,w),np.float32) for name in DROPLET_ROLES}
    plans=drop_plans(policy)
    receipt={'schema_version':'mixed_compact_splatter_v2','policy':policy,'seed':seed,
        'source_raster_size':[w,h],'frame':'SOURCE_PAPER_UV','roles':dict(DROPLET_ROLES),
        'drops':plans,'planned_drop_count':len(plans),
        'planned_cluster_count':len({d['cluster_id'] for d in plans}),
        'instance_order':'ascending_drop_id','stochastic_parameters':'NONE',
        'fluid_plan_calls':0,'flow_distance_evaluations':0,'full_page_liquid_evaluations':0,
        'support_kernel':'compact_cubic_interior_and_polynomial_drying_rim_zero_outside_boundary',
        'union_definition':'single_boolean_union_gt_1_over_255_not_sum_of_drop_areas',
        'visible_glyph_ink':'NOT_COMPUTED'}
    if area:
        receipt.update(schema_version='area_sampled_compact_splatter_v1',
            area_sampling={'policy':'radius_bounded_midpoint_square_v1',
                'steps_by_drop':{d['drop_id']:area_steps(d,(w,h)) if policy['strength'] else 0 for d in plans}})
    result=image.copy() if policy['strength'] and plans else image
    evaluated=0;summed_support=0;quadrature_evaluated=0
    for drop in plans if policy['strength'] else ():
        bx0,by0,bx1,by1=drop['support_box_uv']
        x0,y0=max(0,math.floor(bx0*w)),max(0,math.floor(by0*h))
        x1,y1=min(w,math.ceil(bx1*w)),min(h,math.ceil(by1*h))
        u=(np.arange(x0,x1)+.5)/w-drop['center_uv'][0]
        v=(np.arange(y0,y1)+.5)/h-drop['center_uv'][1]
        angle=math.radians(drop['angle_degrees']);rx,ry=drop['radius_uv']
        x=(u[None,:]*math.cos(angle)+v[:,None]*math.sin(angle))/rx
        y=(-u[None,:]*math.sin(angle)+v[:,None]*math.cos(angle))/ry
        from .drop_kernel import drop_kernel
        if area:
            steps=area_steps(drop,(w,h))
            support=np.zeros(x.shape,np.float32);rim=np.zeros(x.shape,np.float32)
            for sy in range(steps):
                for sx in range(steps):
                    du=((sx+.5)/steps-.5)/w;dv=((sy+.5)/steps-.5)/h
                    a,b=drop_kernel(drop,x+(du*math.cos(angle)+dv*math.sin(angle))/rx,
                        y+(-du*math.sin(angle)+dv*math.cos(angle))/ry,policy['strength'])
                    support+=a;rim+=b
            support/=steps*steps;rim/=steps*steps
            quadrature_evaluated+=(x1-x0)*(y1-y0)*steps*steps
        else:
            support,rim=drop_kernel(drop,x,y,policy['strength'])
        opacity_gain=1. if drop['kind']=='coffee' else .22
        color=np.asarray((.31,.14,.047) if drop['kind']=='coffee' else (.79,.86,.9),np.float32)
        alpha=np.minimum(1,opacity_gain*drop['concentration']*(.45*support+.55*rim)).astype(np.float32)
        window=np.s_[y0:y1,x0:x1];result[window]*=(1-alpha[...,None])+alpha[...,None]*color
        old=fields['droplet_pigment_opacity'][window];old[:]=1-(1-old)*(1-alpha)
        active=np.maximum(support,rim)
        for name,value in (('droplet_union_support',active),('droplet_drying_rim',rim),
                ('droplet_moisture',support*drop['moisture'])):
            np.maximum(fields[name][window],value,out=fields[name][window])
        evaluated+=(x1-x0)*(y1-y0);summed_support+=int((active>1/255).sum())
    active=fields['droplet_union_support']>1/255
    receipt.update(roi_evaluated_pixels=evaluated,sum_individual_support_pixels=summed_support,
        union_support_pixels=int(active.sum()),union_support_fraction=float(active.mean()),
        connected_groups=support_components(active) if active.any() else 0)
    if area:
        receipt['area_sampling']['evaluated_positions']=quadrature_evaluated
        count(counters,'droplet_area_positions',quadrature_evaluated)
    count(counters,'droplet_roi_pixels',evaluated);count(counters,'droplet_instances',len(plans) if policy['strength'] else 0)
    return result,fields,receipt
