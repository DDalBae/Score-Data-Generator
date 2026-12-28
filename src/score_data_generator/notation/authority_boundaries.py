"""Pre-event obligations between functional, line and field section authorities.

Uses the common finite tonal grammar and material slots. There is no event
composer here: the ordinary Cell, tie, pitch-spelling and resource owners
materialize these same declared obligations.
"""
from dataclasses import replace
from fractions import Fraction

from score_data_generator.contracts.composition_strategy import (
    StrategyHarmony, StrategyBoundary, StrategyRhythmSlot)
from .tonal_grammar import degree_path, diatonic_recipe, scale_spell, FUNCTIONS


def normalize_tonal_context(value):
    """Use the existing key-change value contract, without a second key owner."""
    from copy import deepcopy
    if (type(value) is not dict or set(value) != {'mode', 'minor_policy', 'key_changes'}
            or type(value['key_changes']) is not list
            or any(type(row) is not dict or set(row) != {'measure_index', 'concert_fifths', 'mode', 'minor_policy'}
                for row in value['key_changes'])):
        raise ValueError('STRATEGY_TONAL_CONTEXT_FIELDS')
    from .tonal_context import validate_route
    validate_route({**value, 'tonal_context': {'policy_id': 'tonal-sections-v3', 'modulations': []}}, 0, 32)
    return deepcopy(value)


def typed_tonal_context(value):
    if value is None:
        return None
    from score_data_generator.contracts.composition_strategy import StrategyTonalContext, StrategyKeyChange
    value = normalize_tonal_context(value)
    return StrategyTonalContext(value['mode'], value['minor_policy'],
        tuple(StrategyKeyChange(**row) for row in value['key_changes']))


def tonal_at(selection, fifths, measure):
    from score_data_generator.contracts.composition_strategy import plan_mapping
    context = selection.get('tonal_context') if type(selection) is dict else selection.tonal_context
    if context is None:
        return fifths, 'major', 'natural'
    context = plan_mapping(context)
    from .advanced_tonality import active_key
    return active_key((fifths, context['mode'], context['minor_policy']), context['key_changes'], measure)


def apply_tonal_states(identity, selection, parts, measures, states):
    """Compose tonal changes with real meter/clef/instrument chronology."""
    context = selection.get('tonal_context')
    if context is None:
        return states
    from .tonal_context import validate_route
    validate_route({**context, 'tonal_context': {'policy_id': 'tonal-sections-v3', 'modulations': []}},
        states[0].concert_key_fifths, len(measures))
    result = []
    for staff in dict.fromkeys(s.staff_id for s in states):
        local = sorted((s for s in states if s.staff_id == staff), key=lambda s: (s.measure_index, s.onset))
        original = {(s.measure_index, s.onset): s for s in local}
        positions = sorted(set(original) | {(r['measure_index'], Fraction(0)) for r in context['key_changes']})
        for bar, onset in positions:
            current = max((s for s in local if (s.measure_index, s.onset) <= (bar, onset)),
                key=lambda s: (s.measure_index, s.onset))
            fifths, mode, minor = tonal_at(selection, local[0].concert_key_fifths, bar)
            if current.clef_shape == 'perc':
                fifths, mode, minor = 0, 'major', 'natural'
            fields = dict(concert_key_fifths=fifths, key_mode=mode, minor_policy=minor,
                key_fifths=fifths-(7*current.transposition_semitones-12*current.transposition_diatonic))
            if (bar, onset) not in original:
                fields.update(state_id=f'state_{identity}_{staff}_tonal_m{bar:03}', measure_index=bar, onset=onset)
            result.append(replace(current, **fields))
    return tuple(result)


def selected(sections):
    return any(s.pitch_authority == 'functional' for s in sections)


def transitions(sections):
    return tuple((a,b) for a,b in zip(sections,sections[1:])
        if a.pitch_authority != b.pitch_authority
        and 'functional' in (a.pitch_authority,b.pitch_authority))


def pitch_classes(fifths, mode='major', minor='natural'):
    tonic=(4*fifths+(5 if mode=='minor' else 0))%7
    # Dominant tendency uses the functional leading tone even in natural
    # minor, matching diatonic_recipe; melodic direction remains separate.
    return tuple(scale_spell(28+tonic+i,fifths,mode,'harmonic' if mode=='minor' else minor)[0]%12 for i in range(7))


