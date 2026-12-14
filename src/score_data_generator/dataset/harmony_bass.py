"""Portable independent per-recipe bass authority and actual spelling replay."""
from dataclasses import dataclass
from .contract import require, canonical_digest
from score_data_generator.notation.harmony_bass import (
    POLICY, V2_POLICY, SUPPORTED_POLICIES, normalize_policy, selection_rows)


@dataclass(frozen=True, slots=True)
class _ValidatedNonmemberBassTarget:
    """Operation-local authority reconstructed from the complete actual plan."""
    harmony_sha256: str
    selected_step: str
    selected_alter: int


def validated_nonmember_target(authority, harmony):
    if authority is None or authority['policy']['policy_id'] != V2_POLICY:
        return None
    target = authority['nonmember_targets'].get(harmony['harmony_id'])
    if target is not None:
        require(type(target) is _ValidatedNonmemberBassTarget
            and target.harmony_sha256 == canonical_digest(harmony),
            'HARMONY_BASS_NONMEMBER_AUTHORITY_BINDING')
    return target


def validate_nonmember_target(harmony, target):
    require(type(target) is _ValidatedNonmemberBassTarget
        and target.harmony_sha256 == canonical_digest(harmony)
        and (harmony['bass_step'], harmony['bass_alter']) ==
            (target.selected_step, target.selected_alter),
        'HARMONY_BASS_NONMEMBER_AUTHORITY_BINDING')

def validate_bass_plan(source):
    composition=source.get('composition')
    require(composition is None or type(composition) is dict,'HARMONY_BASS_COMPOSITION_TYPE')
    stages=(composition or {}).get('resolved_music',{}).get('stages',())
    require(type(stages) in (list,tuple) and all(type(r) is dict for r in stages),
        'HARMONY_BASS_STAGE_TYPE')
    traces=[r for r in stages if r.get('stage_id')=='harmony_bass'
        or r.get('algorithm') in SUPPORTED_POLICIES or 'bass_targets' in r.get('produces',())]
    require(('harmony_bass' in source)==bool(traces),'HARMONY_BASS_SOURCE_STAGE_PRESENCE')
    if 'harmony_bass' not in source:return None
    plan=source['harmony_bass']
    require(type(plan) is dict and set(plan)=={'policy','selections'},'HARMONY_BASS_PLAN_FIELDS')
    harmony_policy=source.get('structured_harmony',{}).get('policy')
    require(type(harmony_policy) is dict,'HARMONY_BASS_STRUCTURED_AUTHORITY_REQUIRED')
    policy=normalize_policy(plan['policy'],harmony_policy)
    v2 = policy['policy_id'] == V2_POLICY
    voiced = 'voicing' in source
    if voiced:
        from score_data_generator.notation.voicing import normalize_policy as normalize_voicing
        require(type(source['voicing']) is dict and 'policy' in source['voicing'],
            'HARMONY_BASS_VOICING_AUTHORITY')
        normalize_voicing(source['voicing']['policy'], harmony_policy)
    require(policy==plan['policy'],'HARMONY_BASS_POLICY_CANONICAL')
    require(source.get('family')=='piano_grand_staff'
        and source.get('composition',{}).get('policy_id')=='composable-music-v1'
        and source.get('grammar_plan',{}).get('policy',{}).get('continuity',{}).get('register_radius')==12
        and source.get('polyphony',{}).get('policy',{}).get('policy_id') in ({
            'piano-accompaniment-patterns-v1','grouped-piano-accompaniment-v1',
            'grouped-piano-accompaniment-v2'} if voiced else {
            'piano-accompaniment-patterns-v1','grouped-piano-accompaniment-v1'}),
        'HARMONY_BASS_SOURCE_COMPONENT_SCOPE')
    require(traces==[{'stage_id':'harmony_bass','algorithm':policy['policy_id'],
        'owner':'composition.planned_grammar','requires':['harmony_intervals'],
        'produces':['bass_targets']}],'HARMONY_BASS_EXACT_STAGE')
    for stage in stages:
        if stage.get('stage_id') in ({'continuity','hand_allocation','events','voicing'}
                if voiced else {'continuity','hand_allocation','events'}):
            require('bass_targets' in stage['requires'],'HARMONY_BASS_STAGE_DEPENDENCY')
    harmonies=source.get('harmonies')
    require(type(harmonies) is list and harmonies
        and source['structured_harmony'].get('harmony_ids')==[h['harmony_id'] for h in harmonies],
        'HARMONY_BASS_ACTUAL_HARMONY_MEMBERSHIP')
    expected=selection_rows(policy,harmonies,harmony_policy)
    require(type(plan['selections']) is list and len(plan['selections'])==len(expected),
        'HARMONY_BASS_SELECTION_MEMBERSHIP')
    nonmember_targets = {}
    for index,(actual,row,harmony) in enumerate(zip(plan['selections'],expected,harmonies)):
        require(type(actual) is dict and set(actual)==set(row)
            and type(actual['recipe_index']) is int and type(actual['selected_alter']) is int
            and (v2 or actual['degree'] is None or type(actual['degree']) is int)
            and actual==row,'HARMONY_BASS_RECIPE_INDEX_OR_SPELLING')
        if v2:
            from score_data_generator.notation.harmony_bass import normalize_selection
            require(actual['selection'] == normalize_selection(actual['selection']),
                'HARMONY_BASS_RECIPE_INDEX_OR_SPELLING')
        recipe=harmony_policy['symbols'][index%len(policy['selections'] if v2 else policy['degrees'])]
        require({'kind':harmony['harmony_kind'],'quality':harmony['quality'],
            'degrees':harmony['degrees']}==recipe,'HARMONY_BASS_ACTUAL_RECIPE')
        target = expected_bass(harmony, policy, index) if v2 else (
            (None,0) if row['degree'] in (None,1) else (row['selected_step'],row['selected_alter']))
        require((harmony['bass_step'],harmony['bass_alter'])==target,
            'HARMONY_BASS_ACTUAL_TARGET_SPELLING')
        if v2 and row['selection'] is not None and row['selection']['kind'] == 'nonmember_interval':
            nonmember_targets[harmony['harmony_id']] = _ValidatedNonmemberBassTarget(
                canonical_digest(harmony), row['selected_step'], row['selected_alter'])
    return {'policy':policy,'selections':expected, **({'nonmember_targets': nonmember_targets} if v2 else {})}

def expected_bass(harmony,policy,index):
    if policy['policy_id'] == V2_POLICY:
        from score_data_generator.notation.harmony_bass import selection_at, target_for_selection
        recipe = {'kind': harmony['harmony_kind'], 'quality': harmony['quality'], 'degrees': harmony['degrees']}
        return target_for_selection(harmony['root_step'], harmony['root_alter'], recipe,
            harmony['semantic_policy'], selection_at(policy, index))
    from score_data_generator.notation.harmony_bass import spelled_degree
    degree=policy['degrees'][index%len(policy['degrees'])]
    recipe={'kind':harmony['harmony_kind'],'quality':harmony['quality'],'degrees':harmony['degrees']}
    step,alter=spelled_degree(harmony['root_step'],harmony['root_alter'],recipe,
        harmony['semantic_policy'],degree)
    return (None,0) if degree in (None,1) else (step,alter)
