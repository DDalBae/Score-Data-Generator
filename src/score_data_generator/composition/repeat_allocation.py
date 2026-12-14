"""Source-block values selected before constructing target events or leaves."""
from dataclasses import asdict, replace
from fractions import Fraction
from score_data_generator.notation.measure_repeats import repeat_map,selected_owner,repeat_occurrences


def repeat_harmonies(identity,number,policy,rows,decisions):
    source=repeat_map(policy).get(number)
    if source is None:return False
    originals=tuple(h for h in rows if h.anchor.measure_index==source)
    if not originals:raise ValueError('MEASURE_REPEAT_V2_HARMONY_SOURCE')
    for original in originals:
        identity_h=f'harm_{identity}_{len(rows)+1:03d}'
        rows.append(replace(original,harmony_id=identity_h,
            anchor=replace(original.anchor,measure_index=number)))
        if decisions is not None:
            choice=next(d for d in decisions if d.harmony_id==original.harmony_id)
            decisions.append(replace(choice,harmony_id=identity_h))
    return True


class RepeatAllocation:
    def __init__(self,policy,parts,staves,voices,measures,states):
        self.mapping=repeat_map(policy)
        self.part_id,self.voice_id=selected_owner(policy)
        owned=[v for v in voices if v.part_id==self.part_id]
        staff=[s for s in staves if s.part_id==self.part_id]
        part=next((p for p in parts if p.part_id==self.part_id),None)
        if (part is None or part.sound_kind!='pitched' or len(owned)!=1 or len(staff)!=1
                or owned[0].voice_id!=self.voice_id or owned[0].semantic_staff_id!=staff[0].staff_id):
            raise ValueError('MEASURE_REPEAT_V2_SINGLE_VOICE_TOPOLOGY')
        self.staff_id=staff[0].staff_id
        by_measure={m.number:m for m in measures}
        def state_value(number):
            active=max((s for s in states if s.staff_id==self.staff_id and
                (s.measure_index,s.onset)<=(number,Fraction(0))),key=lambda s:(s.measure_index,s.onset))
            return {k:v for k,v in asdict(active).items() if k not in {'state_id','measure_index','onset'}}
        for target,source in self.mapping.items():
            if (state_value(target)!=state_value(source)
                    or by_measure[target].duration!=by_measure[source].duration
                    or any(s.staff_id==self.staff_id and s.measure_index==target for s in states)):
                raise ValueError('MEASURE_REPEAT_V2_STATE_OR_TIME_CONTEXT')
        self.source_measures={n for row in repeat_occurrences(policy) for n in row['source_measures']}
        self._cells={};self._values={}

    def cells(self,voice_id,number,start,duration,cells,*,explicit=False):
        if voice_id!=self.voice_id:return cells
        key=(number,start,duration)
        if number in self.mapping:
            original=self._cells.get((self.mapping[number],start,duration))
            if original is None:raise ValueError('MEASURE_REPEAT_V2_CELL_SOURCE')
            if explicit and tuple(cells)!=original:
                raise ValueError('MEASURE_REPEAT_V2_EXPLICIT_CELL_CONFLICT')
            return original
        if number in self.source_measures:self._cells[key]=tuple(cells)
        return cells

    def value(self,voice_id,number,onset,notated):
        if voice_id!=self.voice_id or number not in self.mapping:return None
        value=self._values.get((self.mapping[number],onset))
        if value is None or value[0]!=notated:
            raise ValueError('MEASURE_REPEAT_V2_ALLOCATION_SOURCE')
        return value[1:]

    def record(self,voice_id,number,onset,notated,kind,notes):
        if voice_id==self.voice_id and number in self.source_measures:
            # Store leaf VALUES only; no Event or source note identity is copied.
            self._values[number,onset]=(notated,kind,tuple((n.written_pitch,n.sounding_midi,
                n.accidental_display) for n in notes))


