"""Current public normalization, conditional targets and optional headers."""
from copy import deepcopy

import pytest

from score_data_generator.planning.automatic_music import resolve_request, select_presentation
from score_data_generator.planning.music_explain import explain_request


def request(**changes):
    return dict(root_seed=26103162, family='wind_string_trio',
        composition_strategy='line_first', body_measures=8, primary_pages=2,
        difficulty='D3', meter=[4,4], beat_groups=[1,1,1,1], concert_fifths=0,
        phrase_form='binary', expression=False, meter_timeline=None, tuplet='none',
        quarter_bpm=96, tempo_word='Moderato', tempo_change='none', presentation=False) | changes


@pytest.mark.parametrize('explicit', [False, True])
def test_explain_uses_current_public_resolver(explicit):
    raw=request(**({'policy_id':'shared-music-request'} if explicit else {}))
    before=deepcopy(raw)
    result=explain_request(raw)
    instrument, = [s for s in result['parents'][0]['selections'] if s['component'] == 'instrumentation']
    assert [h['stage_id'] for h in instrument['handlers']] == ['composition_strategy']
    assert instrument['dependencies'][0]['owner'] == 'notation.composition_strategy'
    assert 'instrument_resources' in instrument['dependencies'][0]['produces']
    assert result['automatic_selection']['request'] == resolve_request(raw).request
    assert result['native_invocations'] == 0 and result['product_qualification'] == 'NOT_RUN'
    assert raw == before


@pytest.mark.parametrize('bad', [{'policy_id':'unknown'}, {'root_seed':False},
    {'policy_id':None}, {'family':'unregistered'}, {'surprise':True}])
def test_explain_rejects_through_current_fields(bad):
    result=explain_request(bad)
    assert result['status']=='REJECTED' and result['native_invocations']==0


@pytest.mark.parametrize('grade,category', [('D1','simple'),('D2','simple'),('D3','balanced'),('D4','rich'),('D5','rich')])
def test_explicit_difficulty_is_locked_before_events(grade,category):
    value=request(difficulty=grade)
    resolved=resolve_request(value)
    music=resolved.request['families'][0]['music']
    assert music['composition_strategy']['difficulty']==grade
    target=next(row for row in resolved.choices if row['field']=='complexity_target')
    assert target['selected']==category and target['origin']=='explicit_difficulty'
    assert music['meters']==[[4,4]] and music['composition_strategy']['form']=='binary'


def test_conditional_choice_reproduces_and_presentation_cannot_redraw_music():
    value=request(); value.pop('difficulty')
    a=resolve_request(value)
    b=resolve_request(value | {'presentation':{'labels':'none'},'presentation_seed':11})
    assert a.request==b.request==resolve_request(value).request
    target=next(row for row in a.choices if row['field']=='complexity_target')
    assert target['origin']=='weighted_auto' and target['weights']=={'simple':30,'balanced':50,'rich':20}


@pytest.mark.parametrize('literal_auto', [False, True])
def test_functional_receipt_distinguishes_auto_from_delegated_inputs(literal_auto):
    raw = dict(policy_id='shared-music-request', family='grouped_piano',
        root_seed=15, composition_strategy='functional', development_scope='shared')
    if literal_auto:
        raw.update(body_measures='auto', difficulty='auto', meter='auto', primary_pages='auto')
    before = deepcopy(raw)
    resolved = resolve_request(raw)
    body = next(r for r in resolved.choices if r['field']=='body_measures'
        and r.get('scope')=='public_request')
    assert body['origin']=='auto' and body['selected']==32
    assert body['domain']==[8,12,16,20,24,28,32]
    assert body['address']==['shared-music-request',15,'structure','body_measures']
    assert body['original']==('auto' if literal_auto else 'OMITTED')
    for field in ('body_measures', 'difficulty', 'meter'):
        row = next(r for r in resolved.choices if r['field']==field
            and r.get('scope')=='functional_delegate')
        assert row['origin']=='resolved_upstream' and row['upstream_origin']=='auto'
    pages = [r for r in resolved.choices if r['field']=='primary_pages']
    assert [(r['scope'],r['origin'],r['selected']) for r in pages]==[
        ('public_request','derived',4),('functional_internal_plan','derived',4)]
    assert raw==before


def test_functional_receipt_preserves_explicit_locks_and_document_target():
    raw = dict(policy_id='shared-music-request', family='grouped_piano',
        root_seed=15, composition_strategy='functional',
        body_measures=16, primary_pages=1, difficulty='D2', meter=[4,4])
    before = deepcopy(raw)
    resolved = resolve_request(raw)
    for field in ('body_measures','difficulty','meter'):
        row = next(r for r in resolved.choices if r['field']==field
            and r.get('scope')=='functional_delegate')
        assert row['origin']=='explicit' and row['selected']==raw[field]
        assert row['original']==raw[field]
    pages = [r for r in resolved.choices if r['field']=='primary_pages']
    assert [(r['scope'],r['origin'],r['selected']) for r in pages]==[
        ('public_request','explicit',1),('functional_internal_plan','derived',2)]
    assert resolved.primary_pages==1 and raw==before


