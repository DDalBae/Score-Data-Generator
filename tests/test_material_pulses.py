from dataclasses import dataclass, replace
from fractions import Fraction as F
from types import SimpleNamespace as NS

import pytest

from score_data_generator.contracts.composition_strategy import StrategyRhythmSlot
from score_data_generator.notation.strategy_materials import _triplet_slots
from score_data_generator.notation.material_pulses import pulses, slots_for, window_lengths
from score_data_generator.notation.pulse_plan import interpolate_pulses
from score_data_generator.notation.strategy_materials import _partition


def test_profile_freezes_group_time_and_rejects_overrunning_knot():
    assert interpolate_pulses(5,lambda j: j+1,lambda j,left:left)==(1,2,3,4,5)
    assert interpolate_pulses(1,lambda j:7,lambda *_:0)==(7,)
    with pytest.raises(ValueError,match='PULSE_PROFILE_DISTANCE'):
        interpolate_pulses(3,lambda j:j,lambda j,left:left+1)
    for n in range(1,33):
        choices = window_lengths(n)
        assert len(set(choices)) == len(choices)
        assert all(q<=n and n-q!=1 for q in choices)
    assert window_lengths(4)==(2,4)


@pytest.mark.parametrize('law',['free','context_weighted','mixed'])
def test_mixed_group_sizes_leave_motif_time_and_voice_identity_intact(law):
    metric = [NS(group_intervals=((F(),F(3,8)),(F(3,8),F(5,8)))),
              NS(group_intervals=((F(),F(1,4)),(F(1,4),F(5,8))))]
    windows = [NS(start_measure=1,end_measure=2,voice_id=x,material_voice_id='a',
                  activity=activity,role=role)
               for x,role,activity in (('a','lead','flow'),('b','response','punctuated'),
                                       ('c','sustain','sustain'))]
    histories=set()
    for seed in range(6):
        clock = pulses(seed,law,windows,{},metric,16)
        assert clock == pulses(seed,law,windows[::-1],{},metric,16)
        assert len(clock)==12
        assert all(v==1 for k,v in clock.items() if k[0]=='c')
        histories.add(tuple(sorted(clock.items())))
        # The first eighth of the first beat is already spoken for.
        n = slots_for(clock,'a',1,metric[0].group_intervals,F(1,8),F(3,8),16,'flow')
        values = _partition(seed,('x',),F(1,4),16,'flow',atoms=n,law='free')
        assert len(values)==n and sum(values)==F(1,4)
        assert slots_for(clock,'drums',1,metric[0].group_intervals,F(),F(1,8),16,'flow') is None
    assert len(histories)>1


@pytest.mark.parametrize('law',['free','context_weighted','mixed'])
def test_percussion_has_real_pulses_without_pitched_references(law):
    from score_data_generator.contracts.composition_strategy import StrategyRhythmWindow
    metric = [NS(group_intervals=((F(),F(3,8)),(F(3,8),F(3,4))))] * 2
    drum = StrategyRhythmWindow('d',1,2,'punctuated',16,None)
    line = NS(start_measure=1,end_measure=2,voice_id='f',material_voice_id='f',
              role='lead',activity='flow')
    base = pulses(91,law,[line],{},metric,16)
    with_drum = pulses(91,law,[drum,line],{},metric,16)
    assert {k:v for k,v in with_drum.items() if k[0]=='f'} == base
    assert with_drum == pulses(91,law,[line,drum],{},metric,16)
    for bar in (1,2):
        for lo,hi in metric[bar-1].group_intervals:
            n = slots_for(with_drum,'d',bar,metric[bar-1].group_intervals,lo,hi,16,drum.activity)
            assert n and sum(_partition(91,('hit',bar,str(lo)),hi-lo,16,drum.activity,
                                        atoms=n,law=law)) == hi-lo


def test_triplet_dotted_filler_has_an_exact_ordinary_release_and_protected_neighbours():
    @dataclass(frozen=True)
    class Clock:
        rhythm_slots: tuple
        windows: tuple
        selection = NS(policy_id='instrumental-section-strategy-v1')
        component_seed = 4
        sections = (NS(section_id='s1',start_measure=1,end_measure=1),)
        contacts = ()

    window = NS(voice_id='lead',start_measure=1,end_measure=1,activity='flow')
    metric = (NS(group_intervals=((F(), F(3,8)), (F(3,8), F(3,4)))),)
    head = StrategyRhythmSlot('lead', 1, F(), F(3,16), False, placement_id='call_1')
    body = replace(head, onset=F(3,16), placement_id=None)
    pause = replace(body, onset=F(3,8), duration=F(3,8), rest=True)

    def trial(slot, active=window, free=True, floor=F(1,16)):
        clock = Clock((head,slot,pause), (active,))
        owner = {('lead',1,slot.onset)} if free else set()
        return _triplet_slots(clock, metric, free=owner, minimum=floor).rhythm_slots

    start, a, b, c, end, silence = trial(body)
    assert start == head and silence == pause
    assert a.tuplet_group and a.tuplet_group == b.tuplet_group == c.tuplet_group
    assert all(n.duration == F(1,24) and n.notated_base == 16 and n.tuplet_ratio == (3,2)
               for n in (a,b,c))
    assert a.onset == body.onset and a.onset+a.duration == b.onset
    assert b.onset+b.duration == c.onset and c.onset+c.duration == end.onset
    assert end.duration == F(1,16) and end.tuplet_group is None
    assert end.onset + end.duration == silence.onset
    for slot in (head, replace(body, rest=True), replace(body, required_pitch_class=0),
                 replace(body, required_sounding_pitch=60), replace(body, onset=F(1,4))):
        with pytest.raises(ValueError, match='TUPLET_NO_LEGAL_FILLER'):
            trial(slot)
    for option in (dict(free=False), dict(floor=F(1,8)),
                   dict(active=NS(**{**vars(window),'activity':'sustain'}))):
        with pytest.raises(ValueError, match='TUPLET_NO_LEGAL_FILLER'):
            trial(body, **option)
