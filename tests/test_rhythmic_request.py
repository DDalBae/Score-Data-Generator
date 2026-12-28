"""Public short-score routes preserve authority over groove and polyphony."""
import pytest

from score_data_generator.planning.automatic_music import compile_automatic_plan, resolve_request
from score_data_generator.planning.rule_request import build_request


@pytest.mark.parametrize('family,grade,meter', [
    ('two_voice_drum_kit','D3',[4,4]),
    ('two_voice_drum_kit','D4',[6,8]),
    ('sustained_piano','D4',[4,4]),
    ('sustained_piano','D5',[6,8]),
])
def test_shared_route_matches_rule_request_with_its_exact_law(family,grade,meter):
    value = dict(family=family, root_seed=26101601, body_measures=8, difficulty=grade,
                 beat_groups=[3,3] if meter==[6,8] else [1]*4)
    resolved = resolve_request(value)
    mode = resolved.request['families'][0]['music']['score_variation']['selection_mode']
    assert mode in ('free','context_weighted','mixed')
    original = build_request(family,grade,root_seed=value['root_seed'],meter=meter,
                             selection_mode=mode)
    assert resolved.request == original
    restyled = resolve_request(dict(value, meter=meter, primary_pages=2,
                                    presentation={'labels':'none'}, presentation_seed=9))
    assert restyled.request == original and restyled.primary_pages == 2
    assert restyled.presentation == {'labels':'none'} and restyled.presentation_seed == 9


@pytest.mark.parametrize('family,wire', [('sustained_piano','piano_grand_staff'),
                                          ('two_voice_drum_kit','drumset')])
def test_registered_short_document_uses_shared_presentation_and_source_reader(family,wire):
    from score_data_generator.composition.general import compose_general
    from score_data_generator.dataset.score_variation import validate_source
    from score_data_generator.mei.general import write_general_mei
    plan, receipt = compile_automatic_plan({'font_candidates':{'bravura':{'family':'Bravura'}}},
        dict(policy_id='shared-music-request', root_seed=26101601, family=family,
             difficulty='D4',meter=[4,4],presentation={'labels':'abbreviated'}))
    parent, = plan.parents
    page = parent['print_page_layout']
    assert parent['family']==wire and page['document_context']['candidates']
    assert page['part_label_display']['first_system']=='abbreviated'
    score, layout = compose_general(plan.request(parent))
    assert len(score.measures)==8 and score.score_id==parent['score_id']
    assert receipt['plan_id']==plan.plan_id and score.seed==parent['seed']
    source=score.as_mapping()
    validate_source(source)
    assert write_general_mei(score, layout)
    if wire=='drumset':
        assert len(score.voices)==2 and all('written_pitch' not in n
            for e in source['events'] for n in e['notes'])
    else:
        policy=source['polyphony']['policy']
        assert policy['min_fast_per_mille']==policy['min_overlap_per_mille']==750


@pytest.mark.parametrize('overrides', [
    dict(difficulty='D3'),dict(body_measures=16),dict(meter=[3,4]),
    dict(beat_groups=[3,3]),dict(instrument='viola'),dict(all_parts=True),
    dict(selection_mode='arbitrary'),dict(composition_strategy='line_first'),
    dict(primary_pages=2,budgets={'max_clean_pages':1}),
    dict(family='two_voice_drum_kit', primary_pages=4),
])
def test_no_unsupported_lock_falls_through(overrides):
    with pytest.raises(ValueError, match='RHYTHMIC_|PROCEDURAL_'):
        resolve_request(dict(family='sustained_piano',root_seed=26101601,meter=[4,4]) | overrides)
