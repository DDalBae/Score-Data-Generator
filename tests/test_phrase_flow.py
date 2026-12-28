from fractions import Fraction as F
import pytest

from score_data_generator.dataset.phrase_flow import observe
from score_data_generator.notation.phrase_flow import entry_packet, sustained


@pytest.mark.parametrize('span,delay,mode', [
    (F(1,4), F(1,8), 'wait_eighth'), (F(1,4), F(1,16), 'wait_sixteenth'),
    (F(3,8), F(1,8), 'wait_eighth')])
def test_exact_response_time(span, delay, mode):
    entries = ['material',mode]
    assert entry_packet(entries,0,span) is None
    atoms,rests,beam = entry_packet(entries,1,span)
    assert rests == (0,) and not beam
    assert [F(2**(d+1)-1,b*2**d) for b,d,_ in atoms] == [delay, span-delay]


def test_support_held_as_one_event():
    plan = dict(development={},bars=[dict(voice_id='i',measure_index=2,development={'entry_plan':['sustain']})])
    assert sustained(plan, 'i', 2) and not sustained(plan, 'i', 3)
    assert entry_packet(['sustain'],0,F(3,4)) == (((2,1,None),),(),False)
    with pytest.raises(ValueError, match='SUSTAIN_PARTITION'):
        entry_packet(['sustain'],0,F(5,8))


def test_inner_piano_entry_is_local_to_harmony_interval():
    from score_data_generator.notation.phrase_texture import inner_cells
    plan=dict(policy=dict(policy_id='rule-sampled-varied-tonal-music-v4',difficulty='D2'),
              meter=[4,4],bars=[dict(voice_id='vi',phrase_role='counterline',activity='response',
                   development=dict(entry_plan=['material','material','material','wait_eighth']),
                   measure_index=3)])
    # A changed harmony takes its own group. A repeated group-zero lookup
    # would silently ignore this entry.
    assert inner_cells(plan,'vi',3,F(1,4),start=F(3,4)) == ((8,0,True),(8,0,False))


def test_delayed_attack_or_structurally_required_slur():
    from score_data_generator.dataset.phrase_flow import entry_audit
    def quarter(n):
        return dict(numerator=n,denominator=8)
    def atom(a,attack):
        return dict(measure_index=1,voice_id='s',onset=quarter(a),duration=quarter(1),
                    notes=[{}] if attack else [])
    data=dict(score_variation=dict(meter=[6,8],bars=[
        dict(measure_index=1,voice_id='s',development=dict(entry_plan=['material','wait_eighth']))]),
        grammar_plan=dict(policy=dict(metric_rhythm={})),events=[atom(3,False),atom(4,True)])
    data['events'][1]['duration']=quarter(2)
    assert entry_audit(data)=={'wait_eighth':1}
    data['events'][0]['notes']=[{}]
    with pytest.raises(ValueError,match='ENTRY_ACTUAL'):
        entry_audit(data)
    data['grammar_plan']['policy']['metric_rhythm']['slurs']=[dict(measure_index=1,voice_id='s')]
    assert entry_audit(data)=={'continuous_for_slur':1}


@pytest.mark.parametrize('quiet', ['held_inner', 'sparse_line'])
def test_short_triad_reserves_two_degrees_at_the_correct_group(quiet):
    from score_data_generator.notation.phrase_flow import _cover_short_group
    rows = {v: dict(phrase_role=role, activity='sparse', development={})
            for v, role in [('second', quiet), ('viola', 'lead')]}
    triads = [dict(onset=[0, 1]), dict(onset=[3, 8])]
    groups = (F(3, 8), F(3, 8))
    _cover_short_group(rows, list(rows), triads, {0}, groups)
    assert rows['viola']['development'].pop('entry_plan') == ['cover', 'material']
    assert rows['second']['development'] == {}
    # Two genuinely mobile lines can cover a plain chord together.
    rows['second']['phrase_role'] = 'counterline'
    _cover_short_group(rows, list(rows), triads, {0, 1}, groups)
    assert all(not b['development'] for b in rows.values())
    triads[1]['seventh'] = True
    _cover_short_group(rows, list(rows), triads, {0, 1}, groups)
    assert rows['viola']['development']['entry_plan'] == ['material', 'cover']


def test_tie_leaf_not_attack_and_actual_duration():
    def q(n,d=1):
        return dict(numerator=n,denominator=d)
    def e(v,t,p,identity):
        return dict(voice_id=v,measure_index=1,onset=q(t,4),duration=q(1,4),
                    notes=[dict(note_id=identity,sounding_midi=p)])
    s=dict(voices=[dict(voice_id=v,role=v) for v in ('melody','broken_chord','bass')],
           state_timeline=[dict(measure_index=1,staff_id='st',onset=q(0),meter_unit=4,beat_groups=[1,1])],
           measures=[dict(number=1,duration=q(1,2))], relations=[dict(kind='tie',note_ids=['a','b'])],
           events=[e('melody',0,72,'a'),e('melody',1,72,'b'),e('bass',0,40,'c'),e('bass',1,42,'d'),
                   e('broken_chord',0,56,'x'),e('broken_chord',1,65,'y')])
    result=observe(s)
    assert result['common_starts']==dict(numerator=1,denominator=2)
    assert result['attack_events']==5
    assert result['piano_whole_notes']['octave']==[1,4]
    s['events'][1]['notes'].append(dict(note_id='new',sounding_midi=76))
    assert observe(s)['common_starts']['numerator']==2
