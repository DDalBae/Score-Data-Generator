"""Pure bounded episode expansion and actual ring-contact attachment."""
import math
from hashlib import sha256

from score_data_generator.contracts import canonical_json_bytes
from .episode_policy import normalize_episodes, instance_seed, PAPER_MM, POLICY_V2, POLICY_RUNOFF
from .plan import plan_sheet_liquids
from .runoff import plan_runoff
from .texture import correlated_scalar


def _digest(value):
    return sha256(canonical_json_bytes(value)).hexdigest()


def contact_anchor(plan, direction):
    """Solve the actual irregular shore outside its gap, without a seed search."""
    theta = math.atan2(direction[1]*plan['page_aspect'], direction[0])
    delta = math.atan2(math.sin(theta-plan['ring_angle']), math.cos(theta-plan['ring_angle']))
    if abs(delta) < plan['ring_gap']+.25:
        theta = plan['ring_angle'] + plan['ring_gap']+.25
    cosine, sine = math.cos(theta), math.sin(theta)
    scale = math.hypot(cosine, sine/plan['ring_aspect'])
    low, high = .9/scale, 1.1/scale
    for _ in range(48):
        r = (low+high)/2
        shore = r*scale-(1+.045*(correlated_scalar(r*cosine, r*sine, plan['seed'], 1.6)-.5))
        if shore > 0: high = r
        else: low = r
    r = (low+high)/2
    return [plan['center_uv'][0]+r*cosine*plan['radius_page_width'],
        plan['center_uv'][1]+r*sine*plan['radius_page_width']/plan['page_aspect']]


