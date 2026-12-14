"""Finite source-derived print partitions, independent of native/producer state."""
from dataclasses import dataclass, replace
from xml.etree import ElementTree as ET
from score_data_generator.contracts import canonical_sha256
from .layout_candidates import musical_projection

POLICY = 'bounded-page-fit-v1'
REASONS = frozenset({'TEXT_LANES_PAGE_CAPACITY', 'HARD_ENGRAVING_COLLISION',
    'HARD_TEXT_ENGRAVING_COLLISION', 'PAGE_LAYOUT_DEBT', 'DOCUMENT_TECHNIQUE_ENVELOPE_CLEARANCE'})


from score_data_generator.notation.page_fit_policy import FitPolicy, music_tokens, verify_music_mei


def selected(engraving):
    return (engraving.layout is not None and engraving.layout.page_layout is not None
        and (engraving.layout.page_layout.fit_policy is not None or engraving.layout.page_layout.document_context is not None))


def require_scope(score, policy, pages=1, *, document=False):
    expected_measures = policy.document_context.measure_count if document and policy.document_context else 8
    if pages != 1 or len(score.measures) != expected_measures or policy.profile != 'standard' or (policy.length_mode != 'fixed') or (policy.page_format != 'A4_portrait'):
        raise ValueError('PAGE_FIT_SINGLE_A4_EIGHT_BARS')
    value = score.as_mapping()
    meters = {(s['meter_count'], s['meter_unit']) for s in value['state_timeline']}
    piano = score.family == 'piano_grand_staff' and len(score.parts) == 1 and (len(score.staves) == 2) and (len(score.voices) in (3, 4))
    projection = value.get('view_projection')
    instruments = [p.get('instrument_id') for p in value['parts']]
    trio = score.family == 'ensemble_score_bounded' and (instruments == ['flute', 'clarinet_bb', 'cello'] or (projection is not None and len(instruments) == 1 and (instruments[0] in ('flute', 'clarinet_bb', 'cello'))))
    rudiment = score.family in ('percussion_single_line', 'drumset') and value.get('percussion_grace_plan', {}).get('policy_id') == 'unpitched-grace-plan-v1'
    guitar = score.family == 'ensemble_score_bounded' and instruments == ['guitar'] and bool(value.get('tablature', {}).get('techniques')) and all((t['policy_id'] == 'same-string-legato-v2' for t in value['tablature']['techniques']))
    from score_data_generator.notation.measure_repeats import selected_v2, selected_v3
    repeat_document = document and score.family in ('lead_sheet', 'drumset') and (len(score.parts) == len(score.staves) == len(score.voices) == 1) and selected_v2(value.get('measure_repeats', {}).get('policy'))
    repeat_document = repeat_document or (document and score.family == 'drumset' and (len(score.parts) == len(score.staves) == 1) and (len(score.voices) == 2) and selected_v3(value.get('measure_repeats', {}).get('policy')))
    from score_data_generator.notation.metric_rhythm import selected as metric_selected
    from score_data_generator.notation.meter_timeline import GROUPED_METERS
    metric_document = document and metric_selected(value) and (piano or trio) and (meters <= set(GROUPED_METERS))
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
    beat_document = document and beat_v2(value.get('beat_repeats', {}).get('policy')) and (trio or (score.family == 'lead_sheet' and len(score.parts) == len(score.staves) == len(score.voices) == 1)) and (meters <= {(2, 4), (3, 4), (4, 4), (6, 8)})
    ensemble_document = document and value.get('ensemble_context') is not None
    if ensemble_document:
        from score_data_generator.dataset.ensemble_context import validate_source
        validate_source(value)
    from score_data_generator.notation.rule_sampling import selected as rule_selected, long_selected, validate_length
    rule_document = document and (policy.document_context.policy_id == 'bounded-document-context-v3' or (score.family == 'drumset' and policy.document_context.policy_id == 'bounded-document-context-v1')) and rule_selected(value.get('score_variation')) and (len(score.measures) == 8 or long_selected(value.get('score_variation'))) and (meters <= {(4, 4), (6, 8)})
    if rule_document:
        validate_length(value['score_variation'], len(score.measures))
        from score_data_generator.dataset.score_variation import validate_source
        validate_source(value)
    strategy_document = document and value.get('composition_strategy') is not None
    from score_data_generator.notation.rhythm_section import band_document_source
    band = document and band_document_source(value) and meters <= {(4, 4), (6, 8)}
    if band:
        from score_data_generator.dataset.rhythm_section import validate_rhythm_section
        validate_rhythm_section(value)
    if strategy_document:
        from score_data_generator.dataset.composition_strategy import validate_source
        validate_source(value)
    if not (band or piano and meters <= {(3, 4), (4, 4), (6, 8)} or (trio and meters <= {(4, 4), (6, 8)}) or ((rudiment or guitar) and meters == {(4, 4)}) or (repeat_document and meters <= {(4, 4), (6, 8)}) or metric_document or beat_document or (ensemble_document and meters <= {(4, 4), (6, 8)}) or rule_document or (strategy_document and (meters == {(4, 4)} or value['composition_strategy']['selection']['policy_id'] in ('instrumental-section-strategy-v1',)))):
        raise ValueError('PAGE_FIT_SOURCE_SCOPE')
    from score_data_generator.notation.part_silence import selection
    if projection is not None and any((t['kind'] != 'measure' or len(t['source_measure_numbers']) != 1 for t in projection['printed_tokens'])) and (not (document and trio and (selection(value) is not None))):
        raise ValueError('PAGE_FIT_UNCOMPRESSED_SOURCE_REQUIRED')


