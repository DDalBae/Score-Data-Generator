"""Complete finite lane planning over existing cells, before Event creation."""
from score_data_generator.notation.variation_context import form_graph
from dataclasses import dataclass,replace
from fractions import Fraction
from itertools import product

from score_data_generator.core.music_types import WrittenPitch
from score_data_generator.core.wire import _wire_value
from score_data_generator.core.constrained_voicing import (ConstrainedPolicy,ConstrainedVoicingPlan,
    LanePitch,LaneRealization,PassingRealization,OptimizationReceipt)
from score_data_generator.notation.constrained_voicing import (normalize,candidates,slot_for,passing_window,
    transition_cost,BoundedTransitionCost,monophonic_suffix_masks,bridge,ALGORITHM,TONAL_ALGORITHM,DEVELOPMENT_ALGORITHM,CONTEXTUAL_ALGORITHMS)
from score_data_generator.notation.voicing import pitch


def _profile_row_data(group):
    """Immutable identifiers/duration/pitches for only the active graph layer."""
    if sum(len(row.domain) for row in group) > 4096:
        return {}  # Cache admission only; every original candidate is still visited.
    return {row.key: (row.end-row.start, tuple(
        (tuple((row.voice.voice_id+':'+lane, p) for lane, _, p in c.leaves),
            tuple(c.pitches)) for c in row.domain)) for row in group}


def _continuity_graph_inputs(allocation):
    """Bind the runtime owner's complete state, never its object identity."""
    if allocation is None:
        return None
    from .continuity import ContinuityAllocation
    from score_data_generator.core.wire import json_value
    if type(allocation) is not ContinuityAllocation:
        raise ValueError('CONSTRAINED_CONTINUITY_INPUT_OWNER')
    # ContinuityAllocation is a stateful owner, not a wire dataclass. Include
    # every field (including held/history choices) and take fresh containers;
    # the operation cache still rejects any non-JSON or lossy input below.
    return json_value(vars(allocation))


