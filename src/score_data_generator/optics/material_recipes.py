"""Versioned synthetic material distributions in the existing recipe dispatch.

Geometry and background stay explicit. Independent named streams realize a
closed numeric appearance once; no source labels, images or selection retries.
"""
import math
import random

from .instance_ids import material_stream_seed
from .validation import fields, choice, integer, seed

POLICY = 'paper-material-diversity-recipes-v1'
PROFILES = {'sparse-small':(1,3), 'wide-pool':(1,3), 'cup-group':(2,4),
    'mixed-dry':(3,5), 'eight-instance-bound':(8,8), 'edge-mixture':(2,4)}


def normalize_material_recipe(value):
    result=fields(value,{'policy_id':POLICY,'name':None,'master_seed':None,'realization_key':None,
        'placement_stratum':'upper','history':'stained_flat_then_deformed','material_profile':'neutral','count':None},'MATERIAL_RECIPE')
    if result['policy_id']!=POLICY:raise ValueError('MATERIAL_RECIPE_POLICY')
    result['master_seed']=seed(result['master_seed'])
    material_stream_seed(result['master_seed'],result['realization_key'],'validation','count')
    result['name']=choice(result['name'],PROFILES,'MATERIAL_RECIPE_NAME')
    result['placement_stratum']=choice(result['placement_stratum'],('upper','interior','edge'),'MATERIAL_PLACEMENT')
    from score_data_generator.materials.policy import HISTORIES
    result['history']=choice(result['history'],HISTORIES,'MATERIAL_HISTORY')
    result['material_profile']=choice(result['material_profile'],('neutral','cream_age2_density'),'MATERIAL_PROFILE')
    if result['count'] is not None:
        result['count']=integer(result['count'],0,8,'MATERIAL_COUNT')
        lo,hi=PROFILES[result['name']]
        if result['count'] and not lo<=result['count']<=hi:raise ValueError('MATERIAL_RECIPE_COUNT_PROFILE')
    if (result['name']=='edge-mixture') != (result['placement_stratum']=='edge'):
        raise ValueError('MATERIAL_RECIPE_EDGE_STRATUM')
    return result


def _rng(recipe, name, stream):
    return random.Random(material_stream_seed(recipe['master_seed'],recipe['realization_key'],name,stream))


def realize_material_recipe(value):
    from .appearance_policy import normalize_appearance
    from score_data_generator.materials.episode_policy import POLICY_V2
    recipe=normalize_material_recipe(value);profile=recipe['name']
    count=recipe['count']
    if count is None:count=_rng(recipe,'occurrences','count').randint(*PROFILES[profile])
    instances=[];cups=[]
    def row(index, kind=None, large=False):
        name=f'm{index:02d}'
        kinds=('coffee_spill','water_tide','liquid_splash','coffee_ring')
        kind=kind or _rng(recipe,name,'kind').choice(kinds)
        size_rng=_rng(recipe,name,'size');position_rng=_rng(recipe,name,'position')
        low,high=(35.,55.) if large else (10.,18.) if profile=='eight-instance-bound' else (10.,22.)
        radius=math.exp(size_rng.uniform(math.log(low),math.log(high)))
        center=[position_rng.uniform(65,145),position_rng.uniform(38,80)]
        if recipe['placement_stratum']=='interior':center=[position_rng.uniform(65,145),position_rng.uniform(95,195)]
        if large:center=[position_rng.uniform(90,120),position_rng.uniform(55,75)]
        concentration=.28 if profile=='eight-instance-bound' else _rng(recipe,name,'concentration').uniform(
            .25 if large or profile=='cup-group' else .2,.5 if large or profile=='cup-group' else .45)
        color_rng=_rng(recipe,name,'color')
        color=([color_rng.randint(204,217),color_rng.randint(216,227),color_rng.randint(218,231)] if kind=='water_tide'
            else [color_rng.randint(139,154),color_rng.randint(92,108),color_rng.randint(48,62)])
        return {'instance_id':name,'kind':kind,'center_mm':center,'nominal_radius_mm':radius,
            'concentration':concentration,'color_rgb':color,'history':recipe['history'],
            'shape_variant':_rng(recipe,name,'shape').randint(0,65535),'texture_variant':0,
            'flow_length_mm':size_rng.uniform(55,90),'direction_uv':[.15,1.]}
    start=0
    if profile=='cup-group' and count:
        base=row(0);size_rng=_rng(recipe,'cup0','size')
        cups.append({'episode_id':'cup0','center_mm':base['center_mm'],
            'ring_radius_mm':size_rng.uniform(25,42),'runoff_radius_mm':size_rng.uniform(10,18),
            'runoff_length_mm':size_rng.uniform(40,95),'runoff_direction_uv':[.15,1.],
            'concentration':base['concentration'],'history':recipe['history'],
            'shape_variant':base['shape_variant'],'texture_variant':0})
        start=2
    for i in range(start,count):
        if profile=='mixed-dry' and i==0:
            item=row(i,'poured_trail');item['center_mm'][1]=30.
        elif profile in ('wide-pool','mixed-dry') and i==(1 if profile=='mixed-dry' else 0):
            item=row(i,'coffee_spill',large=True)
        elif profile=='edge-mixture' and i==0:
            item=row(i,'edge_spill');item.update(center_mm=[180.,85.],flow_length_mm=100.,direction_uv=[1.,.2])
        else:item=row(i)
        instances.append(item)
    appearance={'liquids':{'policy_id':POLICY_V2,'master_seed':recipe['master_seed'],
        'realization_key':recipe['realization_key'],'instances':instances,'cup_episodes':cups}}
    if recipe['material_profile']=='cream_age2_density':
        appearance.update(paper_base={'policy_id':'paper-base-color-v1','color_srgb8':[246,238,220]},
            paper_aging={'policy_id':'paper-edge-aging-v2','master_seed':recipe['master_seed'],
                'realization_key':recipe['realization_key'],'variant':0},
            print={'density_loss':.08,'strength':1.,'dropout_fraction':0.,'dropout_loss':0.,'edge_mm':0.},
            illumination={'strength':1.,'ambient':.65,'direct':.35,'light_direction_world':[-.3,-.2,1.],
                'shadow_kind':'none','shadow_strength':0.})
    return {'appearance':normalize_appearance(appearance),'lens':None,'sensor':None}


def realization_binding(optics):
    from hashlib import sha256
    from score_data_generator.contracts import canonical_json_bytes
    return {'recipe_intent_sha256':None if 'recipe' not in optics else sha256(canonical_json_bytes(optics['recipe'])).hexdigest(),
        'numeric_realization_sha256':sha256(canonical_json_bytes(optics['appearance'])).hexdigest(),
        'seed_namespace':'paper-material-streams-v1',
        'geometry_seed_owner':'existing_single_page_optics_component_seeds_explicit_capture_seed',
        'distribution_scope':'versioned_synthetic_style_not_real_scan_frequency'}