def derive_candidates(score, policy, pages=1):
    if policy.document_context is not None:
        from .document_context import derive_candidates as document_candidates
        return document_candidates(score, policy, pages)
    from .notation_packing import measure_pressures, balanced_token_lines
    policy.validate();require_scope(score,policy,pages)
    if policy.fit_policy is None:raise ValueError('PAGE_FIT_SELECTION_REQUIRED')
    numbers=tuple(m.number for m in score.measures);tokens=tuple((n,) for n in numbers)
    pressure=measure_pressures(score)
    digest=canonical_sha256(musical_projection(score));rows=[];seen={};dedup=[]
    for index,(count,packing) in enumerate(policy.fit_policy.candidates,1):
        lines=(tuple(numbers[len(numbers)*i//count:len(numbers)*(i+1)//count] for i in range(count))
            if packing=='even' else tuple(balanced_token_lines(tokens,pressure,count)))
        if tuple(n for line in lines for n in line)!=numbers or any(not 1<=len(line)<=6 for line in lines):
            raise ValueError('PAGE_FIT_PARTITION_MEMBERSHIP')
        identity=f'fit_{index:02d}'
        if lines in seen:
            dedup.append({'declaration_index':index,'duplicate_of':seen[lines]});continue
        seen[lines]=identity
        rows.append({'candidate_id':identity,'systems':count,'packing':packing,
            'measure_numbers':[list(line) for line in lines],'music_sha256':digest})
    return {'policy_id':POLICY,'music_sha256':digest,'candidates':rows,'deduplicated':dedup}


def apply_candidate(score, original, candidate):
    from .layout import SystemLayout
    allowed=derive_candidates(score,original.layout.page_layout,original.page_count)['candidates']
    if candidate not in allowed or canonical_sha256(candidate) not in {canonical_sha256(c) for c in allowed}:
        raise ValueError('PAGE_FIT_UNDECLARED_CANDIDATE')
    suffix='_'+score.view_projection.view_id if score.view_projection else ''
    result=replace(original, systems=tuple(SystemLayout(f'sys_{score.score_id}{suffix}_{i:03d}',i,candidate.get('page_numbers',[1]*candidate['systems'])[i-1],tuple(ns))
        for i,ns in enumerate(candidate['measure_numbers'],1)))
    result.validate(score)
    return result




def verify_selection(evidence, score, engraving):
    from score_data_generator.mei.general import write_general_mei
    if not selected(engraving) or engraving.font_id!='bravura':raise ValueError('PAGE_FIT_FONT_OR_SELECTION')
    plan=derive_candidates(score,engraving.layout.page_layout,engraving.page_count)
    if (type(evidence) is not dict or set(evidence)!={'plan','selected_candidate_id','attempts','mei_music_tokens_sha256'}
            or canonical_sha256(evidence['plan'])!=canonical_sha256(plan)):
        raise ValueError('PAGE_FIT_PLAN_BINDING')
    attempts=evidence['attempts'];candidates=plan['candidates']
    if type(attempts) is not list or not 1<=len(attempts)<=len(candidates):raise ValueError('PAGE_FIT_ATTEMPT_PREFIX')
    for i,row in enumerate(attempts):
        last=i==len(attempts)-1;c=candidates[i]
        if (type(row) is not dict or set(row)!={'candidate_id','candidate_sha256','status','reason_code'}
                or row['candidate_id']!=c['candidate_id'] or row['candidate_sha256']!=canonical_sha256(c)
                or row['status']!=('SELECTED' if last else 'REJECTED')
                or (row['reason_code']!='PASSED' if last else row['reason_code'] not in REASONS)):
            raise ValueError('PAGE_FIT_ATTEMPT_PREFIX')
    candidate=candidates[len(attempts)-1]
    if evidence['selected_candidate_id']!=candidate['candidate_id'] or [list(s.measure_numbers) for s in engraving.systems]!=candidate['measure_numbers']:
        raise ValueError('PAGE_FIT_SELECTED_PARTITION')
    if [s.page_number for s in engraving.systems] != candidate.get('page_numbers',[1]*candidate['systems']):
        raise ValueError('PAGE_FIT_SELECTED_PAGE_PARTITION')
    first=apply_candidate(score,engraving,candidates[0])
    digest=verify_music_mei(write_general_mei(score,first),write_general_mei(score,engraving))
    if evidence['mei_music_tokens_sha256']!=digest:raise ValueError('PAGE_FIT_MEI_MUSIC_BINDING')
    return candidate
