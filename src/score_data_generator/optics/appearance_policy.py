"""Paper-UV droplets, procedural illumination and transparent sleeve policy."""
from .validation import fields,number,integer,vector,choice
from .print_policy import normalize_print, ROLES as PRINT_ROLES
from .show_through_policy import normalize_show_through, ROLE as SHOW_THROUGH_ROLE, ROLE_MEANING
from .paper_aging_policy import normalize_paper_aging, ROLES as AGING_ROLES
from .paper_material_policy import normalize_base, BASE_ROLES
from score_data_generator.materials.episode_policy import normalize_episodes, ROLES as LIQUID_ROLES

SHOW_THROUGH_ROLES={SHOW_THROUGH_ROLE: ROLE_MEANING}

DROPLET_ROLES={
    'droplet_union_support':'source_uv_max_of_all_compact_interiors_and_drying_rims_not_sum_or_visible_ink',
    'droplet_pigment_opacity':'source_uv_combined_color_absorption_fraction',
    'droplet_drying_rim':'source_uv_max_compact_drying_rim_strength',
    'droplet_moisture':'source_uv_max_liquid_moisture_fraction'}
ILLUMINATION_ROLES={
    'illumination_direct_visibility':'procedural_source_uv_direct_light_fraction_not_geometric_visibility',
    'illumination_gain_over_two':'actual_normal_ambient_plus_modulated_direct_gain_divided_by_two'}
SLEEVE_ROLES={
    'sleeve_reflection_contribution_over_twelve':'source_uv_max_rgb_added_reflection_radiance_divided_by_twelve',
    'sleeve_transmittance':'source_uv_coefficient_on_existing_paper_radiance_not_glyph_visibility'}
APPEARANCE_ROLES={**PRINT_ROLES,**AGING_ROLES,**BASE_ROLES,**SHOW_THROUGH_ROLES,**DROPLET_ROLES,**LIQUID_ROLES,**ILLUMINATION_ROLES,**SLEEVE_ROLES}


def normalize_droplets(value):
    if value is None:return None
    if type(value) is dict and value.get('policy_id')=='area-sampled-compact-splatter-v1':
        from .splatter_policy import normalize_area_splatter
        return normalize_area_splatter(value)
    if type(value) is dict and value.get('policy_id')=='mixed-compact-splatter-v2':
        from .splatter_policy import normalize_splatter
        return normalize_splatter(value)
    result=fields(value,{'strength':1.,'kind':'coffee','cluster_count':6,'drops_per_cluster':5,
        'radius_uv':.009,'spread_uv':.045,'region_uv':[.08,.08,.92,.92],
        'concentration':.6,'drying_fraction':1.,'moisture':0.},'DROPLETS')
    for name in ('strength','concentration','drying_fraction','moisture'):
        result[name]=number(result[name],0,1,'DROPLETS_'+name.upper())
    result['kind']=choice(result['kind'],{'coffee','water'},'DROPLETS_KIND')
    for name,high in (('cluster_count',16),('drops_per_cluster',12)):
        result[name]=integer(result[name],1,high,'DROPLETS_'+name.upper())
    result['radius_uv']=number(result['radius_uv'],.002,.035,'DROPLETS_RADIUS')
    result['spread_uv']=number(result['spread_uv'],.005,.1,'DROPLETS_SPREAD')
    region=vector(result['region_uv'],4,0,1,'DROPLETS_REGION')
    if region[2]-region[0]<.1 or region[3]-region[1]<.1:raise ValueError('OPTICS_DROPLETS_REGION_ORDER')
    result['region_uv']=region
    return result


def normalize_illumination(value):
    if value is None:return None
    if type(value) is dict and value.get('policy_id')=='metric-shadow-instances-v1':
        from .metric_shadow_policy import normalize_metric_illumination
        return normalize_metric_illumination(value)
    if type(value) is dict and value.get('policy_id')=='procedural-shadow-instances-v2':
        from .shadow_policy import normalize_illumination_v2
        return normalize_illumination_v2(value)
    result=fields(value,{'strength':1.,'ambient':.55,'direct':.45,'light_direction_world':[-.64,-.48,.6],
        'shadow_kind':'broad','shadow_strength':.5,'center_uv':[.5,.45],
        'angle_degrees':-20.,'width_uv':.4,'softness_uv':.12},'ILLUMINATION')
    for name in ('strength','ambient','direct','shadow_strength'):
        result[name]=number(result[name],0,1,'ILLUMINATION_'+name.upper())
    result['light_direction_world']=vector(result['light_direction_world'],3,-10000,10000,'ILLUMINATION_LIGHT',unit=True)
    result['shadow_kind']=choice(result['shadow_kind'],{'none','broad','band','edge'},'SHADOW_KIND')
    result['center_uv']=vector(result['center_uv'],2,0,1,'SHADOW_CENTER')
    for name,lo,hi in (('angle_degrees',-180,180),('width_uv',.02,1),('softness_uv',.001,.5)):
        result[name]=number(result[name],lo,hi,'SHADOW_'+name.upper())
    return result