def _written(value,part):
    dia=value[1]-part.transposition_diatonic
    natural=WrittenPitch('cdefgab'[dia%7],dia//7,0)
    result=WrittenPitch(natural.step,natural.octave,value[0]-part.transposition_semitones-natural.midi)
    bounds=part.declared_range
    if (not bounds.written_min<=result.midi<=bounds.written_max
            or not bounds.sounding_min<=value[0]<=bounds.sounding_max or not -2<=result.alter<=2):
        raise ValueError('CONSTRAINED_WRITTEN_SOUNDING_RANGE')
    return result


def prepared_schedule(policy,voices,parts,measures,states,harmonies,instrument_cells,old_schedule, *, grammar_policy=None, source_seed=None, controlled=None):
    """Overlay only declared bass windows on the common pre-event cells."""
    from .planned_grammar import PreparedPianoSpan,_state
    from .part_rhythm import slice_cells
    from .general_grammar import Cell
    from score_data_generator.core.music_types import binary_durations as durations_for
    if old_schedule is None:
        rows=[]
        for voice in voices:
            ordinal=0
            part=next(p for p in parts if p.part_id==voice.part_id)
            for measure in measures:
                spans=[(Fraction(0),measure.duration)] if voice.role=='melody' else [
                    (h.anchor.onset,h.duration) for h in harmonies if h.anchor.measure_index==measure.number]
                cell_index=0
                for start,duration in spans:
                    if instrument_cells is None and getattr(grammar_policy, 'metric_rhythm', None) is not None:
                        from .part_rhythm import metric_cells
                        from score_data_generator.notation.metric_rhythm import pickup_selected
                        ties = getattr(getattr(grammar_policy,'state_context',None),'ties',())
                        tied = any(t.voice_id == voice.voice_id and measure.number in (t.from_measure,t.from_measure+1) for t in ties)
                        cells = metric_cells(grammar_policy.metric_rhythm,voice,measure.number,start,duration,
                            _state(states,voice.semantic_staff_id,measure.number,start),
                            section_form=grammar_policy.section_form,source_seed=source_seed,
                            force_attacks=tied,controlled=controlled,
                            **({'metric_phase': measure.nominal_duration - measure.duration}
                                if pickup_selected(grammar_policy) else {}))
                    else:
                        cells=slice_cells(instrument_cells,part.part_id,measure.number,start,duration)
                    rows.append(PreparedPianoSpan(voice.voice_id,measure.number,start,duration,
                        _state(states,voice.semantic_staff_id,measure.number,start),cells,cell_index,ordinal,()))
                    cell_index+=len(cells);ordinal+=sum(len(c.durations) for c in cells)
    else:rows=list(old_schedule)
    by_ref={r['event_id']:h for r,h in zip(policy[1]['events'],harmonies,strict=True)} if policy is not None else {}
    changed={}; bindings=[]
    for window in policy[0]['passing']['windows'] if policy is not None else ():
        a,b=by_ref[window['from_harmony']],by_ref[window['to_harmony']]
        voice=next((v for v in voices if v.voice_id==window['voice_id']),None)
        if (voice is None or voice.role!='bass' or a.harmony_kind=='no_chord' or b.harmony_kind=='no_chord'
                or b.anchor.measure_index!=a.anchor.measure_index+1 or b.anchor.onset!=0
                or a.anchor.onset!=0 or a.duration!=measures[a.anchor.measure_index-1].duration):
            raise ValueError('PASSING_STRUCTURAL_WINDOW_AUTHORITY')
        state_a=_state(states,voice.semantic_staff_id,a.anchor.measure_index)
        state_b=_state(states,voice.semantic_staff_id,b.anchor.measure_index)
        if any(getattr(state_a,k)!=getattr(state_b,k) for k in
                ('concert_key_fifths','key_mode','minor_policy','meter_count','meter_unit','beat_groups')):
            raise ValueError('PASSING_STATE_BOUNDARY')
        matches=[s for s in rows if s.voice_id==voice.voice_id and s.measure_index==a.anchor.measure_index]
        if (len(matches)!=1 or matches[0].start!=0 or matches[0].duration!=a.duration
                or any(c.rest_indices or any(d.tuplet_ratio for d in c.durations) for c in matches[0].cells)):
            raise ValueError('PASSING_MUST_REPLACE_ACTUAL_STRUCTURAL_ATTACKS')
        times=[Fraction(0),*(Fraction(*v) for v in window['interior_onsets']),a.duration]
        if times!=sorted(set(times)):raise ValueError('PASSING_WINDOW_OUTSIDE_INTERVAL')
        cells=[]
        for start,end in zip(times,times[1:]):
            durations=durations_for(end-start)
            if len(durations)!=1:raise ValueError('PASSING_WINDOW_NOTATION_BOUND')
            cells.append(Cell(tuple(durations)))
        key=voice.voice_id,a.anchor.measure_index
        if key in changed:raise ValueError('PASSING_WINDOW_OVERLAP')
        changed[key]=tuple(cells);bindings.append((window,a,b,state_a))
    result=[];counts={}
    for row in rows:
        key=row.voice_id,row.measure_index; cells=changed.get(key,row.cells)
        ordinal,cell_index=counts.get(row.voice_id,(0,0))
        if row.start==0:cell_index=0
        result.append(replace(row,cells=cells,ordinal_before=ordinal,cell_index_before=cell_index))
        counts[row.voice_id]=(ordinal+sum(len(c.durations) for c in cells),cell_index+len(cells))
    return tuple(result),tuple(bindings),frozenset(changed)


@dataclass(frozen=True,slots=True)
class Decision:
    key: tuple
    start: Fraction
    end: Fraction
    voice: object
    part: object
    harmony: object
    domain: tuple
    role: str


@dataclass(frozen=True,slots=True)
class Allocation:
    policy: dict
    pitches: dict
    selected: tuple
    passings: tuple
    optimization: object
    texture_keys: tuple = ()
    texture_orders: tuple = ()

    def bind(self,events):
        by_key={(e.voice_id,e.measure_index,e.onset):e for e in events}
        realizations=[]; texture_groups=[]
        for row,candidate in self.selected:
            if row.role=='bass':continue
            event=by_key[row.key]
            group = None
            if row.key in self.texture_keys:
                from score_data_generator.core.constrained_voicing import VoicedTextureGroup
                group = sorted((e for e in events if e.voice_id == row.voice.voice_id
                    and e.measure_index == row.key[1] and row.key[2] <= e.onset < row.key[2]+row.end-row.start), key=lambda e:e.onset)
                order=dict(self.texture_orders).get(row.key,tuple(i%len(candidate.leaves) for i in range(len(group))))
                if len(group) < len(candidate.leaves) or len(order)!=len(group) or any(len(e.notes) != 1 or
                        e.notes[0].sounding_midi != candidate.leaves[order[i]][2][0] for i,e in enumerate(group)):
                    raise ValueError('CONSTRAINED_TEXTURE_LEAF_BINDING')
                texture_groups.append(VoicedTextureGroup(row.voice.voice_id,row.key[1],row.key[2],
                    row.key[2]+row.end-row.start,tuple(e.event_id for e in group),
                    tuple(candidate.leaves[i][0] for i in order)))
                event = replace(event, kind='chord', notes=tuple(group[order.index(i)].notes[0] for i in range(len(candidate.leaves))))
            def leaf(value):
                lane,degree,p=value
                return LanePitch(lane,degree,_written(p,row.part),p[0])
            if tuple(n.sounding_midi for n in event.notes)!=tuple(p[0] for p in candidate.pitches):
                raise ValueError('CONSTRAINED_EMITTED_LEAF_BINDING')
            realizations.append(LaneRealization(row.voice.voice_id,row.harmony.harmony_id,row.key[1],row.key[2],
                row.key[2]+row.end-row.start,event.event_id,tuple(n.note_id for n in event.notes),
                tuple(leaf(v) for v in candidate.precursor),tuple(leaf(v) for v in candidate.leaves),
                candidate.moved_lane,len(row.domain)))
        passing=[]
        for window,a,b,_ in self.passings:
            voice=window['voice_id']; interiors=[by_key[voice,a.anchor.measure_index,Fraction(*v)] for v in window['interior_onsets']]
            passing.append(PassingRealization(window['window_id'],'passing',a.harmony_id,b.harmony_id,
                (by_key[voice,a.anchor.measure_index,a.anchor.onset].event_id,
                 by_key[voice,b.anchor.measure_index,b.anchor.onset].event_id),
                tuple(e.event_id for e in interiors),tuple(e.notes[0].note_id for e in interiors)))
        result=self.optimization
        order={e.event_id:i for i,e in enumerate(events)}
        realizations.sort(key=lambda r:order[r.event_id])
        from score_data_generator.notation.path_sampling import PathSamplingResult
        if type(result) is PathSamplingResult:
            return ConstrainedVoicingPlan(_wire_value(ConstrainedPolicy,self.policy,'voicing.policy'),
                tuple(realizations),tuple(passing),
                texture_groups=tuple(texture_groups) if self.texture_keys else None,sampling=result)
        receipt=OptimizationReceipt(self.policy['algorithm'],result.path,result.total_cost,result.layer_state_counts,
            result.total_states,result.checked_transitions,result.legal_transitions,0,0,'lexicographic_candidate_index_path')
        return ConstrainedVoicingPlan(_wire_value(ConstrainedPolicy,self.policy,'voicing.policy'),
            tuple(realizations),tuple(passing),receipt, tuple(texture_groups) if self.texture_keys else None)


def _timed_cells(span, cells):
    cursor = span.start
    for cell in cells:
        for j, d in enumerate(cell.durations):
            yield cursor, d.effective, j in cell.rest_indices
            cursor += d.effective
    if cursor != span.start + span.duration:
        raise ValueError('PLANNED_TEXTURE_TIME_CLOSURE')


def _sounding_cells(span, cells):
    """The chord begins on the first note, never on a notated opening rest."""
    return [(t, d) for t, d, rest in _timed_cells(span, cells) if not rest]


def _arpeggio_cells(texture, span, voice, lane_count):
    from score_data_generator.notation.musical_variety import selected as varied, texture_order
    cells = texture.cells(voice, span.measure_index, span.start, span.duration, None, span.state, None)
    sounding = _sounding_cells(span,cells)
    count = len(sounding)
    if not sounding or sum(d for _,d in sounding)!=span.start+span.duration-sounding[0][0]:
        raise ValueError('PLANNED_TEXTURE_DISCONNECTED_ARPEGGIO')
    order = (texture_order(texture.controlled, voice.voice_id, span.measure_index, lane_count, count,
             durations=tuple(d for _,d in sounding), start=sounding[0][0])
             if varied(texture.controlled) else tuple(i % lane_count for i in range(count)))
    return cells, order, sounding


def realize_texture_cells(allocation, schedule, texture, voices):
    """Materialize a selected full voicing through its declared rhythmic cell.

The finite graph optimizes full voicing cells. Each arpeggio attack references
one selected lane; actual sustain is a subset of the graph's conservative held
voicing. No completed event or pitch is replaced.
"""
    voice_by = {v.voice_id:v for v in voices}
    candidates = {row.key:(row,c) for row,c in allocation.selected}
    pitches = dict(allocation.pitches); rows=[]; keys=[]; counts={};orders=[]
    for span in schedule:
        voice=voice_by[span.voice_id]
        changed = voice.role == 'broken_chord' and texture.pattern_at(span.measure_index, span.start) == 'voiced_arpeggio'
        cells=span.cells
        if changed and any(j not in c.rest_indices for c in cells for j in range(len(c.durations))):
            reserved = _sounding_cells(span,cells)
            key=span.voice_id,span.measure_index,reserved[0][0]
            if key not in candidates or len(reserved)!=1:
                raise ValueError('PLANNED_TEXTURE_VOICING_CELL_PARTITION')
            row,candidate=candidates[key];keys.append(key)
            cells, order, sounding = _arpeggio_cells(texture, span, voice, len(candidate.pitches))
            if sounding[0][0]!=key[2] or sum(d for _,d in sounding)!=reserved[0][1]:
                raise ValueError('PLANNED_TEXTURE_AUDIBLE_WINDOW')
            orders.append((key,order))
            for (cursor,_), lane in zip(sounding,order,strict=True):
                pitches[span.voice_id,span.measure_index,cursor]=(_written(candidate.pitches[lane],row.part),)
        ordinal,cell_index=counts.get(span.voice_id,(0,0))
        if span.start==0:cell_index=0
        rows.append(replace(span,cells=cells,ordinal_before=ordinal,cell_index_before=cell_index))
        counts[span.voice_id]=(ordinal+sum(len(c.durations) for c in cells),cell_index+len(cells))
    return tuple(rows),pitches,replace(allocation,texture_keys=tuple(keys),texture_orders=tuple(orders))


def allocate(policy,harmony_policy,continuity,voices,parts,measures,states,harmonies,phrases,schedule,passings, *, grammar_policy=None, register_plan=None, controlled=None, texture=None):
    from .planned_grammar import independent_pitch,_state
    from .continuity import freeze_prepared_melody
    from .candidate_graph import solve
    from score_data_generator.notation.constrained_voicing import Candidate
    from score_data_generator.notation.harmony_timeline import structural_pitch
    policy=normalize(policy,harmony_policy)
    from score_data_generator.notation.constrained_voicing import requires_melody_ceiling
    from score_data_generator.notation.selection_law import mode_for,laws_for
    selection_mode=mode_for(controlled)
    from score_data_generator.notation.graph_profiles import CandidateProduct, selected_profile
    search_profile = policy.get('search_profile')
    if search_profile != selected_profile(controlled):
        raise ValueError('CONSTRAINED_SEARCH_PROFILE_SELECTION_BINDING')
    starts={};cursor=Fraction(0)
    for measure in measures:starts[measure.number]=cursor;cursor+=measure.duration
    part_by={p.part_id:p for p in parts};voice_by={v.voice_id:v for v in voices}
    refs={h.harmony_id:r['event_id'] for r,h in zip(harmony_policy['events'],harmonies,strict=True)}
    index={h.harmony_id:i for i,h in enumerate(harmonies)}
    from score_data_generator.notation.sectional_form import selected_v2
    form = selected_v2(grammar_policy)
    tonal=policy['algorithm'] in CONTEXTUAL_ALGORITHMS
    from score_data_generator.notation.constrained_voicing import STRICT_ALGORITHM
    strict=policy['algorithm']==STRICT_ALGORITHM
    development=policy['algorithm']==DEVELOPMENT_ALGORITHM or (tonal and 'development' in (controlled or {}))
    from score_data_generator.notation.role_motion import selected as role_selected, ALGORITHM as ROLE_ALGORITHM, history_edge
    role_motion=role_selected(controlled)
    if (policy['algorithm']==ROLE_ALGORITHM)!=role_motion:raise ValueError('ROLE_MOTION_ALGORITHM_BINDING')
    if development and 'development' not in (controlled or {}):raise ValueError('CONSTRAINED_DEVELOPMENT_CONTEXT')
    if tonal:
        from .tonal_melody import allocate as melodic_allocate
        from score_data_generator.notation.tonal_grammar import harmonic_context,resolution_valid
        from score_data_generator.core.wire import json_value
        frozen={} if strict else melodic_allocate(controlled,harmony_policy,voices,parts,measures,harmonies,schedule,register_plan,phrases, voicing=policy, texture=texture)
        contexts=harmonic_context(controlled['theory'],json_value(harmonies),harmony_policy,selection=controlled)
    else:
        frozen=freeze_prepared_melody(continuity,voices,parts,measures,harmonies,phrases,schedule,
            grammar_policy=grammar_policy, states=states) if continuity or form else {}
    from score_data_generator.notation.functional_dialogue import reply_endings
    answer_endings = reply_endings(controlled, frozen)
    from score_data_generator.notation.developed_bass import joint_members_selected
    joint_bass_voices = frozenset()
    if joint_members_selected(controlled):
        excluded = {w['voice_id'] for w in policy['passing']['windows']}
        excluded.update(t.voice_id for t in getattr(getattr(grammar_policy, 'state_context', None), 'ties', ()))
        if 'relation:tie' in getattr(grammar_policy, 'rhythm_targets', ()):
            excluded.update(v.voice_id for v in voices if v.role == 'bass')
        joint_bass_voices = frozenset(v.voice_id for v in voices if v.role == 'bass' and v.voice_id not in excluded)
    rows=[];melody=[];bridges={};roles={};used=set(); bass_attacks={}
    for window,a,b,state in passings:
        p=structural_pitch(harmony_policy,index[a.harmony_id],a);q=structural_pitch(harmony_policy,index[b.harmony_id],b)
        values=bridge(p,q,window['kind'],len(window['interior_onsets']),{
            k:getattr(state,k) for k in ('concert_key_fifths','key_mode','minor_policy')})
        for t,value in zip(window['interior_onsets'],values,strict=True):
            bridges[window['voice_id'],a.anchor.measure_index,Fraction(*t)]=value
    from score_data_generator.notation.constrained_voicing import attack_slot, displaced_inner_turns

    cells = ((span.voice_id, span.measure_index, t, d, rest) for span in schedule
             if voice_by[span.voice_id].role == 'support'
             for t, d, rest in _timed_cells(span, span.cells))
    displaced = displaced_inner_turns(policy, harmony_policy, cells)
    for span in schedule:
        voice=voice_by[span.voice_id];part=part_by[voice.part_id]
        if development and part.sound_kind=='unpitched':continue
        here=[h for h in harmonies if h.anchor.measure_index==span.measure_index]
        phrase=next(p for p in phrases if p.voice_id==voice.voice_id and p.start_measure<=span.measure_index<=p.end_measure)
        onset=span.start;ordinal=span.ordinal_before
        for cell in span.cells:
            for j,d in enumerate(cell.durations):
                key=voice.voice_id,span.measure_index,onset;start=starts[span.measure_index]+onset;end=start+d.effective
                h=max((h for h in here if h.anchor.onset<=onset),key=lambda h:h.anchor.onset)
                if j not in cell.rest_indices:
                    if voice.role=='melody' and not strict:
                        if not continuity and not form:
                            frozen[key]=(independent_pitch(part,span.state,h,here[-1],phrase,ordinal,
                                span.measure_index,onset,d.effective,measures[span.measure_index-1].duration,'none'),)
                        melody.append((start,end,tuple(p.midi+part.transposition_semitones for p in frozen[key])))
                    else:
                        if voice.role=='bass':
                            p=bridges.get(key) or structural_pitch(harmony_policy,index[h.harmony_id],h)
                            from score_data_generator.notation.developed_bass import selected, joint_member_domain
                            if selected(controlled) and key not in bridges:
                                from score_data_generator.notation.register_plan import window_for
                                from score_data_generator.core.wire import json_value
                                count_key = voice.voice_id, h.harmony_id
                                values = joint_member_domain(controlled, voice.voice_id, span.measure_index,
                                    bass_attacks.get(count_key, 0), json_value(h), harmony_policy['events'][index[h.harmony_id]],
                                    window_for(register_plan, voice.voice_id, span.measure_index),
                                    cadence=phrase.cadence != 'continuation' and span.measure_index == phrase.end_measure
                                        and onset+d.effective == measures[span.measure_index-1].duration,
                                    joint=voice.voice_id in joint_bass_voices)
                                domain=tuple(Candidate((('bass',degree,v),),(('bass',degree,v),),None) for degree,v in values)
                                bass_attacks[count_key]=bass_attacks.get(count_key,0)+1
                            else:
                                if p is None:raise ValueError('CONSTRAINED_BASS_STRUCTURAL_AUTHORITY')
                                if register_plan is None and part.instrument_id=='piano' and not 28<=p[0]<=55:raise ValueError('CONSTRAINED_BASS_REGISTER')
                                _written(p,part)
                                domain=(Candidate((('bass',1,p),),(('bass',1,p),),None),)
                            role='bass'
                        else:
                            spec=slot_for(policy,voice.voice_id,refs[h.harmony_id]);used.add((voice.voice_id,refs[h.harmony_id]))
                            if (voice.role=='broken_chord')!=(spec['placement']!='single'):
                                raise ValueError('CONSTRAINED_OCCURRENCE_ROLE')
                            low,high=spec['register']
                            if register_plan is None and part.instrument_id=='piano' and not 48<=low<=high<=79:
                                raise ValueError('CONSTRAINED_ACCOMPANIMENT_REGISTER')
                            declaration = harmony_policy['events'][index[h.harmony_id]]
                            recipe = harmony_policy['symbols'][declaration['recipe_ref']]
                            actual_slot = attack_slot(spec, declaration, onset, d.effective, displaced=displaced)
                            domain=candidates(h.root_step,h.root_alter,recipe,harmony_policy['policy_id'],actual_slot)
                            domain=tuple(c for c in domain if all(part.declared_range.sounding_min<=p[0]<=part.declared_range.sounding_max
                                and part.declared_range.written_min<=p[0]-part.transposition_semitones<=part.declared_range.written_max for p in c.pitches))
                            role='melody' if voice.role=='melody' else 'accompaniment'
                        if register_plan is not None:
                            from score_data_generator.notation.register_plan import window_for
                            window = window_for(register_plan, voice.voice_id, span.measure_index)
                            domain = tuple(c for c in domain if all(window['sounding_min'] <= p[0] <= window['sounding_max']
                                and window['written_min'] <= p[0] - part.transposition_semitones <= window['written_max'] for p in c.pitches))
                        if not domain:raise ValueError('CONSTRAINED_EMPTY_CANDIDATE_DOMAIN')
                        for c in domain:
                            for lane,_,p in c.leaves:roles[voice.voice_id+':'+lane]=role;_written(p,part)
                        rows.append(Decision(key,start,end,voice,part,h,domain,role))
                onset+=d.effective;ordinal+=1
    expected_slots={(s['voice_id'],s['harmony_ref']) for s in policy['slots']}
    if (not used<=expected_slots if tonal else used!=expected_slots):
        raise ValueError('CONSTRAINED_UNUSED_SLOT')
    if sum(len(v) for v in frozen.values())+sum(max(len(c.leaves) for c in r.domain) for r in rows)>8192:
        raise ValueError('CONSTRAINED_NOTE_LEAF_CAP')
    times=sorted({r.start for r in rows}); groups=[tuple(r for r in rows if r.start==time) for time in times]
    from score_data_generator.notation.graph_profiles import current_observer
    observer=current_observer()
    if observer is not None:
        observer(dict(owner='producer_constrained_voicing',event='allocation_layers',
            layers=[dict(layer=i,time=str(time),decisions=[dict(voice_id=r.voice.voice_id,
                part_id=r.part.part_id,measure=r.key[1],onset=str(r.key[2]),
                end=str(r.end),role=r.role,candidates=len(r.domain)) for r in group])
                for i,(time,group) in enumerate(zip(times,groups,strict=True))]))
    layers=[]
    for group in groups:
        size=1
        for row in group:size*=len(row.domain)
        if size>8388608:raise ValueError('CONSTRAINED_TRANSITION_CAP')
        layers.append(CandidateProduct(tuple(len(r.domain) for r in group)) if search_profile is not None
            else tuple(product(*(range(len(r.domain)) for r in group))))
    if selection_mode is not None:
        sampling_seed=controlled['policy']['root_seed']
        sampling_laws=laws_for(selection_mode,sampling_seed,'constrained_voicing',
            tuple(tuple(sorted({refs[row.harmony.harmony_id] for row in group})) for group in groups))
        sampling_address=[sampling_seed,'constrained_voicing',
            [(voice.voice_id,voice.role) for voice in voices]]
    response_targets={};role_context={};structural={}
    if role_motion:
        from score_data_generator.notation.tonal_grammar import metric_groups
        from score_data_generator.notation.advanced_tonality import held_measure
        metric=metric_groups(controlled['meter']);strong={sum(metric[:i],Fraction(0)) for i in range(len(metric))}
        bar_roles={(b['voice_id'],b['measure_index']):b['phrase_role'] for b in controlled['bars']}
        for row in rows:
            role_context[row.key]=(bar_roles[row.key[:2]],held_measure(controlled['theory'],row.voice.voice_id,row.key[1]))
            structural[row.key]=row.key[2] in strong or row.key[2]==row.harmony.anchor.onset
    if development:
        # Actual attack ordinals belong to their source section, never a page.
        from score_data_generator.core.wire import json_value
        form=json_value(grammar_policy.section_form);ordinals={}
        from score_data_generator.notation.phrase_texture import support_motives
        support = support_motives(controlled['development'],form)
        for row in rows:
            if row.voice.role!='support':continue
            sec=next(s for s in controlled['sections'] if s['start_measure']<=row.key[1]<s['start_measure']+s['measure_count'])
            identity,motive = support.get(row.key[:2],
                (sec['section_id'],form['motives']['develop_'+sec['section_id']]))
            key=row.voice.voice_id,identity;ordinal=ordinals.get(key,0)
            ordinals[key]=ordinal+int(not role_motion or structural[row.key])
            state=_state(states,row.voice.semantic_staff_id,row.key[1],row.key[2])
            tonic=(4*state.concert_key_fifths+(5 if state.key_mode=='minor' else 0))%7
            response_targets[row.key]=(tonic+motive[ordinal%len(motive)],
                motive[ordinal%len(motive)]-motive[(ordinal-1)%len(motive)] if ordinal else None)
    # Input-bound static predicates are identical for every history reaching
    # this row. Keep candidate indices and every transition/count unchanged.
    melody_allowed={}
    from score_data_generator.notation.phrase_texture import mobile_register
    from score_data_generator.notation.accompaniment_patterns import piano_spacing, occupancy_key
    use_spacing = getattr(texture,'planned_textures',False) and mobile_register(controlled)
    piano_costs, occupancy = {}, {}
    spans = {(span.voice_id,span.measure_index,at):span for span in schedule
             if span.voice_id==texture.accompaniment_voice
             for at,_ in _sounding_cells(span,span.cells)} if use_spacing else {}
    from score_data_generator.notation.role_motion import future_history_domains,canonical_history
    if role_motion:
        history_layers=[{
            row.voice.voice_id+':'+lane:(frozenset(p[0] for c in row.domain
                for name,_,p in c.leaves if name==lane),role_context[row.key][1])
            for row in group for lane in {name for c in row.domain for name,_,_ in c.leaves}}
            for group in groups]
        future_history=future_history_domains(history_layers)
        from functools import lru_cache
        history_edge=lru_cache(maxsize=8192)(history_edge)
        raw_resolution=resolution_valid
        @lru_cache(maxsize=4096)
        def role_resolution(a,b,before,after):
            return raw_resolution(a,b,contexts[before],contexts[after])
        if len(parts)>1 or form_graph(controlled):
            for row in rows:
                if not requires_melody_ceiling(policy, row.voice.role, row.part.instrument_id):
                    continue
                if use_spacing and row.voice.role == 'broken_chord':
                    if texture.pattern_at(row.key[1],row.key[2]) == 'voiced_arpeggio':
                        _, order, sounding = _arpeggio_cells(texture, spans[row.key], row.voice, len(row.domain[0].pitches))
                        occupancy[row.key] = tuple(zip(order,(d for _,d in sounding),strict=True))
                    melody_allowed[row.key], piano_costs[row.key] = piano_spacing(
                        tuple(tuple(p[0] for p in c.pitches) for c in row.domain),
                        row.start, row.end, melody, occupancy.get(row.key, ()))
                    continue
                ceiling=min((min(v) for a,b,v in melody if a<row.end and row.start<b),default=None)
                melody_allowed[row.key]=tuple(ceiling is None or max(c.pitches)[0]<ceiling for c in row.domain)
    suffix_masks={}
    if selection_mode is not None and role_motion and joint_members_selected(controlled):
        masks=monophonic_suffix_masks(tuple((row.voice.voice_id,row.start,row.role,
            row.harmony.harmony_id,tuple(c.leaves for c in row.domain),
            melody_allowed.get(row.key,(True,)*len(row.domain))) for row in rows),contexts)
        suffix_masks={row.key:mask for row,mask in zip(rows,masks,strict=True)}
        if policy.get('arrangement_order')=='instrumental_roles':
            future_history=future_history_domains(history_layers,policy=policy,candidate_layers=[{
                row.voice.voice_id+':'+lane:(frozenset(p[0] for i,c in enumerate(row.domain)
                    if i in suffix_masks[row.key] for name,_,p in c.leaves if name==lane),
                    role_context[row.key][1])+((row.end-row.start,) if all(
                        any(name==lane for name,_,_ in c.leaves) for c in row.domain) else ())
                for row in group for lane in {name for c in row.domain for name,_,_ in c.leaves}}
                for group in groups])
    # solve visits all candidates for one immutable state contiguously. Retain
    # only that state's read-only context; every edge still owns fresh updates.
    context_state=object();context_layer=None
    context_previous=context_active=context_rows=None
    context_cost_key=None
    profile_layer=None;profile_rows=None
    cost_memo=BoundedTransitionCost(roles) if search_profile is not None else None
    attack_keys={}
    lane_value=None;canonicalize=None
    rejected_layer=None;rejected_counts={};rejected_edges=[]
    def rejected(reason,state,selection,layer,*detail):
        nonlocal rejected_layer
        if observer is not None:
            if rejected_layer!=layer:
                rejected_layer=layer;rejected_counts.clear();rejected_edges.clear()
            rejected_counts[reason]=rejected_counts.get(reason,0)+1
            if len(rejected_edges)<16:
                # Retain immutable graph inputs only; serialize solely if the
                # complete frontier is infeasible. This is not a retry path.
                rejected_edges.append((reason,state,selection,detail))
        return None
    def solve_observed(*args,**kwargs):
        try:
            if selection_mode is not None:
                from score_data_generator.notation.path_sampling import sample_paths, role_edge_storage
                kwargs.pop('dominance',None)
                return sample_paths(*args,law=sampling_laws[0],layer_laws=sampling_laws,
                    address=sampling_address,storage_profile=role_edge_storage(policy),**kwargs)
            return solve(*args,**kwargs)
        except ValueError as error:
            if str(error) in ('CANDIDATE_GRAPH_NO_PATH','PATH_SAMPLING_NO_PATH') and observer is not None and rejected_layer is not None:
                import json
                from score_data_generator.core.wire import json_value
                group=groups[rejected_layer]
                group_limit=len(group)<=8 and sum(len(r.domain) for r in group)<=32
                intervals=[(a,b,p) for a,b,p in melody if any(a<r.end and r.start<b for r in group)]
                harmony_ids={r.harmony.harmony_id for r in group}
                harmony_ids.update(old[5] for _,state,_,_ in rejected_edges for old in state
                    if tonal and len(old)>5)
                diagnostic=dict(owner='producer_constrained_voicing',event='infeasible_frontier',
                    layer=rejected_layer,time=times[rejected_layer],counts=rejected_counts,
                    recorded_transitions=len(rejected_edges),omitted_transitions=sum(rejected_counts.values())-len(rejected_edges),
                    transitions=[dict(reason=why,state=state[:32],state_omitted=max(0,len(state)-32),
                        selection=choice,detail=detail) for why,state,choice,detail in rejected_edges],
                    decisions=[dict(key=r.key,start=r.start,end=r.end,role=r.role,
                        harmony_id=r.harmony.harmony_id,candidate_count=len(r.domain),
                        candidates=[c.leaves for c in r.domain] if group_limit else None) for r in group[:8]],
                    candidate_details_complete=group_limit,melody=intervals[:32],melody_omitted=max(0,len(intervals)-32),
                    harmonies={identity:contexts[identity] for identity in sorted(harmony_ids)[:32]} if tonal else {})
                error.add_note(json.dumps(json_value(diagnostic),sort_keys=True,separators=(',',':')))
            raise
    def prepare_lane_value(group):
        # Only one layer's rows/context, shared by exact Cartesian combinations.
        # Full old lane, row and leaf choice are in the key: no history is lost.
        from functools import lru_cache
        by_key={row.key:row for row in group}
        @lru_cache(maxsize=8192)
        def value(key,identity,p,old):
            row=by_key[key]
            if old is not None and (row.role!='bass' or contexts[old[5]].get('advanced')) and not role_resolution(
                    old[1:4],p,old[5],row.harmony.harmony_id):
                return None
            memory=();cost=0
            if row.voice.role in ('support','bass'):
                phrase_role,held=role_context[key]
                remembered,cost=history_edge(old,p,row.end-row.start,phrase_role,held=held)
                memory=(remembered,)
            return (identity,*p,row.end,row.harmony.harmony_id,*memory),cost
        return value
    def advance(state,selection,layer):
        nonlocal context_state,context_layer,context_previous,context_active,context_rows
        nonlocal profile_layer,profile_rows,context_cost_key
        nonlocal lane_value,canonicalize
        group=groups[layer];time=times[layer]
        if suffix_masks and any(choice not in suffix_masks[row.key]
                for row,choice in zip(group,selection,strict=True)):
            return None
        if search_profile is not None and profile_layer!=layer:
            profile_rows=_profile_row_data(group)
            profile_layer=layer
            attack_keys.clear()
            if role_motion:
                from score_data_generator.notation.role_motion import layer_history_canonicalizer
                lane_value=prepare_lane_value(group)
                canonicalize=layer_history_canonicalizer(future_history[layer])
        if state is not context_state or layer!=context_layer:
            context_previous={r[0]:r[1:4] for r in state}
            context_active={r[0]:r for r in state if r[4]>time}
            context_rows={r[0]:r for r in state}
            context_state,context_layer=state,layer
            if cost_memo is not None:context_cost_key=cost_memo.previous(context_previous)
        previous=context_previous;active=context_active
        updated=context_rows.copy();attack={};role_cost=0
        for row,choice in zip(group,selection,strict=True):
            c=row.domain[choice]
            if row.key in answer_endings:
                # These full-chord attacks own the same lanes throughout the
                # reply. Check their sounding upper line before accepting an edge.
                previous_top = max(previous[row.voice.voice_id + ':' + lane][0]
                    for lane, _, _ in c.leaves)
                goal = answer_endings[row.key]
                delta = max(p[0] for p in c.pitches) - previous_top
                if (goal == 'bass_anchor' and c.leaves[0][1] != 1
                        or goal == 'common_tone' and delta != 0
                        or type(goal) is int and delta * goal <= 0):
                    return rejected('phrase_answer_ending',state,selection,layer,row.key)
            static=profile_rows.get(row.key) if search_profile is not None else None
            leaf_rows=(static[1][choice][0] if static is not None else
                ((row.voice.voice_id+':'+lane,p) for lane,_,p in c.leaves))
            for identity,p in leaf_rows:
                if identity in active:raise ValueError('CONSTRAINED_LANE_OVERLAPPING_ATTACK')
                if lane_value is not None:
                    value=lane_value(row.key,identity,p,updated.get(identity))
                    if value is None:return rejected('tonal_resolution',state,selection,layer,
                        row.key,identity,updated.get(identity),p,row.harmony.harmony_id)
                    updated[identity],cost=value
                    role_cost+=cost;attack[identity]=p
                    continue
                if tonal and identity in updated and (row.role!='bass' or contexts[updated[identity][5]].get('advanced')) and not (
                        role_resolution(previous[identity],p,updated[identity][5],row.harmony.harmony_id) if role_motion else resolution_valid(
                        previous[identity],p,contexts[updated[identity][5]],contexts[row.harmony.harmony_id])):
                    return rejected('tonal_resolution',state,selection,layer,
                        row.key,identity,updated.get(identity),p,row.harmony.harmony_id)
                memory=()
                if role_motion and row.voice.role in ('support','bass'):
                    phrase_role,held=role_context[row.key]
                    value,cost=history_edge(updated.get(identity),p,static[0] if static is not None else row.end-row.start,phrase_role,held=held)
                    memory=(value,);role_cost+=cost
                updated[identity]=(identity,*p,row.end,*((row.harmony.harmony_id,) if tonal else ()),*memory);attack[identity]=p
            if role_motion:
                if row.key in melody_allowed and not melody_allowed[row.key][choice]:
                    return rejected('melody_ceiling',state,selection,layer,row.key,c.pitches)
                if row.key in piano_costs:
                    role_cost += piano_costs[row.key][choice]
            elif (len(parts)>1 or form_graph(controlled)) and requires_melody_ceiling(
                    policy, row.voice.role, row.part.instrument_id):
                for start,end,values in melody:
                    if start<row.end and row.start<end and max(c.pitches)[0]>=min(values):
                        return rejected('melody_ceiling',state,selection,layer,row.key,c.pitches,start,end,values)
        sounding=[r for lane,r in updated.items() if lane in active or lane in attack]
        bass=[r[1] for r in sounding if roles[r[0]]=='bass'];comp=[r[1] for r in sounding if roles[r[0]]=='accompaniment']
        if bass and comp and max(bass)>=min(comp):
            return rejected('bass_accompaniment_order',state,selection,layer,tuple(bass),tuple(comp))
        if strict:
            from score_data_generator.notation.strict_voices import valid,goal
            current={r[0]:r[1:4] for r in sounding}
            harmony=contexts[group[0].harmony.harmony_id]
            before=contexts[state[0][5]] if state else None
            if not valid(previous,current,harmony,before=before,
                    soprano_goal=goal(controlled['theory'],harmony['harmony_ref'])):
                return rejected('strict_voice_contract',state,selection,layer,current)
        if cost_memo is None:
            delta=transition_cost(previous,attack,roles)
        else:
            attack_key=attack_keys.get(selection)
            if attack_key is None:
                attack_key=cost_memo.current(attack)
                if len(attack_keys)<cost_memo.max_entries:attack_keys[selection]=attack_key
            delta=cost_memo(context_cost_key,attack_key)
        if delta is None:return rejected('transition_cost_hard_contract',state,selection,layer,attack)
        delta+=role_cost
        for row,choice in zip(group,selection,strict=True):
            if row.key in response_targets:
                from score_data_generator.notation.music_development import motive_cost
                target,motion=response_targets[row.key];c=row.domain[choice]
                static=profile_rows.get(row.key) if search_profile is not None else None
                pitches=static[1][choice][1] if static is not None else c.pitches
                lane=static[1][choice][0][0][0] if static is not None else row.voice.voice_id+':'+c.leaves[0][0]
                if role_motion:
                    distance=abs((pitches[0][1]-target+3)%7-3)
                    delta+=(motive_cost(pitches[0],target,previous.get(lane),motion)
                        if structural[row.key] else 2*distance)
                else:
                    delta+=motive_cost(pitches[0],target,previous.get(lane),motion)
        state=tuple(sorted(updated.values()))
        # This is suffix equivalence, not optimizer dominance: erased terms
        # cannot affect the next attack's cost or state in its declared domain.
        # Incoming edges and their different prefix masses remain separate.
        return (canonicalize(state) if canonicalize is not None else
            canonical_history(state,future_history[layer]) if role_motion else state),delta
    from score_data_generator.notation.musical_variety import GRAPH_LIMITS
    from score_data_generator.notation.role_motion import history_key,history_leq,_same_key_history_leq
    # solve only compares immutable states in one exact history-key bucket.
    bucket_leq=_same_key_history_leq if search_profile is not None else history_leq
    initial=();dominance=(history_key,bucket_leq)
    if tonal and (selection_mode is not None or (
            (controlled or {}).get('policy',{}).get('policy_id')=='rule-sampled-varied-tonal-music-v4' and any(
                h.get('advanced') or h.get('tendency_arrival') for h in contexts.values()))):
        from score_data_generator.notation.tonal_coverage import prepare, bind_attack_coverage
        heard={}
        statement={}
        for key,values in frozen.items():
            voice=voice_by[key[0]];part=part_by[voice.part_id]
            h=next(h for h in harmonies if h.anchor.measure_index==key[1]
                and h.anchor.onset<=key[2]<h.anchor.onset+h.duration)
            for p in values:
                dia=7*p.octave+'cdefgab'.index(p.step)+part.transposition_diatonic
                natural=pitch('cdefgab'[dia%7],dia//7,0)[0]
                heard.setdefault(h.harmony_id,[]).append((p.midi+part.transposition_semitones,dia,
                    p.midi+part.transposition_semitones-natural))
                if voice.role == 'melody' and len(values) == 1:
                    statement[key] = heard[h.harmony_id][-1]
        if suffix_masks and policy.get('arrangement_order') == 'instrumental_roles':
            from score_data_generator.notation.phrase_transfer import reserve_transfer
            reserve_transfer(controlled, contexts, heard, statement,
                ((r.key,r.start,r.end,r.voice.role,r.harmony.harmony_id,r.domain) for r in rows),
                suffix_masks)
        coverage,cover=prepare(contexts,heard,[{r.harmony.harmony_id for r in g} for g in groups])
        if role_motion and search_profile is not None and selection_mode is not None:
            from score_data_generator.notation.tonal_coverage import impossible_interval
            def options():
                for group in groups:
                    for row in group:
                        mask=suffix_masks.get(row.key)
                        yield row.harmony.harmony_id, (c.pitches for i,c in enumerate(row.domain)
                                                     if mask is None or i in mask)
            missing=impossible_interval(contexts,heard,options())
            if missing is not None:
                if observer is not None:
                    observer(dict(owner='producer_constrained_voicing', event='infeasible_coverage',
                                  harmony_id=missing))
                raise ValueError('PATH_SAMPLING_NO_PATH')
        original=advance
        def attack_map(layer, selection):
            attacks={}
            for row,choice in zip(groups[layer],selection,strict=True):
                attacks.setdefault(row.harmony.harmony_id,[]).extend(row.domain[choice].pitches)
            return attacks
        cover_attack = bind_attack_coverage(cover, attack_map, enabled=search_profile is not None)
        def advance(state,selection,layer):
            lanes,coverage=state
            covered=cover_attack(layer,selection,coverage)
            if covered is None:
                return rejected('tonal_coverage',lanes,selection,layer,coverage,
                    attack_map(layer,selection) if observer is not None and (
                        rejected_layer!=layer or len(rejected_edges)<16) else {})
            value=original(lanes,selection,layer)
            return None if value is None else ((value[0],covered),value[1])
        initial=((),coverage)
        instrumental = policy.get('arrangement_order') == 'instrumental_roles'
        if role_motion and search_profile and selection_mode and not instrumental and not strict:
            from score_data_generator.notation.role_motion import factor_timed_attacks
            advance = factor_timed_attacks(advance,
                (((row.voice.voice_id, row.domain) for row in group) for group in groups),
                times, roles, future_history)
        if role_motion and search_profile and selection_mode and (instrumental or 'free' in sampling_laws):
            from score_data_generator.notation.role_motion import factor_repetition_memory
            advance=factor_repetition_memory(advance, (
                ((row.voice.voice_id,row.voice.role,row.end-row.start,role_context[row.key],row.domain)
                 for row in group) for group in groups),future_history,suffix_only=not instrumental)
        dominance=(lambda s:(history_key(s[0]),s[1]),lambda a,b:a[1]==b[1] and bucket_leq(a[0],b[0]))
    if search_profile is None:
        result=solve_observed(tuple(layers),initial,advance,**({
            'limits':GRAPH_LIMITS,'dominance':dominance} if role_motion else {}))
    else:
        # All formal allocation inputs are retained. No source-ID stripping or
        # partial musical fingerprint is used. The result contains indices and
        # exact graph counts only; current typed rows bind those indices below.
        from score_data_generator.core.wire import json_value
        from score_data_generator.dataset.validation_session import operation_computation_result
        from score_data_generator.notation.graph_profiles import current_observer, profile_limits
        from .candidate_graph import CandidateGraphResult
        problem=json_value(dict(policy=policy,harmony_policy=harmony_policy,
            continuity=_continuity_graph_inputs(continuity),
            voices=voices,parts=parts,measures=measures,states=states,harmonies=harmonies,
            phrases=phrases,schedule=schedule,passings=passings,grammar_policy=grammar_policy,
            register_plan=register_plan,controlled=controlled))
        if piano_costs:
            problem['piano_occupancy'] = occupancy_key(occupancy)
        observer=current_observer()
        if observer is not None:
            observer(dict(owner='producer',event='computation_lookup',search_profile=search_profile,
                bounds=profile_limits(search_profile),checked_transitions=0,legal_transitions=0,total_states=0))
        def compute_graph():
            result = solve_observed(tuple(layers),initial,advance,
                search_profile=search_profile,dominance=dominance)
            if selection_mode is not None:
                from score_data_generator.notation.path_sampling import result_mapping
                return result_mapping(result, policy=policy)
            return json_value(result)
        value,reused=operation_computation_result('producer_constrained_voicing_graph',
            'exact_formal_sampling_inputs_v1' if selection_mode is not None else 'exact_formal_allocation_inputs_v1',problem,compute_graph)
        if selection_mode is not None:
            from score_data_generator.notation.path_sampling import PathSamplingResult, result_values
            result=_wire_value(PathSamplingResult,result_values(value,policy=policy),'voicing.sampling')
        else:
            result=CandidateGraphResult(tuple(value['path']),value['total_cost'],tuple(value['layer_state_counts']),
                value['total_states'],value['checked_transitions'],value['legal_transitions'])
        if reused and observer is not None:
            observer(dict(owner='producer',event='computation_reuse',search_profile=search_profile,
                bounds=profile_limits(search_profile),checked_transitions=0,legal_transitions=0,total_states=0,
                reused_checked_transitions=result.checked_transitions,reused_legal_transitions=result.legal_transitions,
                reused_total_states=result.total_states,reused_layer_state_counts=result.layer_state_counts,
                total_cost=result.total_cost,cache_authority='operation-local-producer-calculation'))
    chosen=[];pitches=dict(frozen)
    for group,layer,path in zip(groups,layers,result.path,strict=True):
        for row,index_ in zip(group,layer[path],strict=True):
            candidate=row.domain[index_];chosen.append((row,candidate))
            pitches[row.key]=tuple(_written(p,row.part) for p in candidate.pitches)
    return Allocation(policy,pitches,tuple(chosen),passings,result)