class BeatAllocation:
    """Metric cells and copied leaf values selected before event construction."""
    def __init__(self, policy, parts, staves, voices, measures, states, harmonies):
        from score_data_generator.notation.beat_repeats import metric_intervals, group_plan
        self.policy = policy
        self.voice_id = policy['voice_id']
        part = next((p for p in parts if p.part_id == policy['part_id']), None)
        owned = [v for v in voices if v.part_id == policy['part_id']]
        staff = [s for s in staves if s.part_id == policy['part_id']]
        if (part is None or part.sound_kind != 'pitched'
                or len(owned) != 1 or len(staff) != 1 or owned[0].voice_id != self.voice_id
                or owned[0].semantic_staff_id != staff[0].staff_id):
            raise ValueError('BEAT_REPEAT_V2_SINGLE_VOICE_TOPOLOGY')
        self._groups = {}; self._values = {}
        for number in sorted({r['measure_index'] for r in policy['targets']}):
            active = max((s for s in states if s.staff_id == staff[0].staff_id
                and (s.measure_index,s.onset) <= (number,Fraction())),key=lambda s:(s.measure_index,s.onset))
            intervals = metric_intervals((active.meter_count,active.meter_unit),len(measures),number,
                getattr(active,'beat_groups',None))
            plan = group_plan(policy,intervals,number)
            for index,row in plan.items():
                a,b = intervals[index-1]
                if any(s.staff_id == staff[0].staff_id and s.measure_index == number
                        and a < s.onset < b for s in states):
                    raise ValueError('BEAT_REPEAT_V2_STATE_BOUNDARY')
                if row['antecedent'] is not None:
                    before = intervals[row['antecedent']-1][0]
                    if len([h for h in harmonies if h.anchor.measure_index==number
                            and h.anchor.onset<=before and b<=h.anchor.onset+h.duration]) != 1:
                        raise ValueError('BEAT_REPEAT_HARMONY_BOUNDARY')
                self._groups[number,a] = (b,row,None if row['antecedent'] is None else intervals[row['antecedent']-1][0])

    def active(self, voice, number):
        return voice == self.voice_id and any(n == number for n,a in self._groups)

    def cells(self, voice, number, start, duration, cells):
        if not self.active(voice,number):
            return cells
        from .general_grammar import Cell
        from score_data_generator.core.music_types import NotatedDuration
        original = {}; cursor = start
        for cell in cells:
            end = cursor + sum((d.effective for d in cell.durations),Fraction())
            original[cursor] = (end,cell);cursor=end
        if cursor != start+duration:
            raise ValueError('BEAT_REPEAT_V2_CELL_PARTITION')
        result=[];cursor=start
        while cursor < start+duration:
            group=self._groups.get((number,cursor))
            if group is not None:
                end,row,_=group
                packet=row['prototype']
                ds=tuple(NotatedDuration(e['base'],e['dots']) for e in packet)
                # Preserve the common beam contract: only contiguous pitched leaves.
                run=[];rests=[]
                def flush():
                    if run:result.append(Cell(tuple(run),len(run)>1,False,tuple(rests)))
                    run.clear();rests.clear()
                for i,(event,d) in enumerate(zip(packet,ds)):
                    if d.base < 8 or event['kind']=='rest':
                        flush();result.append(Cell((d,),rest_indices=(0,) if event['kind']=='rest' else ()))
                    else:
                        if event['kind']=='rest':rests.append(len(run))
                        run.append(d)
                flush();cursor=end
            elif cursor in original:
                end,cell=original[cursor]
                if any(n==number and cursor<a<end for n,a in self._groups):
                    raise ValueError('BEAT_REPEAT_V2_OUTSIDE_CELL_BOUNDARY')
                result.append(cell);cursor=end
            else:
                raise ValueError('BEAT_REPEAT_V2_OUTSIDE_CELL_BOUNDARY')
        return tuple(result)

    def value(self,voice,number,onset,notated):
        if voice!=self.voice_id:return None
        group=next(((a,b,row,old) for (n,a),(b,row,old) in self._groups.items()
            if n==number and a<=onset<b),None)
        if group is None or group[3] is None:return None
        a,b,row,old=group
        value=self._values.get((number,old+onset-a))
        if value is None or value[0]!=notated:
            raise ValueError('BEAT_REPEAT_V2_ALLOCATION_SOURCE')
        return value[1:]

    def record(self,voice,number,onset,notated,kind,notes):
        if self.active(voice,number):
            self._values[number,onset]=(notated,kind,tuple((n.written_pitch,n.sounding_midi,n.accidental_display) for n in notes))
