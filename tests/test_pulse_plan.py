"""Selected phrase contracts. No renderer, worker, Data or example bank."""
from fractions import Fraction as F
from itertools import product

import pytest

from score_data_generator.notation.metric_rhythm import normalize
from score_data_generator.notation.meter_timeline import metric_context
from score_data_generator.notation.pulse_plan import legal_counts, metric_intents, _line
from score_data_generator.notation.rule_sampling import _sampled_packet, AXES
from score_data_generator.dataset.phrase_flow import entry_audit


def test_quiet_receiver_owns_its_pace_after_a_material_reference():
    from score_data_generator.notation.pulse_plan import _response_pace
    bar = dict(activity='release',phrase_role='held_inner')
    material = [1,4,3,2]
    assert _response_pace(bar,'support',material) == [1,2,2,1]
    bar.update(activity='response',phrase_role='counterline')
    assert _response_pace(bar,'melody',material)==[1,3,2,2]
    bar.update(phrase_role='lead')
    assert _response_pace(bar,'melody',material)==material==[1,4,3,2]


@pytest.mark.parametrize('duration', [F(1,4),F(3,8),F(1,2),F(3,4),F(1)])
def test_displaced_chord_stays_a_single_carrier_with_all_rolled_attacks(duration):
    from score_data_generator.notation.phrase_figures import _entry_delays, partitions
    for name in ('sustained_chords','voiced_arpeggio'):
        values = _entry_delays(duration,name)
        assert all(partitions(x,8,1) and partitions(duration-x,8,1) for x in values)
        if name == 'voiced_arpeggio':
            assert all(duration-x >= F(3,8) for x in values)
        if duration >= F(3,4):
            assert len(values)>=2


@pytest.mark.parametrize('beat', [F(1,4),F(3,8)])
def test_directed_bass_has_clocks_crossing_the_beat_with_a_distinct_last_attack(beat):
    from score_data_generator.notation.pulse_plan import crossing_clocks
    clocks = crossing_clocks(beat,8)
    eligible = [c for c in clocks if F(2+c[-1][1],2*c[-1][0]) < beat]
    assert eligible
    for clock in eligible:
        elapsed = F()
        for base,dot in clock:
            assert elapsed!=beat
            elapsed+=F(2+dot,2*base)
        assert elapsed==2*beat


@pytest.mark.parametrize('sounding',[2,3])
def test_triplet_beam_covers_only_the_pitched_prefix(sounding):
    from score_data_generator.dataset.metric_rhythm import validate_windows
    def wire(f):
        return dict(numerator=f.numerator,denominator=f.denominator)
    policy = dict(policy_id='composable-metric-rhythm-v1',variation_seed=0,
        windows=[dict(voice_id='v',measure_index=1,onset=[0,1],span=[1,4],
            kind='flat',pattern='last_rest' if sounding==2 else 'notes',ratio=[3,2])])
    events = [dict(event_id=str(j),measure_index=1,voice_id='v',semantic_staff_id='s',
        onset=wire(F(j,12)),duration=wire(F(1,12)),kind='note' if j<sounding else 'rest',
        notes=[dict(note_id=str(j),sounding_midi=63+j)] if j<sounding else [],
        beam_group_id='b' if j<sounding else None,tuplet_group_id='t',
        notated_duration=dict(base=8,dots=0,tuplet_ratio=[3,2])) for j in range(3)]
    ratio = dict(kind='tuplet',voice_id='v',staff_id='s',relation_id='t',
        event_ids=['0','1','2'],ratio=[3,2])
    beam = dict(kind='beam',voice_id='v',staff_id='s',relation_id='b',
        event_ids=ratio['event_ids'][:sounding],beam_levels=[1]*sounding,
        value=None,note_ids=[],breaks=[])
    source = dict(events=events,voices=[dict(voice_id='v')],relations=[ratio,beam],
        grammar_plan=dict(policy=dict(metric_rhythm=policy)),score_variation=dict(policy=selection()))
    assert set(validate_windows(source)) == set(ratio['event_ids'])
    beam['event_ids'] = list(reversed(beam['event_ids']))
    with pytest.raises(ValueError,match='METRIC_WINDOW_BEAM_PARTITION'):
        validate_windows(source)
    source['relations'] = [ratio]
    for e in events:
        e['beam_group_id'] = None
    with pytest.raises(ValueError,match='METRIC_WINDOW_BEAM_PARTITION'):
        validate_windows(source)


