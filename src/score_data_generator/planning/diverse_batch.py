"""Addressed optional batches of existing public GenerationRequests.

No composition or native imports. A selected slot compiles to an ordinary
FactoryPlan and therefore keeps existing run/resume/capture/publication owners.
"""
from copy import deepcopy
from dataclasses import dataclass
import re
from score_data_generator.contracts import canonical_sha256, canonical_json_bytes
from score_data_generator.notation.variation_streams import POLICY, V2_POLICY, AXES, KINDS, forms_for, hashed, stream
from score_data_generator.notation.difficulty import GRADES, POLICY as DIFFICULTY, V2_POLICY as DIFFICULTY_V2

SCHEMA = 'omr_music_batch_request_v1'
PLAN_SCHEMA = 'omr_music_batch_plan_v1'


def _integer(x, lo, hi):
    if type(x) is not int or not lo <= x <= hi: raise ValueError('MUSIC_BATCH_INTEGER')
    return x


def normalize(raw):
    fields = {'schema_version','policy_id','root_seed','count','mode','cells','templates','max_candidates_per_slot','duplicate_policy','stream_offsets'}
    if type(raw) is not dict or set(raw) != fields or raw['schema_version'] != SCHEMA or raw['policy_id'] not in (POLICY, V2_POLICY):
        raise ValueError('MUSIC_BATCH_REQUEST_SCHEMA')
    _integer(raw['root_seed'], 0, 2**63-1); _integer(raw['count'], 1, 1_000_000)
    _integer(raw['max_candidates_per_slot'], 1, 4)
    if raw['mode'] not in ('coverage_balanced','weighted_random') or raw['duplicate_policy'] not in ('keep','reject_exact'):
        raise ValueError('MUSIC_BATCH_MODE_OR_DUPLICATE_POLICY')
    offsets = raw['stream_offsets']
    if type(offsets) is not dict or set(offsets) - set(AXES): raise ValueError('MUSIC_BATCH_STREAM_OFFSETS')
    for v in offsets.values(): _integer(v, 0, 2**63-1)
    templates = raw['templates']; cells = raw['cells']
    if type(templates) is not dict or not 1 <= len(templates) <= 128 or type(cells) is not list or not 1 <= len(cells) <= 128:
        raise ValueError('MUSIC_BATCH_TEMPLATES_OR_CELLS')
    from score_data_generator.notation.score_variation import kind_for
    for key, template in templates.items():
        if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,63}', key) or type(template) is not dict:
            raise ValueError('MUSIC_BATCH_TEMPLATE_ID')
        if len(template.get('families', [])) != 1 or template['families'][0].get('count') != 1:
            raise ValueError('MUSIC_BATCH_SINGLE_SOURCE_TEMPLATE')
        music = template['families'][0].get('music', {})
        if 'score_variation' in music: raise ValueError('MUSIC_BATCH_DUPLICATE_VARIATION_AUTHORITY')
        kind_for(template['families'][0]['family'], music.get('polyphony'))
    keys=set(); total=0; mass='quota' if raw['mode']=='coverage_balanced' else 'weight'
    for cell in cells:
        if type(cell) is not dict or set(cell) != {'cell_id','kind','difficulty','templates','forms',mass}:
            raise ValueError('MUSIC_BATCH_CELL_AUTHORITY')
        key=cell['cell_id']
        if type(key) is not str or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,63}',key) or key.casefold() in keys:
            raise ValueError('MUSIC_BATCH_CELL_ID')
        keys.add(key.casefold()); total += _integer(cell[mass],1,1_000_000)
        if cell['kind'] not in KINDS or cell['difficulty'] not in GRADES or cell['kind']=='sustained' and cell['difficulty'] not in ('D4','D5'):
            raise ValueError('MUSIC_BATCH_FAMILY_DIFFICULTY_SCOPE')
        if type(cell['templates']) is not list or not cell['templates'] or len(set(cell['templates'])) != len(cell['templates']):
            raise ValueError('MUSIC_BATCH_CELL_TEMPLATES')
        if type(cell['forms']) is not list or not cell['forms'] or len(set(cell['forms'])) != len(cell['forms']) or set(cell['forms'])-set(forms_for(raw['policy_id'],cell['kind'])):
            raise ValueError('MUSIC_BATCH_ALLOWED_FORMS')
        for key in cell['templates']:
            if key not in templates: raise ValueError('MUSIC_BATCH_TEMPLATE_REFERENCE')
            r=templates[key]['families'][0]; m=r['music']
            if kind_for(r['family'],m.get('polyphony'))!=cell['kind']: raise ValueError('MUSIC_BATCH_TEMPLATE_FAMILY')
            allowed=(8,) if cell['kind'] in ('kit','sustained') else (8,16,24)
            from score_data_generator.notation.metric_rhythm import pickup_selected
            pickup = pickup_selected(m)
            if (pickup and (raw['policy_id'] != V2_POLICY or cell['kind'] not in ('grouped','wind'))
                    or len(m.get('measure_counts',[]))!=1 or m['measure_counts'][0]-int(pickup) not in allowed or len(m.get('meters',[]))!=1 or m['meters'][0] not in ([4,4],[6,8])):
                raise ValueError('MUSIC_BATCH_TEMPLATE_METRIC_SCOPE')
    if raw['mode']=='coverage_balanced' and total!=raw['count']: raise ValueError('MUSIC_BATCH_QUOTA_COUNT')
    value=deepcopy(raw);value['stream_offsets']={axis:offsets.get(axis,0) for axis in AXES}
    if len(canonical_json_bytes(value))>16*1024**2: raise ValueError('MUSIC_BATCH_METADATA_BUDGET')
    return value