def normalize_sleeve(value):
    if value is None:return None
    if type(value) is dict and value.get('policy_id')=='thin-sleeve-pose-v2':
        from .sleeve_policy import normalize_sleeve_v2
        return normalize_sleeve_v2(value)
    result=fields(value,{'strength':1.,'ior':1.47,'transmission':.98,'roughness':.045,
        'wrinkle_amplitude':0.,'wrinkle_frequency':4.,'lights':[{'direction_world':[0.,0.,1.],
            'angular_size_degrees':[16.,48.],'rotation_degrees':0.,'radiance':8.,'color_rgb':[1.,1.,1.]}]},'SLEEVE')
    for name,lo,hi in (('strength',0,1),('ior',1,2),('transmission',0,1),('roughness',.015,.35),
            ('wrinkle_amplitude',0,.08),('wrinkle_frequency',0,12)):
        result[name]=number(result[name],lo,hi,'SLEEVE_'+name.upper())
    lights=result['lights']
    if type(lights) not in (list,tuple) or not 1<=len(lights)<=4:raise ValueError('OPTICS_SLEEVE_LIGHT_COUNT')
    result['lights']=[normalize_light(light) for light in lights]
    if sum(light['radiance'] for light in result['lights'])>12:raise ValueError('OPTICS_SLEEVE_TOTAL_RADIANCE_BOUND')
    return result


def normalize_light(value):
    result=fields(value,{'direction_world':[0.,0.,1.],'angular_size_degrees':[16.,48.],
        'rotation_degrees':0.,'radiance':8.,'color_rgb':[1.,1.,1.]},'SLEEVE_LIGHT')
    result['direction_world']=vector(result['direction_world'],3,-10000,10000,'SLEEVE_LIGHT_DIRECTION',unit=True)
    result['angular_size_degrees']=vector(result['angular_size_degrees'],2,1,90,'SLEEVE_LIGHT_SIZE')
    result['rotation_degrees']=number(result['rotation_degrees'],-180,180,'SLEEVE_LIGHT_ROTATION')
    result['radiance']=number(result['radiance'],0,12,'SLEEVE_LIGHT_RADIANCE')
    result['color_rgb']=vector(result['color_rgb'],3,0,1,'SLEEVE_LIGHT_COLOR')
    return result


def normalize_appearance(value=None):
    value={} if value is None else value
    if type(value) is dict and 'paper_aging' in value:
        # The new AGE-only request admits explicitly inactive components.
        # Historical print/P3 null rejection remains unchanged without AGE.
        value={k:v for k,v in value.items() if k not in ('print','show_through') or v is not None}
    printing = type(value) is dict and 'print' in value
    show_through = type(value) is dict and 'show_through' in value
    aging = type(value) is dict and 'paper_aging' in value
    base = type(value) is dict and 'paper_base' in value
    liquids = type(value) is dict and 'liquids' in value
    result=fields(value,{'droplets':None,'illumination':None,'sleeve':None,
        **({'print':None} if printing else {}),
        **({'paper_aging':None} if aging else {}),
        **({'paper_base':None} if base else {}),
        **({'liquids':None} if liquids else {}),
        **({'show_through':None} if show_through else {})},'APPEARANCE')
    return {**({'print':normalize_print(result['print'])} if printing else {}),
        **({'paper_aging':normalize_paper_aging(result['paper_aging'])} if aging else {}),
        **({'paper_base':normalize_base(result['paper_base'])} if base else {}),
        **({'liquids':normalize_episodes(result['liquids'])} if liquids else {}),
        **({'show_through':normalize_show_through(result['show_through'])} if show_through else {}),
        'droplets':normalize_droplets(result['droplets']),
        'illumination':normalize_illumination(result['illumination']),
        'sleeve':normalize_sleeve(result['sleeve'])}


def appearance_roles(policy):
    policy=normalize_appearance(policy)
    return {key:meaning for name,roles in (('print',PRINT_ROLES),('paper_aging',AGING_ROLES),('paper_base',BASE_ROLES),('show_through',SHOW_THROUGH_ROLES),('droplets',DROPLET_ROLES),
        ('liquids',LIQUID_ROLES),('illumination',ILLUMINATION_ROLES),('sleeve',SLEEVE_ROLES))
        if policy.get(name) is not None for key,meaning in roles.items()}
