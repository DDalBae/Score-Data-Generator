"""Bind pre-event rational leaves to their ordinary tied notation fragments."""
from fractions import Fraction
from score_data_generator.core.music_types import NotatedDuration, Relation
from score_data_generator.core.nested_tuplets import GlobalTupletRelation, TupletLogicalLeaf, GlobalBeamRelation
from score_data_generator.core.wire import json_value
from score_data_generator.notation.rational_tuplets import tree


def group_id(identity,voice,index):
    return f'tuplet_{identity}_{voice}_window_{index:03d}'


class BoundaryAllocation:
    def __init__(self,identity,policy):
        self.identity=identity;self.policy=policy;self.members={};self.notes={}

    def required(self,voice,cell,index):
        pieces=getattr(cell,'global_fragments',())
        if not pieces or pieces[index]['fragment_index']==0:return None
        key=voice,cell.global_window,pieces[index]['leaf_index']
        if key not in self.notes:raise ValueError('RATIONAL_CONTINUATION_WITHOUT_ATTACK')
        return self.notes[key]

    def record(self,voice,cell,index,event,relations):
        if not getattr(cell,'global_fragments',()):return
        piece=cell.global_fragments[index];key=voice,cell.global_window,piece['leaf_index']
        old=self.members.setdefault(key,[])
        if len(old)!=piece['fragment_index']:raise ValueError('RATIONAL_FRAGMENT_ORDER')
        if old and event.notes:
            previous=old[-1]
            if len(event.notes)!=len(previous.notes) or any((a.written_pitch,a.sounding_midi)!=(b.written_pitch,b.sounding_midi)
                    for a,b in zip(previous.notes,event.notes)):
                raise ValueError('RATIONAL_CONTINUATION_PITCH')
            for a,b in zip(previous.notes,event.notes):
                relations.append(Relation(f'tie_{a.note_id}_boundary','tie',(previous.event_id,event.event_id),
                    (a.note_id,b.note_id),event.semantic_staff_id,voice))
        self.notes.setdefault(key,event.notes);old.append(event)

    def relations(self):
        result=[]
        for index,window in enumerate(self.policy.windows):
            if getattr(window,'boundary',None)!='across_measures':continue
            packet,groups=tree(json_value(window));voice=window.voice_id
            root=group_id(self.identity,voice,index);leaves=[]
            for i,(base,dots,ratio,rest,owner) in enumerate(packet):
                rows=self.members.get((voice,index,i),())
                if not rows:raise ValueError('RATIONAL_UNMATERIALIZED_LEAF')
                notation=NotatedDuration(base,dots,ratio)
                if sum((e.duration for e in rows),Fraction(0))!=notation.effective:
                    raise ValueError('RATIONAL_MATERIALIZED_LEAF_DURATION')
                leaves.append(TupletLogicalLeaf(root+f'_leaf_{i:03d}',notation,rest,tuple(e.event_id for e in rows)))
            for g in groups:
                members=tuple(e for i in range(g['lo'],g['hi']) for e in self.members[voice,index,i])
                result.append(GlobalTupletRelation(root+g['key'],'tuplet',tuple(e.event_id for e in members),
                    staff_id=members[0].semantic_staff_id,voice_id=voice,ratio=g['ratio'],
                    parent_tuplet_id=root+g['parent'] if g['parent'] is not None else None,
                    logical_leaves=tuple(leaves[g['lo']:g['hi']])))
            if getattr(window,'beam',None)=='continuous':
                members=tuple(e for i in range(len(packet)) for e in self.members[voice,index,i])
                result.append(GlobalBeamRelation(root+'_beam','beam',tuple(e.event_id for e in members),
                    staff_id=members[0].semantic_staff_id,voice_id=voice,
                    beam_levels=tuple(e.notated_duration.beam_level for e in members)))
        return result