def slots(request):
    """O(cell count) memory, stable requested slot denominator including rejects."""
    c=normalize(request);cells=c['cells'];ordinals={r['cell_id']:0 for r in cells}
    total=sum(r.get('weight',0) for r in cells)
    cursor=0
    for slot in range(c['count']):
        if c['mode']=='coverage_balanced':
            while ordinals[cells[cursor]['cell_id']]>=cells[cursor]['quota']:cursor+=1
            cell=cells[cursor]
        else:
            rank=hashed([c['policy_id'],c['root_seed'],'cell',slot])%total
            for cell in cells:
                rank-=cell['weight']
                if rank<0:break
        ordinal=ordinals[cell['cell_id']];ordinals[cell['cell_id']]+=1
        yield {'slot':slot,'ordinal':ordinal,'cell_id':cell['cell_id'],'kind':cell['kind'],'difficulty':cell['difficulty']}


def candidate_request(request, slot, candidate=0):
    c=normalize(request);_integer(candidate,0,c['max_candidates_per_slot']-1)
    # Callers cannot forge a slot/family or change weighted selection on resume.
    _integer(slot.get('slot'),0,c['count']-1)
    expected=next(row for row in slots(c) if row['slot']==slot['slot'])
    if slot!=expected:raise ValueError('MUSIC_BATCH_SLOT_BINDING')
    cell=next(r for r in c['cells'] if r['cell_id']==slot['cell_id'])
    pick=hashed([c['policy_id'],c['root_seed'],slot['kind'],slot['ordinal'],candidate,'template'])
    raw=deepcopy(c['templates'][cell['templates'][pick%len(cell['templates'])]])
    address={'policy_id':c['policy_id'],'root_seed':c['root_seed'],'slot':slot['slot'],'ordinal':slot['ordinal'],
        'candidate':candidate,'kind':slot['kind'],'form':cell['forms'][hashed([c['policy_id'],c['root_seed'],slot['kind'],slot['ordinal'],candidate,'form'])%len(cell['forms'])],
        'offsets':c['stream_offsets']}
    address['form']=cell['forms'][stream(address,'structure','form')%len(cell['forms'])]
    raw['root_seed']=stream(address,'harmony')
    music=raw['families'][0]['music']
    music['score_variation']={'policy_id':DIFFICULTY_V2 if c['policy_id']==V2_POLICY else DIFFICULTY,'difficulty':slot['difficulty'],
        'variation_seed':stream(address,'motive')%65536,'register_seed':stream(address,'register')%65536,'batch':address}
    if c['policy_id'] == V2_POLICY:
        form_owner = slot['kind'] in ('grouped','wind')
        music['score_variation'].update(form={'kind':address['form'],'body_lengths':None} if form_owner else None,
            register_style='balanced', bass_style='developed' if form_owner else 'preserve')
    return raw