def field_requirements(sections, fifths, selection=None, *, interval=None):
    """Reserve only the boundary tones whose actual bar lies in this field."""
    result={}
    for left,right in transitions(sections):
        context = tonal_at(selection or {}, fifths, left.end_measure if left.pitch_authority=='functional' else right.start_measure)
        scale=pitch_classes(*context)
        if left.pitch_authority=='sonority_process_first' and (
                interval is None or interval[0] <= left.end_measure <= interval[1]):
            result.setdefault(left.section_id,set()).update((scale[6],scale[3]))
        if right.pitch_authority=='sonority_process_first' and (
                interval is None or interval[0] <= right.start_measure <= interval[1]):
            result.setdefault(right.section_id,set()).update((scale[0],scale[2]))
    return result


def _episode_pick(mode, seed, section_id, *path, values, costs):
    from .composition_strategy import POLICY
    from .selection_law import laws_for, draw
    law, = laws_for(mode or 'context_weighted', seed, 'harmonic_section', (section_id,))
    return draw(law, [POLICY, seed, *path], values, costs=costs)


def _functional_route(selection, seed, identity, length, *, incoming, outgoing, previous):
    """A boundary owns its tendency notes, not necessarily the same two roots."""
    from .tonal_grammar import TRANSITIONS
    mode = selection.get('selection_mode')
    def choose(*path, values, costs):
        return _episode_pick(mode, seed, identity, *path, values=values, costs=costs)

    if selection.get('development_scope') == 'independent':
        # Incoming tonic and mediant can resolve over I or vi. V7 and vii°
        # both supply the leading tone and fourth required at the other end.
        starts = (1, 6) if incoming else TRANSITIONS[previous] if previous else (1, 3, 4, 6)
        ends = ((5,), (7,)) if outgoing else ((5, 1), (4, 1), (5, 6), (2, 5))
        pairs = []
        for end in ends:
            if len(end) == length:
                if end[0] in starts:
                    pairs.append((end[0], end[1:]))
                continue
            reachable = {end[0]}
            for _ in range(length-len(end)):
                reachable = {d for d, next_ in TRANSITIONS.items() if reachable.intersection(next_)}
            pairs.extend((start, end) for start in starts if start in reachable)
        if not pairs:
            # A two-slot incoming resolution may leave room for only one
            # closing degree. Keep the resolution and an admitted successor.
            pairs = [(d, (e,)) for d in starts for e in TRANSITIONS[d] if e in (1, 5)]
        # Multiplicity of an approach is not extra evidence for a starting
        # degree. Choose first among feasible roots, then among their goals.
        starts = tuple(dict.fromkeys(d for d,_ in pairs))
        first = choose('functional_entry', identity, values=starts,
                       costs=[3*int(d != 1) + 5*int(d == previous) for d in starts])
        ends = tuple(dict.fromkeys(path for d,path in pairs if d==first))
        arrivals = tuple(dict.fromkeys(path[-1] for path in ends))
        goal = choose('functional_destination', identity, values=arrivals,
                      costs=[2*int(d not in (1, 5)) for d in arrivals])
        terminals = tuple(t for t in ends if t[-1]==goal)
        terminal = choose('functional_approach', identity, values=terminals, costs=None)
    else:
        first = 1
        terminal = (5,) if outgoing else (5, 1) if length >= 3 else (1,)
    return (first, *degree_path(length-1, previous=first, terminal=terminal,
        select=lambda i,legal,prior:choose('functional',identity,i,values=legal,
                                           costs=[3*(d==prior) for d in legal])))


