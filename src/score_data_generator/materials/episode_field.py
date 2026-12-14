"""Bounded physical liquid coefficients, independent of image/capture producers."""
from hashlib import sha256

from .episode_plan import plan_episodes
from .episode_policy import ROLES, POLICY_V2, POLICY_RUNOFF
from .liquid_field import liquid_fields

MAX_ROWS = 120
THRESHOLD = 1/255


def arithmetic(policy):
    selected=policy['policy_id']
    kernel=('continuous_connected_morphology_v2;bounded-single-runoff-heading-v1'
        if selected==POLICY_RUNOFF else
        'continuous_connected_morphology_v2' if selected==POLICY_V2 else 'legacy_field_order')
    return 'global_f64_centres;'+kernel+';id_ordered_f64_absorption_product;independent_f32_fields;linear_f32_times_one_minus_loss'


def receipt_schema(policy):
    selected=policy['policy_id']
    return ('source_liquid_runoff_v1' if selected==POLICY_RUNOFF else
        'source_liquid_episodes_v2' if selected==POLICY_V2 else 'source_liquid_episodes_v1')


def source_fields(size, policy, surface, *, tile_rows=MAX_ROWS, observe_tile=None):
    import numpy as np
    if type(tile_rows) is not int or not 1 <= tile_rows <= MAX_ROWS:
        raise ValueError('LIQUID_EPISODE_TILE_BOUND')
    if type(size) not in (list,tuple) or len(size)!=2 or any(type(n) is not int or n<2 for n in size) or size[0]*size[1]>16_000_000:
        raise ValueError('LIQUID_EPISODE_PIXEL_BOUND')
    w,h = size
    if (w,h)!=(surface.source_width,surface.source_height):
        raise ValueError('LIQUID_EPISODE_SOURCE_FRAME')
    if observe_tile is not None and not callable(observe_tile):
        raise ValueError('LIQUID_EPISODE_OBSERVER')
    plan = plan_episodes(policy,surface)
    evaluate=liquid_fields
    morphology=plan['policy']['policy_id'] in (POLICY_V2,POLICY_RUNOFF)
    if morphology:
        from .morphology_field import liquid_fields as evaluate
        from .morphology import minimum_feature_mm
        if any(minimum_feature_mm(r['plan'])*min(w/surface.width_mm,h/surface.height_mm)<1.
               for r in plan['instances']):
            raise ValueError('LIQUID_MORPHOLOGY_MINIMUM_SOURCE_FEATURE')
    fields = {name:np.zeros((h,w),np.float32) for name in ROLES}
    observations = [{'instance_id':r['instance_id'],'support_pixels':0,'pigment_pixels':0,
        'bounds_px':None,'touches_paper_boundary':False,'maximum_pigment_amount':0.}
        for r in plan['instances']]
    digests = [{name:sha256() for name in ('support','pigment','drying_shore')} for _ in observations]
    u = (np.arange(w,dtype=np.float64)[None,:]+.5)/w
    for start in range(0,h,tile_rows):
        stop = min(h,start+tile_rows)
        v = (np.arange(start,stop,dtype=np.float64)[:,None]+.5)/h
        shape = (stop-start,w)
        union,amount,shore = (np.zeros(shape,np.float64) for _ in range(3))
        tint = np.ones((*shape,3),np.float64)
        for index, instance in enumerate(plan['instances']):
            row = instance['plan']
            if observe_tile is None:
                support,pigment,deposited = evaluate(u,v,row)
            elif morphology:
                support,pigment,deposited,components = evaluate(u,v,row,return_components=True)
                observe_tile(instance,row,start,stop,components)
            else:
                support,pigment,deposited = evaluate(u,v,row)
                empty=np.zeros_like(support)
                observe_tile(instance,row,start,stop,
                    {'origin':support,'tube':empty,'end_pool':empty})
            alpha = np.clip(pigment*row['concentration'],0,1)
            color = np.asarray(row['color_rgb'],np.float64)/255.
            color = np.where(color<=.04045,color/12.92,((color+.055)/1.055)**2.4)
            tint *= 1-alpha[...,None]+alpha[...,None]*color
            union = np.maximum(union,support)
            amount = 1-(1-amount)*(1-alpha)
            shore = np.maximum(shore,deposited)
            for name,value in zip(('support','pigment','drying_shore'),(support,alpha,deposited)):
                digests[index][name].update(value.astype('<f4').tobytes(order='C'))
            active = support>THRESHOLD
            obs = observations[index]
            obs['support_pixels'] += int(active.sum())
            obs['pigment_pixels'] += int((alpha>THRESHOLD).sum())
            obs['maximum_pigment_amount'] = max(obs['maximum_pigment_amount'],float(alpha.max()))
            ys,xs = np.nonzero(active)
            if len(xs):
                bounds = [int(xs.min()),int(ys.min())+start,int(xs.max())+1,int(ys.max())+start+1]
                old = obs['bounds_px']
                obs['bounds_px'] = bounds if old is None else [min(old[0],bounds[0]),min(old[1],bounds[1]),max(old[2],bounds[2]),max(old[3],bounds[3])]
                obs['touches_paper_boundary'] |= bool(active[:,0].any() or active[:,-1].any() or
                    (start==0 and active[0].any()) or (stop==h and active[-1].any()))
        fields['liquid_union_support'][start:stop] = union
        fields['liquid_pigment_amount'][start:stop] = amount
        fields['liquid_drying_shore'][start:stop] = shore
        for channel,color in enumerate(('red','green','blue')):
            fields['liquid_'+color+'_loss'][start:stop] = 1-tint[...,channel]
    pixel_mm2 = surface.width_mm*surface.height_mm/(w*h)
    for index,obs in enumerate(observations):
        obs['support_reference_mm2'] = obs['support_pixels']*pixel_mm2
        obs['support_fraction'] = obs['support_pixels']/(w*h)
        bounds = obs['bounds_px']
        obs['bounds_mm'] = None if bounds is None else [bounds[0]*surface.width_mm/w,bounds[1]*surface.height_mm/h,
            bounds[2]*surface.width_mm/w,bounds[3]*surface.height_mm/h]
        obs['field_sha256'] = {name:d.hexdigest() for name,d in digests[index].items()}
    union_count = int((fields['liquid_union_support']>THRESHOLD).sum())
    receipt = {'schema_version':receipt_schema(plan['policy']),'plan':plan,
        'source_raster_size':[w,h],'roles':dict(ROLES),
        'source_field_sha256':{name:sha256(value.astype('<f4',copy=False).tobytes(order='C')).hexdigest() for name,value in fields.items()},
        'observations':{'instances':observations,'union_support_pixels':union_count,
            'union_reference_mm2':union_count*pixel_mm2,'union_fraction':union_count/(w*h),
            'threshold':THRESHOLD,'comparison':'>','area_frame':'REFERENCE_MATERIAL_MM2_NOT_DEFORMED_SURFACE_AREA'},
        'arithmetic':arithmetic(plan['policy']),
        'visible_ink':'NOT_COMPUTED','fluid_calibration':'NOT_COMPUTED'}
    return fields,receipt


def apply_absorption(linear, fields):
    import numpy as np
    result = linear.copy()
    for channel,color in enumerate(('red','green','blue')):
        result[...,channel] *= np.float32(1)-fields['liquid_'+color+'_loss']
    return result