def selection(grade='D3', mode='free',seed=104):
    return dict(policy_id='rule-sampled-varied-tonal-music-v4',root_seed=seed,difficulty=grade,
        sampling=dict(logical_family='wind_string_trio', music_style='tonal-instrumental-v1',
            harmony_mode='auto', body_measures=8, primary_pages=2, candidate_index=0,
            stream_offsets=dict.fromkeys(AXES,0),seed_index=0,
            variety=dict(development=True,phrase_form='evolving',selection_mode=mode)))


@pytest.mark.parametrize('span', [F(1,8),F(1,4),F(3,8)])
def test_counts_exhaustive_binary_and_dotted(span):
    durations = [F(k,base*2) for base in (4,8,16) for k in (2,3) if F(k,base*2)<=span]
    expected = {n for n in range(1,7)
                if any(sum(p)==span for p in product(durations,repeat=n))}
    assert expected == set(legal_counts(span,16))
    assert legal_counts(F(1,7),16) == ()
    for n in expected:
        row = dict(voice_id='lead',reference_section='one',measure_index=2,activity='response',pulse_count=n)
        for factor in (F(1,2),F(1),F(2)):
            values, rests, _ = _sampled_packet(selection(),row,span/factor,1,role='melody',
                min_atoms=1,force_attacks=False,material_scale=factor)
            assert len(values)==n and 0 not in rests
            assert sum((F(2**(dots+1)-1,2**dots)/base*factor for base,dots,_ in values))==span


