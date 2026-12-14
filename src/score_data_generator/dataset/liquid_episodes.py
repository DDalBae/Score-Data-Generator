"""Portable episode joins and decoded evidence validation, without producers."""
import math
import re

from .contract import canonical_digest, require
from score_data_generator.materials.episode_plan import plan_episodes
from score_data_generator.materials.episode_policy import ROLES
from score_data_generator.materials.episode_field import arithmetic, receipt_schema


def validate_receipt(component, selected, source, surface):
    require(type(component) is dict and set(component)=={'schema_version','plan','source_raster_size','roles',
        'source_field_sha256','observations','arithmetic','visible_ink','fluid_calibration'},'LIQUID_RECEIPT_SCHEMA')
    require(component['schema_version']==receipt_schema(selected)
        and canonical_digest(component['plan'])==canonical_digest(plan_episodes(selected,surface))
        and component['source_raster_size']==source and component['roles']==ROLES,
        'LIQUID_RECEIPT_ACTUAL_PLAN_BINDING')
    require(component['arithmetic']==arithmetic(selected)
        and component['visible_ink']==component['fluid_calibration']=='NOT_COMPUTED','LIQUID_RECEIPT_ARITHMETIC_SCOPE')
    def hashes(value,roles):
        require(type(value) is dict and set(value)==set(roles) and all(type(x) is str and re.fullmatch('[a-f0-9]{64}',x) for x in value.values()),'LIQUID_RECEIPT_HASHES')
    hashes(component['source_field_sha256'],ROLES)
    obs=component['observations'];w,h=source;total=w*h
    require(type(obs) is dict and set(obs)=={'instances','union_support_pixels','union_reference_mm2','union_fraction',
        'threshold','comparison','area_frame'} and type(obs['instances']) is list
        and len(obs['instances'])==len(component['plan']['instances'])
        and obs['threshold']==1/255 and obs['comparison']=='>'
        and obs['area_frame']=='REFERENCE_MATERIAL_MM2_NOT_DEFORMED_SURFACE_AREA','LIQUID_OBSERVATION_SCHEMA')
    def count(n):
        require(type(n) is int and 0<=n<=total,'LIQUID_OBSERVATION_COUNT')
    count(obs['union_support_pixels'])
    require(obs['union_fraction']==obs['union_support_pixels']/total
        and obs['union_reference_mm2']==obs['union_support_pixels']*(surface.width_mm*surface.height_mm/total),'LIQUID_OBSERVATION_AREA')
    for actual,planned in zip(obs['instances'],component['plan']['instances']):
        require(type(actual) is dict and set(actual)=={'instance_id','support_pixels','pigment_pixels','bounds_px',
            'touches_paper_boundary','maximum_pigment_amount','support_reference_mm2','support_fraction','bounds_mm','field_sha256'}
            and actual['instance_id']==planned['instance_id'],'LIQUID_INSTANCE_OBSERVATION_SCHEMA')
        for key in ('support_pixels','pigment_pixels'):count(actual[key])
        maximum=actual['maximum_pigment_amount']
        require(type(maximum) in (int,float) and 0<=maximum<=1 and math.isfinite(maximum)
            and type(actual['touches_paper_boundary']) is bool,'LIQUID_INSTANCE_OBSERVATION_BOUND')
        require(actual['support_fraction']==actual['support_pixels']/total
            and actual['support_reference_mm2']==actual['support_pixels']*(surface.width_mm*surface.height_mm/total),'LIQUID_INSTANCE_AREA')
        box=actual['bounds_px']
        if not actual['support_pixels']:
            require(box is None and actual['bounds_mm'] is None,'LIQUID_INSTANCE_EMPTY_BOUNDS')
        else:
            require(type(box) is list and len(box)==4 and all(type(v) is int for v in box)
                and 0<=box[0]<box[2]<=w and 0<=box[1]<box[3]<=h,'LIQUID_INSTANCE_BOUNDS')
            require(actual['bounds_mm']==[box[0]*surface.width_mm/w,box[1]*surface.height_mm/h,
                box[2]*surface.width_mm/w,box[3]*surface.height_mm/h],'LIQUID_INSTANCE_MM_BOUNDS')
        hashes(actual['field_sha256'],('support','pigment','drying_shore'))
    counts=[r['support_pixels'] for r in obs['instances']]
    require(max(counts,default=0)<=obs['union_support_pixels']<=sum(counts),'LIQUID_UNION_NOT_SUM')
