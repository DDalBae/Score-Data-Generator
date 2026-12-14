"""Portable strict policy and role admission; no image or producer imports."""
from .validation import fields
from .appearance_policy import (APPEARANCE_ROLES,appearance_roles,normalize_appearance,
    normalize_droplets,normalize_illumination,normalize_sleeve)
from .camera_policy import (LENS_ROLES,SENSOR_ROLES,lens_roles,sensor_roles,
    normalize_lens,normalize_sensor,logical_sensor_size)

OPTICS_POLICY='single-page-optics-v1'
OPTICS_POLICY_V2='single-page-optics-v2'
MAX_LINEAR_RADIANCE=16.


def normalize_optics(value=None):
    value={} if value is None else value
    if type(value) is dict and value.get('policy_id') == OPTICS_POLICY_V2:
        return _normalize_v2(value)
    result=fields(value,{'policy_id':OPTICS_POLICY,'appearance':None,'lens':None,'sensor':None},'POLICY')
    if result['policy_id']!=OPTICS_POLICY:raise ValueError('OPTICS_POLICY_ID')
    appearance=result['appearance']
    if type(appearance) is dict and any(k in appearance for k in ('print', 'paper_aging', 'paper_base', 'show_through','liquids')):
        raise ValueError('OPTICS_COMPONENT_REQUIRES_V2')
    components=([appearance.get(key) for key in ('droplets','illumination','sleeve')]
        if type(appearance) is dict else [])+[result['lens'],result['sensor']]
    if any(type(component) is dict and 'policy_id' in component for component in components):
        raise ValueError('OPTICS_COMPONENT_REQUIRES_V2')
    return {'policy_id':OPTICS_POLICY,'appearance':normalize_appearance(result['appearance']),
        'lens':normalize_lens(result['lens']),'sensor':normalize_sensor(result['sensor'])}


def _normalize_v2(value):
    from score_data_generator.contracts import canonical_json_bytes
    from .paper_material_policy import supports_show_through_material
    if supports_show_through_material(value):
        # These keys are absent even from the normalized internal form. Other
        # explicit inactive keys are checked at external request admission.
        appearance = value.get('appearance')
        if (any(key in value for key in ('recipe', 'background', 'feature_quality'))
                or type(appearance) is dict and (any(key in appearance for key in ('print', 'liquids'))
                    or any(appearance[key] is None for key in ('paper_base', 'paper_aging', 'show_through')
                        if key in appearance))):
            raise ValueError('PAPER_MATERIAL_SHOW_THROUGH_RAW_SCOPE')
    result=fields(value,{'policy_id':OPTICS_POLICY_V2,'appearance':None,'lens':None,'sensor':None,'recipe':None,'feature_quality':None,
        **{key:None for key in ('composition','background') if key in value}},'POLICY_V2')
    material={}
    if 'composition' in value:
        from .paper_material_policy import normalize_composition, normalize_background
        material['composition']=normalize_composition(value['composition'])
        if 'background' in value:
            material['background']=normalize_background(value['background'])
    elif 'background' in value or (type(result['appearance']) is dict and 'paper_base' in result['appearance']):
        raise ValueError('PAPER_MATERIAL_COMPOSITION_REQUIRED')
    normalize={'appearance':normalize_appearance,'lens':normalize_lens,'sensor':normalize_sensor}
    if result['recipe'] is None:
        output={key:normalizer(result[key]) for key,normalizer in normalize.items()}
    else:
        from .recipes import normalize_recipe,realize_recipe
        recipe=normalize_recipe(result['recipe'])
        output=realize_recipe(recipe)
        for key,normalizer in normalize.items():
            if key in value and canonical_json_bytes(normalizer(value[key]))!=canonical_json_bytes(output[key]):
                raise ValueError('OPTICS_RECIPE_REALIZATION_MISMATCH:'+key)
    illumination,sleeve=output['appearance']['illumination'],output['appearance']['sleeve']
    if material:
        from .paper_material_policy import validate_components
        validate_components(output['appearance'], output['lens'], output['sensor'], result['recipe'],
            version=material['composition']['policy_id'])
    if 'liquids' in output['appearance']:
        from .paper_material_policy import POLICY_V2, POLICY_V3, POLICY_RUNOFF, LIQUID_RUNOFF_POLICY
        composition_id = material.get('composition',{}).get('policy_id')
        if output['appearance']['liquids']['policy_id'] == LIQUID_RUNOFF_POLICY:
            if composition_id != POLICY_RUNOFF:
                raise ValueError('PAPER_MATERIAL_RUNOFF_COMPOSITION_REQUIRED')
        elif composition_id not in (POLICY_V2,POLICY_V3):
            raise ValueError('LIQUID_EPISODE_COMPOSITION_V2_REQUIRED')
    if output['appearance'].get('paper_aging',{}).get('policy_id')=='paper-edge-aging-v2' and not material:
        raise ValueError('PAPER_MATERIAL_DIVERSITY_REQUIRES_V3')
    if result['recipe'] is not None and recipe['policy_id']=='paper-material-diversity-recipes-v1' and material.get('composition',{}).get('policy_id')!='paper-material-composition-v3':
        raise ValueError('PAPER_MATERIAL_DIVERSITY_REQUIRES_V3')
    if output['appearance'].get('paper_aging') is not None and not material:
        if any(v is not None for k,v in output['appearance'].items() if k != 'paper_aging') \
                or output['lens'] is not None or output['sensor'] is not None or result['recipe'] is not None:
            raise ValueError('PAPER_AGING_UNSUPPORTED_OPTICS_COMBINATION')
    if output['appearance'].get('show_through') is not None:
        # The first source-paper proxy has no calibrated interaction with these
        # effects. Print transfer is permitted only before the backside field.
        if any(output['appearance'][name] is not None for name in ('droplets','illumination','sleeve')) \
                or output['lens'] is not None or output['sensor'] is not None or result['recipe'] is not None:
            raise ValueError('SHOW_THROUGH_UNSUPPORTED_OPTICS_COMBINATION')
    if illumination is not None and illumination.get('reflection_link')=='shared_ids':
        lights={} if sleeve is None else {light.get('light_id'):light for light in sleeve['lights']}
        for light in illumination['lights']:
            shared=lights.get(light['light_id'])
            if shared is None or canonical_json_bytes(shared['direction_world'])!=canonical_json_bytes(light['direction_world']):
                raise ValueError('OPTICS_SHARED_LIGHT_ID_DIRECTION_BINDING')
    extra={}
    if 'feature_quality' in value:
        from .feature_sensor_policy import normalize_feature_quality
        extra['feature_quality']=normalize_feature_quality(value['feature_quality'])
    return {'policy_id':OPTICS_POLICY_V2,**output,**({'recipe':recipe} if result['recipe'] is not None else {}),**extra,**material}
