"""Materialize the shared strategy plan through ordinary Score event owners."""
from fractions import Fraction

def expression_requirements(parent):
    """Select coverage obligations with the same pre-event material owner.

    This does not compose notes or invoke the renderer. The portable reader
    separately reconstructs the material plan from package-owned inputs.
    """
    from .musical_score import musical_topology
    from score_data_generator.core.wire import json_value
    from score_data_generator.planning.notation_request import notation_for_intent
    from score_data_generator.notation.composition_strategy import plan
    from score_data_generator.notation.composition_strategy import pitch_domains_for_intent
    from score_data_generator.notation.expression_trajectory import required_targets
    intent = parent['intent']
    parts, _, voices, _ = musical_topology(parent['score_id'], parent['family'], intent, parent.get('complexity', 'medium'), notation_for_intent(intent))
    strategy = plan(intent['composition_strategy'], parent['seed'], intent['measure_count'], voices, parts, meter=(intent['meter_count'], intent['meter_unit']), pitch_domains=pitch_domains_for_intent(intent, voices), concert_fifths=intent['concert_fifths'], ensemble_context=intent.get('ensemble_context'), string_setups=intent.get('tablature', {}).get('parts', ()))
    return required_targets(dict(composition_strategy=json_value(strategy), musical_notation=intent['notation'],
        measures=[None] * intent['measure_count'], **({'ensemble_context': {'selection': intent['ensemble_context']}}
            if 'ensemble_context' in intent else {})), intent['targets'])

def build_intent(family, **values):
    from score_data_generator.notation.composition_strategy import normalize, validate_intent
    from score_data_generator.notation.music_features import normalize_selector
    from score_data_generator.core.instrumentation import normalize_instrumentation
    from score_data_generator.planning.page_request import page_policy
    from score_data_generator.planning.notation_request import normalize_notation
    from .musical import normalize_time_controls
    meter = values.pop('meter')
    selection = normalize(values.pop('composition_strategy'))
    instrumentation = values.pop('instrumentation')
    notation = values.pop('notation')
    tablature = values.pop('tablature', None)
    tempo = values.pop('tempo_timeline', None)
    page = page_policy(values.pop('page_layout'))
    composition = values.pop('composition')
    if composition is None:
        raise ValueError('COMPOSITION_STRATEGY_COMPOSABLE_REQUIRED')
    composition = normalize_selector(composition, canonical='harmony_display_selection' in composition, display_explicit=True)
    if notation is not None:
        notation = normalize_notation(notation, family, measure_count=values['measure_count'])
    controls = normalize_time_controls(values.pop('time_controls') or [], measure_count=values['measure_count'], meter=meter, part_count=values['part_count'], notation_profile='musical-notation-v1' if notation is not None else None)
    targets = ['topology:staff_groups', 'music:phrase_plan', *('time:' + c['kind'] for c in controls)]
    if page.get('staffed_chord_symbols') is True:
        targets.append('harmony:timed_symbols')
    if any((c['bpm'] is not None for c in controls)):
        targets.append('time:metronome_glyph')
    if notation is not None:
        targets.extend(notation['targets'])
    from score_data_generator.notation.strategy_navigation import targets as navigation_targets
    targets.extend(navigation_targets(values['navigation']))
    result = dict(schema_version='sdg_musical_intent', **values, meter_count=meter[0], meter_unit=meter[1], composition_strategy=selection, composition=composition, page_layout=page, time_controls=controls, targets=sorted(set(targets)))
    if tempo is not None:
        from score_data_generator.notation.tempo_timeline import normalize_policy, check_controls
        result['tempo_timeline'] = normalize_policy(tempo)
        check_controls(controls, values['measure_count'], result['tempo_timeline'])
    if instrumentation is not None:
        result['instrumentation'] = normalize_instrumentation(instrumentation)
    if notation is not None:
        result['notation'] = notation
    if tablature is not None:
        if 'instrumentation' not in result:
            raise ValueError('PROCEDURAL_STRATEGY_TAB_INSTRUMENTATION_REQUIRED')
        from score_data_generator.core.tablature import normalize_tablature
        result['tablature'] = normalize_tablature(tablature, result['instrumentation'])
    if 'ensemble_context' in result:
        from score_data_generator.notation.ensemble_context import normalize as normalize_ensemble
        result['ensemble_context'] = normalize_ensemble(result['ensemble_context'], instrumentation=result.get('instrumentation'), measure_count=result['measure_count'])
    validate_intent(result, family)
    return result

