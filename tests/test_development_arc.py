"""Current evolving material, audible landmarks and playable time invariants."""
from fractions import Fraction

import pytest

from score_data_generator.notation import music_development, rule_sampling, tonal_grammar
from score_data_generator.notation.development_arc import earlier_source


def request(seed, law):
    return dict(policy_id=rule_sampling.FUNCTIONAL_POLICY,root_seed=seed,difficulty='D3',
        sampling=dict(logical_family='string_quartet',harmony_mode='auto',body_measures=24,
            primary_pages=3,seed_index=0,candidate_index=0,music_style='tonal-instrumental-v1',
            stream_offsets=dict.fromkeys(rule_sampling.AXES,0),
            variety=dict(development=True,selection_mode=law,phrase_form='evolving',
                         accompaniment='auto',repetition_windows=[])))


def test_reference_masses_and_invalid_future_dependencies():
    from score_data_generator.notation.rule_sampling import integer
    for seed in range(24):
        addr=['choice',seed]
        assert earlier_source('free',addr,[2,4,3,8],[None,0,1],
                              can_start=True)==(None,0,1,2)[integer(addr,4)]
    with pytest.raises(ValueError,match='DEVELOPMENT_EARLIER_SOURCE'):
        earlier_source('free',['x'],[2,4,3],[None,1],can_start=False)


@pytest.mark.parametrize('mode',['free','mixed','context_weighted'])
def test_long_form_develops_a_prior_answer_and_uses_distinct_real_progressions(mode):
    cases=set()
    destinations=set()
    for seed in range(16):
        policy=request(seed,mode)
        spans, purposes=music_development.sections(policy,24)
        voices=[('high','melody'),('inner','support'),('low','bass')]
        plan=music_development.intent(policy,spans,voices,partition=(spans,purposes))
        form=dict(motives={'m1':[0,1,3,2],'m2':[0,-2,2,4]},
                  sections=[dict(s,voices=[]) for s in spans])
        realized=music_development.develop_form(form,plan)
        seen={}
        for i,p in enumerate(plan['sections']):
            if p['reference']:
                donor=seen[p['reference']]
                if donor['reference']:cases.add('chain')
                if p['reference']!=spans[i-1]['section_id']:cases.add('distance')
            material=realized['motives']['develop_'+p['section_id']]
            if p['operations'] and p['operations'][-1]['kind']=='sequence':
                step=p['operations'][-1]['value']
                assert step and len(material)==6 and material[3:]==[a+step for a in material[:3]]
                cases.add('sequence')
            if p['purpose']=='return':
                assert material==form['motives']['m1']
            seen[p['section_id']]=p
        theory=tonal_grammar.functional_plan(policy,spans,24,(4,4),voices,development=plan)
        intervals={h['harmony_ref']:h['degree'] for h in theory['intervals']}
        by_ref = {s['section_id']: p for s,p in zip(spans,purposes,strict=True)}
        assert theory['cadences'][-1]['section_ref']==spans[-1]['section_id']
        for c in theory['cadences']:
            p = by_ref[c['section_ref']]
            if p=='response':
                destinations.add((intervals[c['from_harmony']],intervals[c['to_harmony']]))
    assert cases=={'chain','distance','sequence'}
    assert len(destinations)>=2


def test_short_close_does_not_draw_an_unreachable_plagal_after_a_dominant():
    goals=tonal_grammar._reachable_goals('closure',True,2,5,tonal_grammar.TRANSITIONS)
    assert set(goals)=={((5,1),)} and set(goals[((5,1),)])=={'PAC','IAC'}
    for seed in range(8):
        goal,motion=tonal_grammar._destination(request(seed,'free'),'free','tail',
            'closure',True,goals,[],[])
        assert goal in ('PAC','IAC') and motion==(5,1)


@pytest.mark.parametrize('base,dots',[(4,0),(4,1)])
def test_one_silent_group_one_rest_with_identical_duration(base,dots):
    count=4 if dots==0 else 6
    values=((16,0,None),)*count
    assert music_development._spell_silences(values,tuple(range(count)))==(((base,dots,None),),(0,))
    # At a weak subdivision, two short rests cannot mask the next pulse.
    assert music_development._spell_silences(values,(1,2))==(values,(1,2))
    result,rests=music_development._spell_silences(values,(2,3))
    assert rests==(2,) and result[2]==(8,0,None)
    assert sum(Fraction(1,d) for d,_,_ in result)==Fraction(count,16)


def test_silent_runs_cannot_introduce_finer_values_than_the_grade():
    values=((16,0,None),)*3+((16,1,None),)
    indices=(0,1,2,3)
    assert music_development._spell_silences(values,indices,limit=16)==(values,indices)
    assert music_development._spell_silences(values,indices,limit=32)==(
        ((4,0,None),(32,0,None)),(0,1))
