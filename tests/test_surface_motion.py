from copy import deepcopy
from fractions import Fraction
from itertools import product

import pytest
from score_data_generator.notation.rule_sampling import FUNCTIONAL_POLICY
from score_data_generator.notation.tonal_grammar import melody_edge
from score_data_generator.notation.surface_motion import plan_motion
from score_data_generator.notation.voicing import pitch


def bridge():
    h=dict(harmony_ref='h1',harmony_id='h1',section_ref='s1',measure_index=1,
           function='tonic',degree=1,root_step='c',root_alter=0,
           recipe=dict(kind='chord',quality='major',degrees=[]))
    rows=[dict(structural=k==0,onset=Fraction(k,16),duration=Fraction(1,16),
               target=28,harmony=h,center=64) for k in range(3)]
    samples=dict(seed_index=0,candidate_index=0,body_measures=16,primary_pages=2,
        logical_family='grouped_piano',stream_offsets={'pitch':0},
        music_style='chromatic-instrumental-v1',harmony_mode='auto',
        variety=dict(development=True,phrase_form='evolving',selection_mode='free'))
    plan=dict(policy=dict(policy_id=FUNCTIONAL_POLICY,difficulty='D2',root_seed=12,sampling=samples),
        bars=[dict(voice_id='v',phrase_role='lead',activity='dense',measure_index=1,
                   development=dict(pulse_contour=[3],phrase_id='p'))])
    return plan,rows,[tuple(pitch(n,4,0) for n in 'ceg')]*3


def legal(rows,domains):
    return {p for p in product(*domains) if melody_edge(None,p[0],None,rows[0]) is not None
            and all(melody_edge(p[k], p[k+1],rows[k],rows[k+1])
            is not None for k in range(len(rows)-1))}


def test_dense_surface_has_motion_without_taking_any_legal_endpoint_pair_away():
    p,rows,d=bridge()
    before=legal(rows,d)
    assert plan_motion(rows,d,p,'v')
    after=legal(rows,d)
    assert after < before
    assert {(x,z) for x,y,z in before}=={(x,z) for x,y,z in after}
    assert all(x!=y or y!=z for x,y,z in after)


def test_disconnected_extremes_do_not_veto_the_middle_register():
    p, rows, _ = bridge()
    for row in rows[1:]:
        row['connected_span'] = 4
    d = tuple(pitch(n, octave, 0) for n, octave in
              (('e',4), ('a',4), ('c',5), ('e',5), ('a',5)))
    domains = (d,d,d[-2:])
    assert plan_motion(rows,domains,p,'v')
    viable = legal(rows,domains)
    assert viable and all(not (x==y==z) for x,y,z in viable)
    assert all(max(abs(x[0]-y[0]),abs(y[0]-z[0]))<=4 for x,y,z in viable)


def test_mandatory_later_unison_precludes_locally_possible_change():
    p, rows, d = bridge()
    rows.append(dict(rows[-1],onset=Fraction(3,16),material_step=0))
    rows[1]['connected_span'] = 4
    rows[2]['connected_span'] = 4
    isolated = pitch('b',5,0)
    domains = [v+(isolated,) for v in d]+[(isolated,)]
    assert plan_motion(rows,domains,p,'v') == []
    assert legal(rows,domains)=={(isolated,)*4}