def test_functional_receipt_annotation_cannot_change_generation_bytes(monkeypatch):
    import json
    from score_data_generator.planning import strategy_request
    raw = dict(policy_id='shared-music-request', family='grouped_piano',
        root_seed=15, composition_strategy='functional', development_scope='shared')
    annotated = resolve_request(raw)
    monkeypatch.setattr(strategy_request, '_functional_receipts',
        lambda choices, original, upstream: choices)
    unannotated = resolve_request(raw)
    canonical = lambda value: json.dumps(value,sort_keys=True,separators=(',',':'),
        ensure_ascii=False,allow_nan=False).encode()
    assert canonical(annotated.request)==canonical(unannotated.request)
    assert (annotated.presentation,annotated.presentation_seed,annotated.primary_pages,
        annotated.policy_id)==(unannotated.presentation,unannotated.presentation_seed,
        unannotated.primary_pages,unannotated.policy_id)
    assert annotated.choices!=unannotated.choices


@pytest.mark.parametrize('instruments,indices,name,short', [
    (('cello','cello','violin','viola'),(1,2),'Violoncello','Vc.'),
    (('violin','violin','viola','cello'),(1,2),'Violin','Vln.'),
    (('violin','cello','violin','viola'),(1,3),'Violin','Vln.'),
])
def test_functional_quartet_labels_follow_actual_instruments(instruments,indices,name,short):
    parts = [dict(part_id=f'part_{i:03d}',instrument_id=instrument,role=role)
        for i,(instrument,role) in enumerate(zip(instruments,
            ('melody','support','support','bass'),strict=True),1)]
    raw = dict(policy_id='shared-music-request',family='string_quartet',
        root_seed=3498571430578314045,composition_strategy='functional',
        parts=parts,body_measures=8,primary_pages=1,difficulty='D3',meter=[4,4])
    before = deepcopy(raw)
    music = resolve_request(raw).request['families'][0]['music']
    assert music['instrumentation']['parts']==parts
    assert music['page_layout']['part_labels']==dict(policy_id='same-instrument-part-labels-v1',
        parts=[dict(part_id=f'part_{index:03d}',ordinal=ordinal,
            label=name+' '+roman,abbreviation=short+' '+roman)
            for ordinal,(index,roman) in enumerate(zip(indices,('I','II'),strict=True),1)])
    assert raw==before


@pytest.fixture
def ensemble_score():
    from score_data_generator.composition.general import compose_general
    return compose_general(dict(family='chamber_score', seed=17, score_id='header_test',
        input_plan_id='header_input', split='train', page_count=1))[0]


@pytest.mark.parametrize('name,kind', [('P0','full'),('P1','none'),('P5','abbreviated')])
def test_ensemble_sampler_allows_each_optional_header(ensemble_score,name,kind):
    from score_data_generator.notation.document_presentation import sample_presentation
    before=ensemble_score.as_mapping()
    receipt=sample_presentation(ensemble_score,3,profile_names=[name])
    assert receipt['concrete_page_components']['part_label_display']['first_system']==kind
    assert not receipt['music_rng_consumed'] and ensemble_score.as_mapping()==before


def test_explicit_hidden_header_preserves_source_identity(ensemble_score):
    before=ensemble_score.as_mapping()
    hidden,_=select_presentation(ensemble_score,{'labels':'none'},12)
    full,_=select_presentation(ensemble_score,{'labels':'full'},12)
    assert hidden['part_label_display']['first_system']=='none'
    assert full['part_label_display']['first_system']=='full'
    assert ensemble_score.as_mapping()==before


@pytest.mark.parametrize('field', ['labels', 'tempo'])
@pytest.mark.parametrize('value', [0, 0.0, True, [], 1])
def test_presentation_does_not_coerce_false_like_values(ensemble_score,field,value):
    with pytest.raises(ValueError,match='SELECTION'):
        select_presentation(ensemble_score,{field:value},12)


@pytest.mark.parametrize('field', ['surprise','lyrics'])
def test_direct_composition_rejects_unknown_outer_fields(field):
    from score_data_generator.composition.general import compose_general
    with pytest.raises(ValueError,match='COMPOSITION_REQUEST_FIELDS'):
        compose_general(dict(family='chamber_score',seed=17,score_id='invalid',
            input_plan_id='invalid',split='train',page_count=1,**{field:None}))