def harmonic_intervals(sections, metric, seed, fifths, selection=None):
    from .composition_strategy import pick
    if type(fifths) is not int or not -7<=fifths<=7:
        raise ValueError('STRATEGY_FUNCTIONAL_KEY_CONTEXT')
    from .tonal_grammar import harmonic_pace
    changing = (selection or {}).get('development_scope') == 'independent'
    if changing:
        def rhythm(start,tag,choices,costs):
            return _episode_pick(selection.get('selection_mode'),seed,('time',start),
                                 'harmonic_clock',start,tag,values=choices,costs=costs)
        clock = harmonic_pace(len(metric),int(selection.get('difficulty','D3')[1]),pick=rhythm)
    result=[]
    for index,section in enumerate(sections):
        if section.pitch_authority!='functional':continue
        length=section.end_measure-section.start_measure+1
        if length<2:raise ValueError('STRATEGY_FUNCTIONAL_SECTION_TOO_SHORT')
        from .music_complexity import for_difficulty
        complexity = for_difficulty((selection or {}).get('difficulty', 'D3'))
        intervals=[]
        for bar in range(section.start_measure, section.end_measure+1):
            row=metric[bar-1]
            room = (complexity.category != 'simple' and bar not in (section.start_measure,section.end_measure)
                    and len(row.group_intervals)>1)
            split = room and (clock[bar-1][1] if changing else
                pick(seed,'harmonic_rhythm',section.section_id,bar,values=(False,True)))
            midpoint = row.group_intervals[len(row.group_intervals)//2][0] if split else row.duration
            if split and (selection or {}).get('development_scope') == 'independent':
                # A harmonic turn may anticipate or trail the centre, but
                # only at an actual group boundary of this particular bar.
                onsets = tuple(a for a, _ in row.group_intervals[1:])
                midpoint = _episode_pick(selection.get('selection_mode'), seed, ('time',clock[bar-1][0]),
                    'turn_position', bar, values=onsets,
                    costs=[int(8*abs(row.duration-2*t)) for t in onsets])
            intervals.append((bar,Fraction(0),midpoint))
            if split: intervals.append((bar,midpoint,row.duration-midpoint))
        outgoing=index+1<len(sections) and sections[index+1].pitch_authority!='functional'
        incoming = index > 0 and sections[index-1].pitch_authority != 'functional'
        degrees = _functional_route(selection or {}, seed, section.section_id, len(intervals),
            incoming=incoming, outgoing=outgoing,
            previous=result[-1].degree if index and not incoming else None)
        for i,(degree,(bar,onset,duration)) in enumerate(zip(degrees,intervals,strict=True)):
            local,mode,minor=tonal_at(selection or {},fifths,bar)
            seventh=outgoing and i==len(intervals)-1 and degree==5
            recipe,alter=diatonic_recipe(degree,fifths=local,mode=mode,minor=minor,seventh=seventh)
            tonic=(4*local+(5 if mode=='minor' else 0))%7; root=scale_spell(28+tonic+degree-1,local,mode,minor)
            from .structured_harmony import BASE_DEGREES
            if recipe['degrees'] or recipe['quality'] not in BASE_DEGREES:
                raise ValueError('STRATEGY_FUNCTIONAL_RECIPE')
            pcs=tuple((root[0]+alter+n)%12 for _,n in BASE_DEGREES[recipe['quality']])
            result.append(StrategyHarmony(section.section_id,bar,duration,
                degree,FUNCTIONS[degree],pcs,'cdefgab'[root[1]%7],root[2]+alter,recipe['quality'],
                onset=onset,concert_fifths=local,mode=mode,minor_policy=minor))
    return tuple(result)


def entry_offset(plan, section, metric):
    if not plan.harmonic_intervals:return Fraction(0)
    if any(b.section_id==section.section_id for _,b in transitions(plan.sections)):
        capacity=min(metric[section.start_measure-2].duration/4,
            metric[section.start_measure-1].duration/4)
        # A compound/short meter can yield e.g. 3/32 at duration/4. That
        # capacity is not itself an admitted attack unit. Reserve the largest
        # exact ordinary unit that fits, without rounding or changing the meter.
        unit=next((u for u in (Fraction(1,8),Fraction(1,16),Fraction(1,32))
            if u<=capacity),None)
        if unit is None:raise ValueError('STRATEGY_BOUNDARY_METRIC_RESOURCE')
        return 2*unit
    return Fraction(0)


def reserve(plan, metric, voices, parts):
    """Reserve exact preparation, carry and resolution before motif allocation."""
    from .composition_strategy import pick
    from .strategy_materials import placement_domain
    from .ensemble_strategy import available, rule_at
    from score_data_generator.contracts.composition_strategy import StrategyPlacement
    if not plan.harmonic_intervals:return (),()
    boundaries=[]; slots=[]
    for left,right in transitions(plan.sections):
        bar=right.start_measure
        fifths,mode,minor=tonal_at(plan.selection,plan.concert_fifths,
            left.end_measure if left.pitch_authority=='functional' else bar)
        scale=pitch_classes(fifths,mode,minor)
        unit=entry_offset(plan,right,metric)/2
        if unit not in (Fraction(1,8),Fraction(1,16),Fraction(1,32)):
            raise ValueError('STRATEGY_BOUNDARY_METRIC_RESOURCE')
        eligible=[]
        for line in plan.lines:
            voice=next(v for v in voices if v.voice_id==line.voice_id)
            part=next(p for p in parts if p.part_id==voice.part_id)
            spans=((bar-1,metric[bar-2].duration-unit),(bar,Fraction(0)),(bar,unit))
            if not all(available(plan,line.voice_id,m,onset,unit) for m,onset in spans):
                continue
            before=placement_domain(plan,StrategyPlacement('','',line.voice_id,bar-1,metric[bar-2].duration-unit,0))
            after=placement_domain(plan,StrategyPlacement('','',line.voice_id,bar,Fraction(0),0))
            candidates=[]
            for kind,pc,target_pc in (('leading_resolution',scale[6],scale[0]),
                    ('prepared_seventh_resolution',scale[3],scale[2])):
                step=(target_pc-pc)%12 if kind=='leading_resolution' else -((pc-target_pc)%12)
                candidates.extend((kind,p,step) for p in before if p%12==pc and p+step in after
                    and line.sounding_min<=p<=line.sounding_max
                    and (line.allowed_pitches is None or p in line.allowed_pitches))
            if candidates:
                eligible.append((line,voice,part,tuple(candidates)))
        # Exact two-bit reachability reserves both witnesses when distinct
        # eligible voices can realize them. It never invents an attack in an
        # inactive, released or copied voice to fill a theory quota.
        bit={'leading_resolution':1,'prepared_seventh_resolution':2}
        suffix=[set() for _ in range(len(eligible)+1)];suffix[-1]={0}
        for index in range(len(eligible)-1,-1,-1):
            suffix[index]={bit[kind]|mask for kind,_,_ in eligible[index][3] for mask in suffix[index+1]}
        required=3 if 3 in suffix[0] else 0
        represented=set();coverage=0;local=[]
        for index,(line,voice,part,candidates) in enumerate(eligible):
            candidates=tuple(c for c in candidates if any(
                (coverage|bit[c[0]]|future)&required==required for future in suffix[index+1]))
            # All selected tendency voices own actual preparation and arrival;
            # list position no longer assigns the tendency or discards a voice.
            kind,pitch,step=_episode_pick(plan.selection.selection_mode,plan.component_seed,
                left.section_id if left.pitch_authority=='functional' else right.section_id,
                'boundary',left.section_id,right.section_id,line.voice_id,
                values=tuple(candidates),costs=[abs(p-line.center)+(12 if kind in represented else 0)
                    for kind,p,step in candidates])
            represented.add(kind)
            coverage|=bit[kind]
            resolution=pitch+step; arrival=resolution if kind=='leading_resolution' else pitch
            boundary=StrategyBoundary('boundary_'+left.section_id+'_'+right.section_id+'_'+line.voice_id,
                left.section_id,right.section_id,left.pitch_authority,right.pitch_authority,
                line.voice_id,voice.part_id,part.instrument_id,bar-1,metric[bar-2].duration-unit,
                bar,unit,kind,pitch,arrival,resolution,resolution%12,metric[bar-1].meter[0],
                metric[bar-1].meter[1],tuple(metric[bar-1].beat_groups),'material_'+right.section_id,
                preparation_pitch_class=pitch%12,resolution_step=step,
                concert_fifths=fifths,mode=mode,minor_policy=minor)
            boundaries.append(boundary)
            local.append(boundary)
            slots.extend((StrategyRhythmSlot(line.voice_id,bar-1,boundary.preparation_onset,unit,False,required_sounding_pitch=pitch),
                StrategyRhythmSlot(line.voice_id,bar,Fraction(0),unit,False,required_sounding_pitch=arrival),
                StrategyRhythmSlot(line.voice_id,bar,unit,unit,False,required_sounding_pitch=resolution)))
        # A stable unison is a reference to one existing decision. Its fresh
        # event/note owners retain the same tie and resolution, without a new
        # pitch draw or rhythm reservation. bind_unison_slots supplies carriers.
        for _ in range(len(plan.lines)):
            added=False
            for line in plan.lines:
                if any(b.voice_id==line.voice_id for b in local):continue
                rules=[rule_at(plan,line.voice_id,m) for m in (bar-1,bar)]
                if (any(r is None or r.mode!='unison' for r in rules)
                        or rules[0].source_voice_id!=rules[1].source_voice_id):continue
                owner=next((b for b in local if b.voice_id==rules[0].source_voice_id),None)
                if owner is None:continue
                voice=next(v for v in voices if v.voice_id==line.voice_id)
                part=next(p for p in parts if p.part_id==voice.part_id)
                copied=replace(owner,boundary_id='boundary_'+left.section_id+'_'+right.section_id+'_'+line.voice_id,
                    voice_id=line.voice_id,part_id=voice.part_id,instrument_id=part.instrument_id,
                    source_voice_id=owner.voice_id)
                local.append(copied);boundaries.append(copied);added=True
            if not added:break
    return tuple(boundaries),tuple(slots)


def matches_section_harmony(harmony, intervals):
    """A nonbasic spelling/quality must belong to its exact functional interval."""
    from score_data_generator.contracts.composition_strategy import plan_mapping
    row = plan_mapping(harmony)
    if (row['scope'] != 'global' or row['bass_step'] is not None or row['bass_alter'] != 0):
        return False
    anchor = row['anchor']
    for candidate in intervals or ():
        h = plan_mapping(candidate)
        if (h['measure_index'], h['onset'], h['duration']) != (
                anchor['measure_index'], anchor['onset'], row['duration']):
            continue
        if (h['quality'], h['root_step'], h['root_alter']) != (
                row['quality'], row['root_step'], row['root_alter']):
            return False
        fifths, mode, minor, degree = h['concert_fifths'], h['mode'], h['minor_policy'], h['degree']
        recipe, change = diatonic_recipe(degree, fifths=fifths, mode=mode, minor=minor,
            seventh=h['quality'].endswith('7'))
        tonic = (4*fifths + (5 if mode == 'minor' else 0)) % 7
        _, written, alter = scale_spell(28+tonic+degree-1, fifths, mode, minor)
        return (not recipe['degrees'] and recipe['quality'] == row['quality']
            and row['root_step'] == 'cdefgab'[written % 7] and row['root_alter'] == alter + change
            and -2 <= row['root_alter'] <= 2)
    return False


def bind_harmonies(identity, plan, parts, staves, *, display=False):
    from score_data_generator.core.musical import Harmony
    from score_data_generator.core.time_controls import TimeAnchor
    if not plan.harmonic_intervals:
        if display:
            raise ValueError('STAFFED_CHORD_SYMBOLS_REQUIRE_SOURCE_HARMONY')
        return ()
    staff=next(s for s in staves if next(p for p in parts if p.part_id==s.part_id).sound_kind=='pitched')
    return tuple(Harmony(f'h_{identity}_strategy_{row.measure_index:03}_{row.onset.numerator}_{row.onset.denominator}',
        TimeAnchor(row.measure_index,row.onset,part_id=staff.part_id,staff_id=staff.staff_id),
        row.duration,row.root_step,row.root_alter,row.quality,7 if row.quality.endswith('7') else None,
        display=display) for row in plan.harmonic_intervals)


def boundary_ties(plan, events, identity):
    from score_data_generator.core.music_types import Relation
    by={(e.voice_id,e.measure_index,e.onset):e for e in events}
    result=[]
    for row in plan.boundaries or ():
        if row.kind!='prepared_seventh_resolution':continue
        a=by[(row.voice_id,row.preparation_measure,row.preparation_onset)]
        b=by[(row.voice_id,row.measure_index,Fraction(0))]
        if len(a.notes)!=1 or len(b.notes)!=1 or a.notes[0].written_pitch!=b.notes[0].written_pitch:
            raise ValueError('STRATEGY_BOUNDARY_TIED_SPELLING')
        result.append(Relation(f'tie_{identity}_{row.boundary_id}','tie',(a.event_id,b.event_id),
            (a.notes[0].note_id,b.notes[0].note_id),a.semantic_staff_id,row.voice_id))
    return tuple(result)
