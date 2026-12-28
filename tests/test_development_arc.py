"""Current evolving material, audible landmarks and playable time invariants."""
from fractions import Fraction

import pytest

from score_data_generator.notation import music_development, rule_sampling, tonal_grammar
from score_data_generator.notation.development_arc import earlier_source


@pytest.mark.parametrize('kind', ['recall','develop','relay'])
def test_whole_subject_has_an_intervening_section_and_a_real_duration_domain(kind):
    from score_data_generator.notation.strategy_materials import _sections, _fresh_material, _derived_material
    from score_data_generator.notation.music_complexity import for_difficulty
    target = for_difficulty('D3')
    sections = _sections(42,24,'auto',target,mode='free',independent=True,arc=kind)
    assert sections[-1].end_measure==24
    arrivals = [s for j,s in enumerate(sections) if s.reference is not None and s.reference+1<j
                and sections[s.reference].reference is None and s.transformation==(
                    'inversion' if kind=='develop' else 'identity')]
    assert arrivals
    s=arrivals[0]
    original=sections[s.reference]
    assert s.start_measure-original.start_measure>=4
    subject = _fresh_material(41, original, Fraction(1,4), 16, 'spare', mode='free',
                              independent=True, subject=True, max_atoms=8)
    ranks = [a.rank_offset for a in subject.atoms if a.rank_offset is not None]
    assert len(ranks)>=3 and sum(a!=b for a,b in zip(ranks,ranks[1:]))>=2
    copy = _derived_material(41, s, subject, Fraction(1,2), partial=False, minimum=Fraction(1,16))
    assert len(copy.origins)==1 and copy.origins[0].start_atom==0
    assert copy.origins[0].stop_atom==len(subject.atoms)
    assert [a.duration for a in copy.atoms] == [a.duration for a in subject.atoms]
    sign = -1 if kind=='develop' else 1
    assert [a.rank_offset for a in copy.atoms if a.rank_offset is not None]==[sign*n for n in ranks]


def test_ordinary_reference_only_needs_one_complete_distant_call():
    from types import SimpleNamespace
    from score_data_generator.notation.development_arc import first_distant_calls
    def section(bar, ref=None, op='identity'):
        return SimpleNamespace(start_measure=bar,reference=ref,transformation=op)
    assert not first_distant_calls([section(1), section(7), section(13)])
    assert not first_distant_calls([section(1), section(7,0), section(13,1)])
    assert not first_distant_calls([section(1), section(2), section(4,0)])
    parts = [section(1),section(4),section(9,0,'retrograde'),section(12,0,'inversion'),
             section(18,2),section(21,1,'inversion')]
    assert first_distant_calls(parts) == {0:2, 1:5}


def test_subject_motion_counts_full_paths_without_removing_ordinary_reiteration():
    from itertools import product
    from score_data_generator.notation.phrase_tones import rank_path
    domain = (-1, 0, 1)
    for size in (3, 5):
        slots = tuple(j + (j>=2) for j in range(size))
        paths = [(0, *tail) for tail in product(domain, repeat=size-1)]
        for subject in (False, True):
            expected = [p for p in paths if sum(a!=b for a,b in zip(p,p[1:])) >= (2 if subject else 1)]
            sample = rank_path(domain, slots, law='free', address=['subject',size], subject=subject)
            assert sample.total_mass == len(expected)
            assert (0, *(domain[j] for j in sample.path)) in expected
    with pytest.raises(ValueError,match='STRATEGY_CONTOUR_FRAME'):
        rank_path(domain, (0,1), law='free', address=['short'], subject=True)


def test_free_pair_mass_and_relay_anchor_are_separate_from_other_section_draws():
    from score_data_generator.notation.development_arc import reserve_links
    from score_data_generator.notation.rule_sampling import integer
    assert reserve_links('free',['test'],[24],None)=={}
    with pytest.raises(ValueError,match='DEVELOPMENT_LINK_DISTANCE'):
        reserve_links('free',['test'],[2,2],'recall')
    lengths=[4,5,9,3,3]
    pairs=[(a,b)for a in range(len(lengths)) for b in range(a+2,len(lengths))]
    for seed in (0,7,13,21):
        addr=['relay',seed]
        links=reserve_links('free',addr,lengths,'relay')
        i,j=pairs[integer([*addr,'span'],len(pairs))]
        assert links[i]==(None,'identity') and links[j]==(i,'identity')
        middle,=set(links)-{i,j}
        assert i<middle<j and links[middle]==(i,'inversion')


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