@pytest.mark.parametrize('exception', ['none', 'static', 'short', 'wait', 'suspension', 'quote', 'blocked'])
def test_reply_departure_precedes_connection_and_respects_fixed_lanes(exception):
    from score_data_generator.notation.surface_motion import reserve_reply_motion
    p, rows, _ = bridge()
    p['bars'][0].update(phrase_role='counterline',activity='response')
    rows.extend([dict(rows[-1], onset=Fraction(k,16)) for k in range(3,6)])
    a,e=pitch('a',5,0), pitch('e',5,0)
    domains=[(a,)] + [(a,e)]*4 + [(a,)]
    if exception=='blocked':
        domains=[(a,)]*6
    elif exception=='wait':
        rows[2]['duration'] /= 2
    elif exception=='suspension':
        rows[2]['nonchord']='suspension'
    elif exception=='short':
        del rows[3:]
        del domains[3:]
    elif exception=='static':
        p['policy']['sampling']['variety']['repetition_windows']=[dict(
            voice_id='v',start_measure=1,end_measure=1)]
    elif exception=='quote':
        p['development']=dict(interactions=[dict(measure_index=1,donor='v')])
    reserve_reply_motion(rows,domains,p,'v')
    if exception!='none':
        assert all(not r.get('reply_departure') for r in rows)
        return
    assert sum(bool(r.get('reply_departure')) for r in rows)==1
    # The terminal roots and the octave remain pinned. Four semitones
    # isolate the upper root. Five admit a real turn to its fifth.
    assert not legal([dict(r,connected_span=4) for r in rows],domains)
    viable=legal([dict(r,connected_span=5) for r in rows],domains)
    assert viable and all(x[0]==x[-1]==a and e in x[1:-1] for x in viable)


@pytest.mark.parametrize('guard', ['held','fixed','silence','contour','rest','limited'])
def test_mandatory_tones_rests_and_explicit_repeat_windows_precede_surface(guard):
    p,rows,d=bridge()
    if guard=='held':
        rows[1]['nonchord']='suspension'
    elif guard=='limited':
        d=[(domain[0],) for domain in d]
    elif guard=='fixed':
        p['policy']['sampling']['variety']['repetition_windows']=[dict(
            voice_id='v',start_measure=1,end_measure=2)]
    elif guard=='contour':
        rows[2]['material_step']=4
    elif guard=='silence':
        p['bars'][0]['activity']='silence'
    else:
        rows[0]['duration']/=2
    frozen=deepcopy(rows)
    assert plan_motion(rows,d,p,'v')==[]
    assert rows==frozen


def test_register_gestures_keep_carried_tones_and_condition_on_the_suffix():
    p, rows, domains = bridge()
    p['bars'][0]['activity'] = 'release'
    for row in rows:
        row['inner_reference'] = 53
    gestures = set()
    for seed in range(12):
        p['policy']['root_seed'] = seed
        trial = rows.copy()
        assert not plan_motion(trial, domains, p, 'v')
        gestures.add(tuple('register_contact' in x for x in trial))
        assert legal(trial,domains)
        assert all(all(z[0] <= x.get('register_contact', 128)
                       for z,x in zip(path,trial,strict=True)) for path in legal(trial,domains))
    assert len(gestures) >= 2
    p, rows, _ = bridge()
    high, low = pitch('g',5,0), pitch('c',4,0)
    for row in rows:
        row['inner_reference'] = 53
    plan_motion(rows, [(low,high),(low,high),(high,)], p, 'v')
    assert all('register_contact' not in row for row in rows)


@pytest.mark.parametrize('law', ('free', 'mixed', 'context_weighted'))
def test_structural_dyad_direction_precedes_register_and_has_an_open_choice(law):
    p, rows, domains = bridge()
    rows = rows[:2]
    p['policy']['sampling']['variety']['selection_mode'] = law
    for row in rows:
        row.update(inner_reference=51, structural=True)
    directions = set()
    for seed in range(40):
        p['policy']['root_seed'] = seed
        trial = deepcopy(rows)
        events = plan_motion(trial, domains[:2], p, 'v')
        replay = deepcopy(rows)
        assert plan_motion(replay, domains[:2], p, 'v') == events and replay == trial
        paths = legal(trial, domains[:2])
        assert paths
        if events:
            sign = trial[1]['surface_direction']
            assert events == [dict(center=1, motion='rise' if sign == 1 else 'fall')]
            assert all(1 <= sign*(b[0]-a[0]) <= 7 for a,b in paths)
            directions.add(sign)
        else:
            directions.add(0)
    assert directions == {-1, 0, 1}