def plan_episodes(value, surface):
    policy = normalize_episodes(value)
    diverse=policy['policy_id'] in (POLICY_V2,POLICY_RUNOFF)
    root_seed=policy['master_seed'] if diverse else policy['root_seed']
    if (surface.width_mm, surface.height_mm) != PAPER_MM:
        raise ValueError('LIQUID_EPISODE_A4_FRAME')
    final_hash = _digest(surface.as_mapping())
    flat_hash = _digest({'frame':'REFERENCE_MATERIAL_MM','paper_size_mm':list(PAPER_MM),'height_mm':0.})
    def make(row, identity, *, center_uv=None):
        seed = row.get('seed', instance_seed(root_seed, identity))
        if diverse:
            from score_data_generator.optics.instance_ids import material_stream_seed
            streams={name:material_stream_seed(root_seed,policy['realization_key'],identity,name,
                row.get(name+'_variant',0) if name in ('shape','texture') else 0)
                for name in ('shape','texture','size','position','concentration','color')}
            seed=streams['shape']
        legacy = {'effect':row['kind'], 'coverage':math.pi*row['nominal_radius_mm']**2/math.prod(PAPER_MM),
            'concentration':row['concentration'], 'moisture':0., 'drying_fraction':1.,
            'center_uv':center_uv or [a/b for a,b in zip(row['center_mm'],PAPER_MM)],
            'direction_uv':row.get('direction_uv',[.15,1.]), 'flow_length':row.get('flow_length_mm',147.)/210.,
            'seed':seed, **({'color_rgb':row['color_rgb']} if 'color_rgb' in row else {})}
        runoff_path = (plan_runoff(root_seed,policy['realization_key'],identity,row['runoff'])
            if 'runoff' in row else None)
        plan = plan_sheet_liquids({'history':row['history'],'liquids':[legacy]},surface,root_seed,
            runoff_path=runoff_path)[0]
        if runoff_path is not None:
            flow = plan['flow']
            requested = row.get('flow_length_mm',147.)
            termination = flow.get('termination_reason',
                'length_complete' if abs(flow['traced_world_length_mm']-requested)<=1e-9 else
                'boundary' if flow['edge_reached'] else 'stationary' if flow['stationary_steps'] else 'point_limit')
            plan['runoff_path'] = {**runoff_path, 'termination_reason':termination}
        if diverse:
            from .morphology import shape_plan
            for key in ('blobs','ring_angle','ring_gap','ring_aspect','rim_width_page_width'):
                plan.pop(key)
            plan['morphology']=shape_plan(streams['shape'],row.get('shape_variant',0),row['kind'])
            plan['stream_seeds']=streams
            if plan['flow'] is not None and len(plan['flow']['points_uv'])>256:
                raise ValueError('LIQUID_MORPHOLOGY_PATH_BOUND')
            if row['kind']=='edge_spill':
                # Reflect blob centres into the paper half-planes at the real
                # reached edge. This non-expansive map preserves the parent
                # inscribed-disk overlap after clipping, without a connector.
                end=plan['flow']['points_uv'][-1]
                for blob in plan['morphology']['end_blobs']:
                    for axis in (0,1):
                        if end[axis]==0.:blob[axis]=abs(blob[axis])
                        elif end[axis]==1.:blob[axis]=-abs(blob[axis])
        return {'instance_id':identity, 'nominal_radius_mm':row['nominal_radius_mm'],
            'declared_flow_length_mm':row.get('flow_length_mm',147.), 'history':row['history'],
            'deposition_geometry_sha256':final_hash if row['history']=='spilled_on_curved_surface' else flat_hash,
            'deposition_frame':'FINAL_WORLD_SURFACE' if row['history']=='spilled_on_curved_surface' else 'REFERENCE_MATERIAL_MM',
            'plan':plan}
    instances = [make(row,row['instance_id']) for row in policy['instances']]
    episodes = []
    for cup in policy['cup_episodes']:
        ring_id, runoff_id = cup['episode_id']+'.ring', cup['episode_id']+'.runoff'
        base = {k:cup[k] for k in ('center_mm','concentration','history')}
        if diverse:base.update({k:cup[k] for k in ('shape_variant','texture_variant')})
        ring = make({**base,'kind':'coffee_ring','nominal_radius_mm':cup['ring_radius_mm'],
            **({'seed':instance_seed(cup['seed'],ring_id)} if 'seed' in cup else {})},ring_id)
        solve_contact=contact_anchor
        if diverse:
            from .morphology import contact_anchor as solve_contact
        anchor = solve_contact(ring['plan'],cup['runoff_direction_uv'])
        runoff = make({**base,'kind':'poured_trail','nominal_radius_mm':cup['runoff_radius_mm'],
            'flow_length_mm':cup['runoff_length_mm'],'direction_uv':cup['runoff_direction_uv'],
            **({'runoff':cup['runoff']} if 'runoff' in cup else {}),
            **({'seed':instance_seed(cup['seed'],runoff_id)} if 'seed' in cup else {})},runoff_id,center_uv=anchor)
        instances.extend((ring,runoff))
        episodes.append({'episode_id':cup['episode_id'],'ring_id':ring_id,'runoff_id':runoff_id,
            'contact_uv':anchor,'contact_mm':[a*b for a,b in zip(anchor,PAPER_MM)],
            'dependency':[ring_id,runoff_id], 'method':('actual_v2_positive_contact_arc_64_candidates' if diverse
                else 'actual_irregular_shore_root_48_steps_outside_gap')})
    instances.sort(key=lambda r:r['instance_id'])
    return {'policy':policy,'seed':root_seed,'final_surface_sha256':final_hash,
        'instances':instances,'episodes':episodes,'order':[r['instance_id'] for r in instances],
        'seed_domain':('paper-material-streams-v1:master_seed:realization_key:instance_id:stream:variant;'
            'paper-runoff-path-streams-v1:master_seed:realization_key:expanded_instance_id:path_variant;geometry_separate'
            if policy['policy_id']==POLICY_RUNOFF else
            'paper-material-streams-v1:master_seed:realization_key:instance_id:stream:variant;geometry_separate'
            if diverse else 'paper-liquid-episodes-v1:root_seed:instance_id; explicit_seed_overrides'),
        'source_frame':'SOURCE_PAPER_UV_PHYSICAL_MM','paper_size_mm':list(PAPER_MM)}