def allocate(identity, seed, intent, parts, staves, voices, measures, states, *, prepared_strategy=None):
    from dataclasses import replace
    from score_data_generator.notation.composition_strategy import plan, cells
    from score_data_generator.core.music_types import WrittenPitch, Note, NotatedDuration
    from score_data_generator.core.event_types import PitchedEvent, MeasureRest, UnpitchedEvent, UnpitchedHit
    from score_data_generator.contracts.composition_strategy import StrategyPercussionAttack
    from score_data_generator.core.musical import PhrasePlan, PhraseVoice
    from score_data_generator.core.notation import signature_alter
    from .musical_allocation import MusicalEventAllocation
    from .general_grammar import Cell
    from score_data_generator.notation.composition_strategy import pitch_domains_for_intent
    strategy = prepared_strategy if prepared_strategy is not None else plan(intent['composition_strategy'], seed, len(measures), voices, parts, meter=(intent['meter_count'], intent['meter_unit']), pitch_domains=pitch_domains_for_intent(intent, voices), concert_fifths=intent['concert_fifths'], ensemble_context=intent.get('ensemble_context'), string_setups=intent.get('tablature', {}).get('parts', ()))
    from score_data_generator.notation.composition_strategy import spell_chord_pitches, event_spelling_context
    written_context = {v.voice_id: (next((s.key_fifths for s in states if s.staff_id == v.semantic_staff_id)), next((p.transposition_semitones for p in parts if p.part_id == v.part_id))) for v in voices}
    decisions = cells(strategy, len(measures), written_context={k: v for k, v in written_context.items() if k in {l.voice_id for l in strategy.lines}}, string_setups=intent.get('tablature', {}).get('parts', ()))
    if 'tablature' in intent:
        from score_data_generator.notation.instrument_resources import validate_planned_strings
        validate_planned_strings(decisions, strategy, intent['tablature'], voices)
    events = []
    slot_by = {(s.voice_id, s.measure_index, s.onset): s for s in strategy.rhythm_slots}
    durations = {NotatedDuration(base, dots).effective: NotatedDuration(base, dots) for base in (1, 2, 4, 8, 16, 32) for dots in (0, 1)}
    for ordinal, (voice_id, bar, onset, duration, rest, sounding) in enumerate(decisions, 1):
        voice = next((v for v in voices if v.voice_id == voice_id))
        part = next((p for p in parts if p.part_id == voice.part_id))
        if intent.get('ensemble_context'):
            from score_data_generator.core.ensemble_context import effective_part
            part = effective_part(part, intent['ensemble_context'], bar, onset)
        state = max((s for s in states if s.staff_id == voice.semantic_staff_id and (s.measure_index, s.onset) <= (bar, onset)), key=lambda s: (s.measure_index, s.onset))
        full_rest = rest and duration == measures[bar - 1].duration
        slot = slot_by.get((voice_id, bar, onset))
        notated = NotatedDuration(slot.notated_base, tuplet_ratio=slot.tuplet_ratio) if slot is not None and slot.tuplet_ratio is not None else NotatedDuration(1) if full_rest else durations[duration]
        cell = Cell((notated,), rest_indices=(0,) if rest else ())
        event_id = f'e_{identity}_{ordinal:05d}'
        unpitched = part.sound_kind == 'unpitched'
        kind = 'mrest' if full_rest else 'rest' if rest else 'chord' if not unpitched and len(sounding) > 1 else 'note'
        leaves = ()
        if not rest and (not unpitched):
            key, mode, minor = event_spelling_context(strategy, voice_id, bar, onset, state, part)
            spellings = spell_chord_pitches(sounding, key, part.transposition_semitones,
                mode=mode, minor_policy=minor)
            for leaf_index, midi in enumerate(sounding):
                spelling = spellings[leaf_index]
                pitch = WrittenPitch('cdefgab'[spelling[1] % 7], spelling[1] // 7, spelling[2])
                leaves += ((pitch, midi),)
        if unpitched:
            if not rest and sounding != StrategyPercussionAttack('snare'):
                raise ValueError('PROCEDURAL_UNPITCHED_ALLOCATION')
            from score_data_generator.notation.percussion_registry import KIT
            notes = () if rest else (UnpitchedHit(event_id, 'snare', *KIT['snare']),)
            cls = MeasureRest if kind == 'mrest' else UnpitchedEvent
            events.append(cls(event_id, event_id, bar, onset, duration, cell.durations[0], kind, notes, voice.semantic_staff_id, voice.semantic_staff_id, voice.voice_id, sound_kind='unpitched'))
            continue
        row = MusicalEventAllocation(MeasureRest if kind == 'mrest' else PitchedEvent, Note, event_id, bar, onset, duration, cell.durations[0], kind, leaves, voice.semantic_staff_id, voice.voice_id)
        event = row.materialize()
        if slot is not None and slot.tuplet_group is not None:
            event = replace(event, tuplet_group_id=f'tuplet_{identity}_{slot.tuplet_group}')
        events.append(event)
    phrases = []
    for voice in voices:
        local = [e for e in events if e.voice_id == voice.voice_id]
        first = next((e for e in local if e.notes))
        rests = tuple((e.measure_index for e in local if e.kind == 'mrest'))
        reentries = tuple((n for n in range(2, len(measures) + 1) if n - 1 in rests and n not in rests))
        phrases.append(PhraseVoice(voice.voice_id, voice.role, 'motive_' + identity, first.measure_index, rests, reentries, 'original', entry_onset=first.onset))
    motive_degrees = tuple(atom.rank_offset for atom in strategy.materials[0].atoms if atom.rank_offset is not None)
    phrase = PhrasePlan(seed, intent['texture'], 'motive_' + identity, motive_degrees, (), tuple(phrases))
    relations = ()
    from .ensemble_interaction import beam_interaction_events
    from score_data_generator.notation.meter_timeline import group_intervals
    from score_data_generator.core.music_types import Relation
    if strategy.meter_timeline is None:
        intervals = group_intervals((strategy.meter_count, strategy.meter_unit), strategy.selection.beat_groups)
        events, relations = beam_interaction_events(identity, events, metric_groups=intervals, separate_tuplets=True)
    else:
        from score_data_generator.notation.composition_strategy import metric_for_plan
        metric = metric_for_plan(strategy, len(measures))
        events, relations = beam_interaction_events(identity, events, metric_groups_by_measure={m.measure_index: m.group_intervals for m in metric}, separate_tuplets=True)
    for group in dict.fromkeys((e.tuplet_group_id for e in events if e.tuplet_group_id)):
        members = tuple((e for e in events if e.tuplet_group_id == group))
        relations += (Relation(group, 'tuplet', tuple((e.event_id for e in members)), staff_id=members[0].semantic_staff_id, voice_id=members[0].voice_id, ratio=(3, 2)),)
    pitched={v.voice_id for v in voices if next(p for p in parts if p.part_id==v.part_id).sound_kind=='pitched'}
    relations += _continuation_ties(strategy, events, measures, pitched, identity)
    return (tuple(events), relations, phrase, strategy)


def _continuation_ties(strategy, events, measures, pitched, identity):
    """Bind holds to actual attack owners before copying their leaf relations."""
    from score_data_generator.core.music_types import Relation
    from score_data_generator.notation.authority_boundaries import boundary_ties
    from score_data_generator.notation.ensemble_context import continuation_owner
    rules={(r.voice_id,r.measure_index):(r.mode,r.source_voice_id) for r in strategy.ensemble_rules or ()}
    by={(e.voice_id,e.measure_index,e.onset):e for e in events}
    ties=list(boundary_ties(strategy,events,identity))
    tied={r.note_ids for r in ties}
    copies=[]
    def append(left,right,ln,rn):
        pair=(ln.note_id,rn.note_id)
        if pair not in tied:
            ties.append(Relation(f'tie_{identity}_strategy_{len(ties):05d}','tie',
                (left.event_id,right.event_id),pair,left.semantic_staff_id,left.voice_id))
            tied.add(pair)
    for voice in dict.fromkeys(e.voice_id for e in events if e.voice_id in pitched):
        local=[e for e in events if e.voice_id==voice]
        for left,right in zip(local,local[1:]):
            if not left.notes or not right.notes:continue
            contiguous=(left.measure_index==right.measure_index and left.onset+left.duration==right.onset
                or left.measure_index+1==right.measure_index and left.onset+left.duration==measures[left.measure_index-1].duration and right.onset==0)
            if not contiguous:continue
            owner=continuation_owner(rules,voice,left.measure_index,right.measure_index)
            if owner is None:continue
            if owner!=voice:
                copies.append((left,right,owner));continue
            w=next(w for w in strategy.windows if w.voice_id==owner and w.start_measure<=left.measure_index<=w.end_measure)
            if w.activity!='sustain' or right.measure_index>w.end_measure:continue
            right_leaves={(n.written_pitch,n.sounding_midi):n for n in right.notes}
            for ln in left.notes:
                rn=right_leaves.get((ln.written_pitch,ln.sounding_midi))
                if rn is not None:append(left,right,ln,rn)
    for left,right,owner in copies:
        a=by.get((owner,left.measure_index,left.onset));b=by.get((owner,right.measure_index,right.onset))
        if a is None or b is None or a.duration!=left.duration or b.duration!=right.duration:
            raise ValueError('ENSEMBLE_CONTINUATION_SOURCE_TIME')
        target_left={n.sounding_midi:n for n in left.notes};target_right={n.sounding_midi:n for n in right.notes}
        for ln in a.notes:
            for rn in b.notes:
                if (ln.note_id,rn.note_id) not in tied:continue
                x=target_left.get(ln.sounding_midi);y=target_right.get(rn.sounding_midi)
                if x is None or y is None or x.written_pitch!=y.written_pitch:
                    raise ValueError('ENSEMBLE_CONTINUATION_TIED_SPELLING')
                append(left,right,x,y)
    return tuple(ties)