def test_articulated_phrase_keeps_pinned_resolution_and_does_not_bridge_a_rest():
    p, rows, domains = bridge()
    rows += [dict(rows[-1], onset=Fraction(3,16)), dict(rows[-1], onset=Fraction(5,16))]
    domains += [domains[0], (domains[0][0],)]
    rows[1]['structural'] = True
    rows[3]['connected_span'] = 4
    rows[4]['material_step'] = 0
    rows[4]['harmony'] = dict(rows[3]['harmony'], harmony_ref='h2')
    seen = set()
    for seed in range(16):
        p['policy']['root_seed'] = seed
        trial = deepcopy(rows)
        gestures = plan_motion(trial, domains, p, 'v')
        assert legal(trial, domains)
        assert all(m['center'] < 4 for m in gestures)
        seen.update(m['motion'] for m in gestures)
    assert {'rise', 'fall'} <= seen


@pytest.mark.parametrize('lock', ('fixed', 'contour', 'quotation', 'rest', 'held'))
def test_anchor_motion_protects_declarations_and_silence(lock):
    p, rows, domains = bridge()
    rows = rows[:2]
    if lock == 'rest':
        rows[0]['duration'] /= 2
    if lock == 'contour':
        rows[0]['material_step'] = 0
    if lock == 'fixed':
        p['policy']['sampling']['variety']['repetition_windows'] = [
            dict(voice_id='v', start_measure=1, end_measure=1)]
    if lock == 'quotation':
        p['development'] = dict(interactions=[dict(measure_index=1, responder='v')])
    if lock == 'held':
        rows[1]['nonchord'] = 'suspension'
    frozen = deepcopy(rows)
    for seed in range(10):
        p['policy']['root_seed'] = seed
        assert not plan_motion(rows, domains[:2], p, 'v')
        assert rows == frozen


@pytest.mark.parametrize('length, activity, ending', [
    (3, 'sparse', 'bass_anchor'), (2, 'sparse', 'bass_anchor'),
    (2, 'response', 'common_tone'), (2, 'dense', 'chord_member'),
])
def test_call_may_offer_a_real_interval_without_touching_locks_or_the_answer(length, activity, ending):
    base, src, domains = bridge()
    src, domains = src[:length], domains[:length]
    call = dict(donor='v', responder='a', mode='handoff', atom_lengths=[[1,16]]*length,
                measure_index=1, arrival_function=ending)
    base['bars'][0]['activity']=activity
    for seed in range(8):
        base['policy']['root_seed']=seed
        for changes in ({},dict(mode='ostinato'),dict(mode='held_answer'),
                        dict(contour_operation='statement'),dict(responder='v', donor='a'),
                        dict(answer_atoms=call['atom_lengths'])):
            plan = deepcopy(base)
            plan['development'] = dict(interactions=[dict(call, **changes)])
            trial = deepcopy(src)
            seen = plan_motion(trial, domains, plan, 'v')
            possible = legal(trial, domains)
            if changes:
                assert not seen and possible==legal(src,domains)
            else:
                assert seen and possible and all(len(set(p))>1 for p in possible)
                assert {s['motion'] for s in seen} <= {'rise', 'fall'}
                # A singleton has no fabricated leading note.
                only = [(d[0],) for d in domains]
                assert not plan_motion(deepcopy(src), only, plan, 'v')
        assert all('surface_direction' not in row for row in src)


def test_quiet_inner_reply_can_complete_a_triad_only_during_its_actual_window():
    from score_data_generator.notation.tonal_grammar import _support_lines
    plan,_,_ = bridge()
    plan['policy']['sampling']['logical_family'] = 'string_quartet'
    plan['meter'] = [6,8]
    plan['bars'] = [dict(measure_index=8,voice_id=v,phrase_role='sparse_line',activity='release',
                        development=dict(pulse_contour=[1,1],entry_plan=entry))
                    for v,entry in [('ii',['wait_pair','material']),('va',['material','cover'])]]
    events = [dict(measure_index=8,onset=[3*j,8],duration=[3,8],event_id=str(j)) for j in (0,1)]
    assert _support_lines(plan, [('ii','support'),('va','support')],events)=={('ii','0'),('va','1')}