@dataclass(frozen=True)
class MusicBatchPlan:
    request: dict
    resource_binding: dict

    @property
    def plan_id(self):return 'music-batch-sha256-'+canonical_sha256({'request':self.request,'resource_binding':self.resource_binding})
    def as_mapping(self):return {'schema_version':PLAN_SCHEMA,'plan_id':self.plan_id,'request':deepcopy(self.request),'resource_binding':deepcopy(self.resource_binding)}
    @classmethod
    def compile(cls,binding,raw):return cls(normalize(raw),deepcopy(binding))
    @classmethod
    def from_mapping(cls,value):
        if type(value) is not dict or set(value)!={'schema_version','plan_id','request','resource_binding'} or value['schema_version']!=PLAN_SCHEMA:
            raise ValueError('MUSIC_BATCH_PLAN_SCHEMA')
        result=cls.compile(value['resource_binding'],value['request'])
        if result.as_mapping()!=value:raise ValueError('MUSIC_BATCH_PLAN_BINDING')
        return result
    def slot_plan(self,slot,candidate=0):
        from .generation_plan import compile_generation_plan
        return compile_generation_plan(self.resource_binding,candidate_request(self.request,slot,candidate))
    def explain(self):
        return {'status':'SUPPORTED_PENDING_SOURCE_AND_NATIVE_VALIDATION','policy_id':self.request['policy_id'],'plan_id':self.plan_id,
            'mode':self.request['mode'],'requested_slots':self.request['count'],'cells':deepcopy(self.request['cells']),
            'candidate_cap_per_slot':self.request['max_candidates_per_slot'],'native_calls':0,
            'sampling_claim':'quota conditioned, not iid' if self.request['mode']=='coverage_balanced' else 'weighted requested distribution; rejection changes accepted distribution',
            'native_execution':'selected slot FactoryPlan uses existing run/resume; batch survey is explicitly source-only'}


def representative_slots(survey_result, cell_ids):
    """Finite, pre-native selection from actual content, with stable ties.

    Prefer the mandatory feature inventory, then a medoid within its cell;
    select farther content from earlier representatives on equal medoid cost.
    Distances are diagnostic L1 counts, never a new rejection threshold.
    """
    from fractions import Fraction
    if survey_result.get('status')!='SOURCE_SURVEY_COMPLETE':raise ValueError('MUSIC_BATCH_SURVEY_INCOMPLETE')
    rows=survey_result['selected'];chosen=[];trace=[]
    def vector(row):
        v=row['observations']['diversity']['fingerprints']['distance_vector']
        return [v[k] for k in ('events','fresh_leaves','rests','duration_kinds','tuplets')]+[len(v['chord_cardinalities'])]
    def distance(a,b):return sum((Fraction(abs(x-y),1+max(x,y)) for x,y in zip(vector(a),vector(b))),Fraction())
    for cell in cell_ids:
        candidates=[r for r in rows if r['slot']['cell_id']==cell]
        if not candidates:raise ValueError('MUSIC_BATCH_REPRESENTATIVE_CELL_EMPTY')
        ranked=[]
        for row in candidates:
            central=sum((distance(row,other) for other in candidates),Fraction())
            separation=min((distance(row,old) for old in chosen),default=Fraction())
            ranked.append(((-row['observations']['difficulty']['feature_family_count'],central,-separation,row['slot']['slot']),row))
        key,row=min(ranked,key=lambda item:item[0]);chosen.append(row)
        trace.append({'cell_id':cell,'slot':row['slot']['slot'],'candidate':row['candidate'],
            'feature_families':-key[0],'medoid_cost':str(key[1]),'prior_separation':str(-key[2]),
            'distance_definition':'sum(abs(a-b)/(1+max(a,b))) over event/fresh/rest/duration/tuplet/cardinality counts',
            'ties':'lowest stable slot','selection_before_native':True})
    return chosen,trace
