"""Pre-event player/section allocation in the common planned composer."""
from dataclasses import replace
from fractions import Fraction

from score_data_generator.notation.ensemble_context import (
    normalize, player_for, effective_instrument, subgroup_state, voice_owners, require)
from score_data_generator.core.ensemble_context import EnsembleContext, effective_part
from score_data_generator.core.wire import json_value


def topology(selected, parts, staves, voices, groups):
    normalize(selected)
    out_staves=[];out_voices=[];aliases={}
    for part in parts:
        player=player_for(selected,part.part_id)
        original=[s for s in staves if s.part_id==part.part_id]
        require(len(original)==1, 'INITIAL_SINGLE_STAFF')
        staff=original[0]
        voice=next(v for v in voices if v.semantic_staff_id==staff.staff_id)
        local=[]
        for ordinal in range(len(player['subgroups']) or 1):
            sid=staff.staff_id if ordinal==0 else f'{staff.staff_id}_div_{ordinal+1}'
            vid=voice.voice_id if ordinal==0 else f'{voice.voice_id}_div_{ordinal+1}'
            local.append(sid)
            out_staves.append(replace(staff,staff_id=sid,number=len(out_staves)+1))
            out_voices.append(replace(voice,voice_id=vid,semantic_staff_id=sid))
        aliases[staff.staff_id]=tuple(local)
    out_groups=tuple(replace(g,staff_ids=tuple(s for sid in g.staff_ids for s in aliases[sid]),
        symbol='bracket' if g.role=='part' and sum(len(aliases[s]) for s in g.staff_ids)>1 else g.symbol)
        for g in groups)
    return parts,tuple(out_staves),tuple(out_voices),out_groups


def states(selected, parts, staves, measures, timeline):
    """Merge instrument changes with the active key/meter axes at each time."""
    result=[]
    for staff in staves:
        original=sorted((s for s in timeline if s.staff_id==staff.staff_id),key=lambda s:(s.measure_index,s.onset))
        player=player_for(selected,staff.part_id)
        changes={(c['measure_index'],Fraction(*c['onset'])) for c in player['changes']}
        keys=sorted(changes|{(s.measure_index,s.onset) for s in original})
        for m,onset in keys:
            require(onset<measures[m-1].duration,'INSTRUMENT_CHANGE_OUTSIDE_BAR')
            base=max((s for s in original if (s.measure_index,s.onset)<=(m,onset)),key=lambda s:(s.measure_index,s.onset))
            profile=effective_instrument(selected,staff.part_id,m,onset)
            written=base.concert_key_fifths-(7*profile['transposition_semitones']-12*profile['transposition_diatonic'])
            require(-7<=written<=7,'WRITTEN_KEY_UNSUPPORTED')
            # An explicit clef at this time owns that axis; otherwise the latest
            # instrument change starts its default clef without resetting key.
            last_change=max(c for c in changes if c<=(m,onset))
            explicit_clefs=[s for index,s in enumerate(original) if index and
                last_change<=(s.measure_index,s.onset)<=(m,onset) and
                (s.clef_shape,s.clef_line)!=(original[index-1].clef_shape,original[index-1].clef_line)]
            shape,line=((explicit_clefs[-1].clef_shape,explicit_clefs[-1].clef_line) if explicit_clefs
                else (profile['clef_shape'],profile['clef_line']))
            result.append(replace(base,state_id=base.state_id if (base.measure_index,base.onset)==(m,onset)
                else f'{base.state_id}_instance_m{m}_{onset.numerator}_{onset.denominator}',
                measure_index=m,onset=onset,clef_shape=shape,clef_line=line,key_fifths=written,
                transposition_semitones=profile['transposition_semitones'],transposition_diatonic=profile['transposition_diatonic']))
    return tuple(result)


def bind(selected, staves, voices):
    return EnsembleContext.from_mapping({'policy_id':selected['policy_id'],'selection':selected,
        'voice_owners':voice_owners(selected,json_value(staves),json_value(voices))})


def labels(selected, staves):
    from score_data_generator.notation.ensemble_context import context_labels
    from score_data_generator.core.time_controls import TimeAnchor
    from score_data_generator.core.musical import ScopedTimeControl
    from score_data_generator.core.metronome import DISPLAY_POLICY
    return tuple(ScopedTimeControl(r['control_id'],'expression',r['text'],
        TimeAnchor(r['measure_index'],Fraction(*r['onset']),r['part_id'],r['staff_id']),
        scope='part',display_policy=DISPLAY_POLICY)
        for r in context_labels(selected,json_value(staves)))


class Allocation:
    """Select subgroup activity/unison pitch obligations before Event creation."""
    def __init__(self, selected, parts, staves, voices, measures):
        self.selected=selected;self.parts={p.part_id:p for p in parts}
        self.voices=voices;self.measures=measures
        self.owners={r['voice_id']:r for r in voice_owners(selected,json_value(staves),json_value(voices))}
        self.values={}

    def part(self, voice, measure, onset):
        return effective_part(self.parts[voice.part_id],self.selected,measure,onset)

    def inactive(self, voice, measure):
        owner=self.owners[voice.voice_id]
        return owner['subgroup_id'] is not None and owner['subgroup_id'] not in subgroup_state(
            self.selected,owner['player_id'],measure)['active_subgroups']

    def leader(self, voice, measure):
        owner=self.owners[voice.voice_id]
        if owner['subgroup_id'] is not None:
            state=subgroup_state(self.selected,owner['player_id'],measure)
            members=[v for v in self.voices if v.part_id==voice.part_id]
            if state['mode'] in {'unis','tutti'} and voice!=members[0]:
                return members[0].voice_id
        for row in self.selected['unison_windows']:
            if row['follower_part_id']==voice.part_id and row['start_measure']<=measure<=row['end_measure']:
                return next(v.voice_id for v in self.voices if v.part_id==row['leader_part_id'])
        return None

    def value(self, voice, measure, onset, notated):
        leader=self.leader(voice,measure)
        if leader is None:return None
        key=(leader,measure,onset)
        require(key in self.values,'UNISON_RHYTHM_MISMATCH')
        duration,kind,notes=self.values[key]
        require(duration==notated,'UNISON_DURATION_MISMATCH')
        return kind,notes

    def member_offset(self, voice, measure):
        owner=self.owners[voice.voice_id]
        if owner['subgroup_id'] is None:return 0
        state=subgroup_state(self.selected,owner['player_id'],measure)
        if state['mode']!='divisi':return 0
        return player_for(self.selected,voice.part_id)['subgroups'].index(owner['subgroup_id'])

    def record(self, voice, measure, onset, notated, kind, notes):
        self.values[(voice.voice_id,measure,onset)]=(notated,kind,
            tuple((n.written_pitch,n.sounding_midi,n.accidental_display) for n in notes))