@pytest.mark.parametrize('beat,top', [(F(1,4),4), (F(3,8),6)])
def test_balanced_phrase_keeps_full_support_and_orders_its_internal_pulses(beat,top):
    from score_data_generator.notation.pulse_plan import _phrase_resolution, _project_contour
    from score_data_generator.notation.rule_sampling import observe_choices
    phrase = {'phrase_id':'p'}
    rows = [dict(activity='sparse',phrase_role='held_inner')]
    path = list(range(1,top+1))
    policy = selection('D2')
    votes = []
    with observe_choices(votes.append):
        n = _phrase_resolution(policy,phrase,rows,[beat],'support')
    assert votes[0]['law'] == 'free'
    assert votes[0]['candidates'] == votes[0]['supported'] == top//2+1
    assert votes[0]['effective_milli'] == 1000*(top//2+1)
    assert n == top//2 + votes[0]['picked']
    policy['sampling']['stream_offsets']['expression'] += 2
    assert n == _phrase_resolution(policy,phrase,rows,[beat],'support')
    for width in range(top//2,top+1):
        scaled = _project_contour(path,top,width)
        assert scaled == sorted(scaled)
        assert [n > 1 for n in scaled] == [n > 1 for n in path]
        assert set(scaled) == set(range(1,width+1))
        assert _project_contour(path[::-1],top,width) == scaled[::-1]
        assert all(x in legal_counts(beat,16) for x in scaled)
    assert _project_contour(path,top,top) == path == list(range(1,top+1))


def test_compound_bass_contraction_preserves_an_articulated_call():
    from score_data_generator.notation.pulse_plan import _project_contour
    assert _project_contour([2,2,2,1,2,1,2,2],6,3) == [2,2,2,1,2,1,2,2]
    assert _project_contour([1,2,3,4,5,6],6,3) == [1,2,2,3,3,3]


def test_balanced_phrase_weights_are_linked_to_role_and_activity():
    from score_data_generator.notation.pulse_plan import _phrase_resolution
    from score_data_generator.notation.rule_sampling import observe_choices
    policy = selection('D2',mode='context_weighted')
    rows = [dict(activity='response',phrase_role='lead')]
    votes = []
    with observe_choices(votes.append):
        _phrase_resolution(policy,{'phrase_id':'a'},rows,[F(3,8)],'melody')
        rows[0].update(activity='sparse',phrase_role='held_inner')
        _phrase_resolution(policy,{'phrase_id':'a'},rows,[F(3,8)],'melody')
    a,b = votes
    assert a['token'] != b['token']
    assert a['law'] == b['law'] == 'context_weighted'
    assert 1000 < b['effective_milli'] < a['effective_milli'] < 4000
    assert a['supported'] == b['supported'] == 4


def test_atom_intent_cannot_drop_a_resolution_or_invent_a_clipped_atom():
    row = dict(voice_id='support',reference_section='one',measure_index=2,activity='release',pulse_count=1)
    values,rests,_=_sampled_packet(selection(),row,F(1,4),0,role='support',min_atoms=3,force_attacks=True)
    assert len(values)>=3 and not rests
    values,_,_=_sampled_packet(selection(),dict(row,pulse_count=6),F(1,8),1,
        role='support',min_atoms=1,force_attacks=False)
    assert len(values)<=2
    with pytest.raises(ValueError,match='obligatory_metric_pulse'):
        _sampled_packet(selection(),row,F(1,8),0,role='support',min_atoms=3,force_attacks=True)


def test_phrase_contour_does_not_reset_at_bar_lines_or_follow_print_choices():
    policy = selection()
    beats = [F(3,8)]*2
    phrase = dict(phrase_id='test')
    rows = [dict(activity='response') for _ in range(4)]
    line = _line(policy,phrase,rows,beats,'melody')
    assert len(line)==8 and all(1<=n<=6 for n in line)
    assert len(set(zip(line[::2],line[1::2])))>1
    policy['sampling']['stream_offsets']['expression']+=1
    assert line == _line(policy,phrase,rows,beats,'melody')


def test_group_slur_is_not_a_whole_bar_lock_or_tuplet_overlap():
    metrics=metric_context({'policy_id':'bar-meter-timeline-v2','changes':[]},(6,8),(3,3),8)
    policy=dict(policy_id='composable-metric-rhythm-v1',variation_seed=0,context='rule-sampled-music-v2',
        windows=[dict(voice_id='v',measure_index=2,onset=[0,1],span=[1,4],kind='flat',pattern='notes',ratio=[3,2])],
        slurs=[dict(voice_id='v',measure_index=2,group=1)])
    assert normalize(policy,metrics=metrics)==policy
    for g in [0,2,True,-1]:
        with pytest.raises(ValueError,match='SLUR'):
            normalize(dict(policy,slurs=[dict(voice_id='v',measure_index=2,group=g)]),metrics=metrics)


def test_optional_metric_intent_is_addressed_and_respects_claims():
    rows = [dict(voice_id='v',measure_index=m,activity='dense',
        development=dict(phrase_id='a' if m<5 else 'b',pulse_contour=[2,4],
            entry_plan=['wait_pair','material'])) for m in range(1,9)]
    plan=dict(meter=[6,8],measure_count=8,bars=rows,theory=dict(intervals=[],cadences=[]))
    variations=set()
    for seed in range(12):
        plan['policy']=selection('D4',seed=seed)
        windows,slurs=metric_intents(plan,'v','support',lambda v,m:m!=4,16)
        variations.add((len(windows),len(slurs)))
        assert all(w['measure_index']!=4 and F(*w['onset'])>=F(3,8) for w in windows)
        assert all(r['measure_index']!=4 and r['group']==1 for r in slurs)
    assert len(variations)>=3


def test_connected_beats_reject_a_rearticulation():
    def event(t,length):
        def value(x):return dict(numerator=x.numerator,denominator=x.denominator)
        return dict(voice_id='v',measure_index=2,onset=value(t),duration=value(length),notes=[1])
    row=dict(voice_id='v',measure_index=2,development=dict(entry_plan=['span_head','span_tail']))
    source=dict(grammar_plan=dict(policy={}),score_variation=dict(meter=[6,8],bars=[row]),
                events=[event(0,F(3,4))])
    assert entry_audit(source)==dict(span_head=1,span_tail=1)
    source['events']=[event(0,F(3,8)),event(F(3,8),F(3,8))]
    with pytest.raises(ValueError,match='SPAN_HEAD'):
        entry_audit(source)


def test_joined_clock_is_a_typed_part_of_the_musical_decision():
    from score_data_generator.core.music_development import DevelopmentBar
    from score_data_generator.contracts.typed_wire import _wire_value
    from score_data_generator.core.wire import json_value
    x = dict(material_section='s',material_voice='v',material_measure=1,
             material_activity='response',rhythm_transform='identity',
             pulse_join=[[8,0],[4,0],[8,0]],entry_plan=['span_head','span_tail'])
    assert json_value(_wire_value(DevelopmentBar,x,'bar'))==x
    with pytest.raises(ValueError,match='INVALID_PRIMITIVE_TYPE'):
        _wire_value(DevelopmentBar,dict(x,pulse_join=[[4,False],[4,0]]),'bar')


def test_sounding_across_two_pulses_never_swallows_a_change_or_rest():
    from score_data_generator.notation.pulse_plan import crossing_clocks, linked_packet
    def value(x):
        return dict(numerator=x.numerator,denominator=x.denominator)
    for pulse in (F(1,4),F(3,8)):
        clocks = crossing_clocks(pulse,8)
        assert len(clocks)>1
        for clock in clocks:
            d = dict(entry_plan=['span_head','span_tail'],pulse_join=list(map(list,clock)))
            notes,rests,beam = linked_packet(d,pulse*2)
            assert not rests and not beam
            t = F()
            events = []
            for b,dots,_ in notes:
                length=F(2+dots,2*b)
                assert t!=pulse
                events.append(dict(voice_id='v',measure_index=2,onset=value(t),
                                   duration=value(length),notes=[1]))
                t+=length
            assert t==pulse*2
            harmony=dict(measure_index=2,onset=[0,1],duration=list(t.as_integer_ratio()))
            row=dict(voice_id='v',measure_index=2,development=d)
            score=dict(grammar_plan=dict(policy={}),events=events,score_variation=dict(
                meter=[6,8] if pulse==F(3,8) else [2,4],bars=[row],theory=dict(intervals=[harmony])))
            assert entry_audit(score)==dict(pulse_join=1)
            events[-1]['notes']=[]
            with pytest.raises(ValueError,match='JOIN_TIME'):
                entry_audit(score)
            events[-1]['notes']=[1]
            harmony['duration']=list(pulse.as_integer_ratio())
            with pytest.raises(ValueError,match='JOIN_HARMONY'):
                entry_audit(score)


def test_crossing_melody_on_cadence_has_one_clock_and_no_hidden_rests_or_marks():
    from score_data_generator.dataset.music_development import _validate_phrase_packets
    def wire(x):
        return dict(numerator=x.numerator, denominator=x.denominator)
    b=dict(voice_id='v',measure_index=2,activity='response',development=dict(
        material_voice='v', material_section='s', material_measure=2, material_activity='dense',
        duration_factor=[1,1],material_phrase_id='p', entry_plan=['span_head','span_tail'],
        pulse_join=[[4,0],[2,0]],pulse_contour=[1,1]))
    metric=dict(windows=[],slurs=[])
    events=[dict(voice_id='v',measure_index=2,onset=wire(at),duration=wire(t),notes=[1])
            for at,t in [(F(),F(1,4)),(F(1,4),F(1,2))]]
    source=dict(events=events, grammar_plan=dict(policy=dict(metric_rhythm=metric)),
        state_timeline=[dict(staff_id='s',measure_index=1,onset=wire(F()),beat_groups=[3,3],meter_unit=8)],
        voices=[dict(voice_id='v',semantic_staff_id='s',role='melody')],
        score_variation=dict(meter=[6,8],bars=[b],policy=selection(),
            theory=dict(intervals=[dict(measure_index=2,onset=[0,1],duration=[3,4],harmony_ref='h')],
                cadences=[dict(kind='HC',from_harmony='h',to_harmony='end')]),sections=[]))
    rows={('v',2):b}
    _validate_phrase_packets(source,rows)
    events[-1]['notes']=[]
    with pytest.raises(ValueError,match='JOIN_TIME'):
        _validate_phrase_packets(source,rows)
    events[-1]['notes']=[1]
    metric['slurs'].append(dict(voice_id='v',measure_index=2,group=0))
    with pytest.raises(ValueError,match='JOIN_PROTECTED'):
        _validate_phrase_packets(source,rows)
