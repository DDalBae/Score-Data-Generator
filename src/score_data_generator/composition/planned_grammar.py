"""Plan finite phrases and exact cells using the common tonality/rhythm owners."""
from score_data_generator.notation.rule_sampling import POLICIES as RULE_SAMPLING_POLICIES
from score_data_generator.notation.variation_context import form_graph
from score_data_generator.notation.music_development import sentence_selected
from dataclasses import dataclass, replace
from fractions import Fraction
import hashlib
import random
from score_data_generator.core.grammar import GrammarPlan, GrammarPhrase, GrammarCell, GrammarHarmony
from score_data_generator.core.musical import Harmony, QUALITY_INTERVALS
from score_data_generator.core.music_types import NotatedDuration, Note, Relation, WrittenPitch, BeamBreak
from score_data_generator.core.event_types import PitchedEvent, UnpitchedEvent, UnpitchedHit, MeasureRest
from score_data_generator.core.time_controls import TimeAnchor
from .general_grammar import Cell
from .metric_cells import allocate_metric_cells, durations_for
from .tonality import tonic_step, spelled_scale_pitch, pitch_pool
from .musical_grammar import phrase_plan, _pc


def independent_pitch(part,active,harmony,last_harmony,phrase,ordinal,measure,onset,duration,measure_duration,register_direction, register_window=None):
    """The original monophonic pitch owner, usable before companion events."""
    pool=pitch_pool(active,{'written_min':part.declared_range.written_min,
        'written_max':part.declared_range.written_max},ascending=False)
    pool=tuple(p for p in pool if part.declared_range.written_min<=spelled_scale_pitch(
        p.diatonic,active.key_fifths,active.key_mode,active.minor_policy,ascending=True).midi<=part.declared_range.written_max)
    if register_window is not None:
        pool = tuple(p for p in pool if register_window['written_min'] <= p.midi <= register_window['written_max'])
    if register_direction!='none':
        from score_data_generator.core.musical_validation import ledger_eligible
        pool=tuple(p for p in pool if ledger_eligible(p,active,register_direction))
    if not pool:raise ValueError('GRAMMAR_REGISTER_RANGE_CONFLICT')
    phase=ordinal%(2*max(1,len(pool)-1));ascending=phase<=len(pool)-1
    offset=phase if phase<len(pool) else 2*(len(pool)-1)-phase
    if active.key_mode=='minor':
        offset=max(0,min(len(pool)-1,offset+phrase.motive_degrees[ordinal%4]))
        value=spelled_scale_pitch(pool[offset].diatonic,active.key_fifths,active.key_mode,active.minor_policy,ascending=ascending)
    else:value=pool[(ordinal//4+phrase.motive_degrees[ordinal%4])%len(pool)]
    if phrase.cadence!='continuation' and measure==phrase.end_measure and onset+duration==measure_duration:
        roots=[p for p in _chord_pitches(part,last_harmony)
            if (p.midi+part.transposition_semitones)%12==_pc(last_harmony.root_step,last_harmony.root_alter)]
        if register_window is not None:
            roots = [p for p in roots if register_window['written_min'] <= p.midi <= register_window['written_max']]
            if not roots:
                raise ValueError('REGISTER_PLAN_CADENCE_CAPACITY')
        if register_direction=='none' and roots:value=min(roots,key=lambda p:abs(p.midi-value.midi))
    return value


def component_seed(seed, name):
    return int.from_bytes(hashlib.sha256(f"{seed}:planned-tonal-rhythm-v1:{name}".encode()).digest()[:8], "big")


def _state(states, staff_id, measure, onset=Fraction(0)):
    return max((s for s in states if s.staff_id == staff_id and (s.measure_index, s.onset) <= (measure, onset)),
        key=lambda s: (s.measure_index, s.onset))


def planned_structure(identity, policy, parts, staves, measures, states):
    if policy.pickup_duration is not None:
        measures = tuple(replace(m, duration=policy.pickup_duration, kind="pickup", display_number="0") if m.number == 1
            else replace(m, display_number=str(m.number - 1)) for m in measures)
    initial = [replace(s, key_mode=policy.mode if s.clef_shape != "perc" else "major",
        minor_policy=policy.minor_policy if s.clef_shape != "perc" else "natural",
        beat_groups=policy.beat_groups, meter_display=policy.meter_display) for s in states]
    states = list(initial)
    from score_data_generator.notation.tonal_context import selected as tonal_selected, validate_route
    from score_data_generator.notation.metric_rhythm import selected as metric_selected, pickup_selected, metric_context_from_grammar
    if tonal_selected(policy) or metric_selected(policy):
        if tonal_selected(policy):
            validate_route(policy, initial[0].concert_key_fifths, len(measures))
        timeline = getattr(policy, "meter_timeline", None)
        if timeline is not None:
            from score_data_generator.notation.meter_timeline import normalize_timeline, meter_for_measure, selected, metric_context
            grouped = selected(timeline)
            request = {"policy_id": timeline.policy_id, "changes": [
                {"measure_index": c.measure_index, "meter": list(c.meter),
                    **({"beat_groups": list(c.beat_groups)} if grouped else {})} for c in timeline.changes]}
            first_meter = (initial[0].meter_count, initial[0].meter_unit)
            from score_data_generator.core.wire import json_value
            from score_data_generator.notation.metric_segments import selected as segmented
            if segmented(timeline): request=json_value(timeline)
            form = json_value(getattr(policy, 'section_form', None))
            request = normalize_timeline(request, initial_meter=first_meter, measure_count=len(measures), section_form=form,
                **({"initial_groups": policy.beat_groups} if grouped else {}))
            if grouped:
                metric = (metric_context_from_grammar(policy, first_meter, policy.beat_groups, len(measures))
                    if pickup_selected(policy) else metric_context(request, first_meter, policy.beat_groups, len(measures), section_form=form))
                measures = tuple(replace(m, duration=row.duration,
                    nominal_duration=row.nominal_duration if pickup_selected(policy) or segmented(timeline) else row.duration,
                    kind='segmented' if segmented(timeline) and row.duration != row.nominal_duration and m.kind!='pickup' else m.kind)
                    for m, row in zip(measures, metric))
            else:
                measures = tuple(replace(m,
                    duration=Fraction(*meter_for_measure(request, first_meter, m.number)),
                    nominal_duration=Fraction(*meter_for_measure(request, first_meter, m.number))) for m in measures)
        from .state_context import states_for_context
        return measures, states_for_context(identity, policy, parts, staves, measures, initial)
    if hasattr(policy, "state_context"):
        from .state_context import states_for_context
        return measures, states_for_context(identity, policy, parts, staves, measures, initial)
    timeline = getattr(policy, "meter_timeline", None)
    if timeline is not None:
        from score_data_generator.notation.meter_timeline import normalize_timeline, meter_for_measure, selected, metric_context
        grouped = selected(timeline)
        request = {"policy_id": timeline.policy_id, "changes": [
            {"measure_index": c.measure_index, "meter": list(c.meter),
                **({"beat_groups": list(c.beat_groups)} if grouped else {})} for c in timeline.changes]}
        first_meter = (initial[0].meter_count, initial[0].meter_unit)
        request = normalize_timeline(request, initial_meter=first_meter, measure_count=len(measures),
            **({"initial_groups": policy.beat_groups} if grouped else {}))
        if grouped:
            metric = metric_context(request, first_meter, policy.beat_groups, len(measures))
            from .state_context import grouped_metric_structure
            measures, grouped_states = grouped_metric_structure(identity, measures, initial, metric, timeline)
            states = list(grouped_states)
        else:
            measures = tuple(replace(m,
                duration=Fraction(*meter_for_measure(request, first_meter, m.number)),
                nominal_duration=Fraction(*meter_for_measure(request, first_meter, m.number))) for m in measures)
        for change in (() if grouped else timeline.changes):
            for state in initial:
                count, unit = change.meter
                states.append(replace(state,
                    state_id=f"state_{identity}_{state.staff_id}_m{change.measure_index:03d}",
                    measure_index=change.measure_index, meter_count=count, meter_unit=unit,
                    beat_groups=change.beat_groups if grouped else (1,) * count))
    for change in policy.key_changes:
        for s in initial:
            part = next(p for p in parts if p.part_id == next(t.part_id for t in staves if t.staff_id == s.staff_id))
            percussion = part.sound_kind == "unpitched"
            fifths = 0 if percussion else change.concert_fifths
            written = fifths + (2 if part.instrument_id == "clarinet_bb" else 0)
            states.append(replace(s, state_id=f"state_{identity}_{s.staff_id}_m{change.measure_index:03d}",
                measure_index=change.measure_index, key_fifths=written, concert_key_fifths=fifths,
                key_mode="major" if percussion else change.mode, minor_policy="natural" if percussion else change.minor_policy))
    return measures, tuple(states)


def _phrases(seed, voices, count, motive, phrase_measures=None):
    rng = random.Random(seed)
    rows = []
    for voice in voices:
        start = 1
        while start <= count:
            length = min(phrase_measures or rng.choice((2, 3, 4)), count - start + 1)
            transform = rng.choice(("original", "inversion", "retrograde", "sequence"))
            degrees = tuple(-n for n in motive) if transform == "inversion" else tuple(reversed(motive)) if transform == "retrograde" else tuple(n + 1 for n in motive) if transform == "sequence" else motive
            rows.append(GrammarPhrase(voice.voice_id, start, start + length - 1, transform,
                "tonic" if start + length > count else rng.choice(("dominant", "continuation")), degrees))
            start += length
    return tuple(rows)


def _harmonies(identity, seed, intent, policy, staves, measures, states, phrases):
    if intent['harmony'].get('policy_id') == 'structured-harmony-timeline-v1':
        from .harmony_timeline import harmonies
        return harmonies(identity,intent,staves,measures,states)
    rng = random.Random(seed)
    from score_data_generator.notation.phrase_variation import sustained_clock
    sampled = sustained_clock(intent.get('score_variation'))
    if sampled:
        from score_data_generator.notation.rule_music import automatic_harmony
        sampled_harmony = automatic_harmony(intent['score_variation'], len(measures),
            (intent['meter_count'], intent['meter_unit']))['events']
    progression = rng.choice(((0, 3, 1, 4, 0), (0, 5, 3, 4, 0), (0, 1, 4, 5, 3, 4, 0)))
    rows, decisions = [], []
    for measure in measures:
        from score_data_generator.notation.measure_repeats import selected_v2
        if selected_v2(intent.get('measure_repeats')):
            from .repeat_allocation import repeat_harmonies
            if repeat_harmonies(identity,measure.number,intent['measure_repeats'],rows,decisions):
                continue
        state = _state(states, staves[0].staff_id, measure.number)
        # Changes follow grouped beat boundaries. A sustained whole bar and
        # two/three changes occur independently of odd/even measure parity.
        boundaries, cursor = [], Fraction(0)
        for group in state.beat_groups:
            cursor += Fraction(group, state.meter_unit)
            if cursor < measure.duration:
                boundaries.append(cursor)
        selected = sorted(rng.sample(boundaries, min(len(boundaries), rng.choice((0, 1, 1, 2)))))
        if sampled:
            selected = []
        from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2, metric_intervals, group_plan
        if beat_v2(intent.get('beat_repeats')):
            intervals=metric_intervals((state.meter_count,state.meter_unit),len(measures),measure.number,state.beat_groups)
            packet=group_plan(intent['beat_repeats'],intervals,measure.number)
            # The new opt-in plans repeat-compatible harmonic boundaries before
            # harmony or note events exist. Explicit timed harmonies are never edited.
            selected=[x for x in selected if not any(row['antecedent'] is not None
                and intervals[row['antecedent']-1][0] < x < intervals[index-1][1]
                for index,row in packet.items())]
        onsets = [Fraction(0), *selected, measure.duration]
        for start, end in zip(onsets, onsets[1:]):
            index = len(rows)
            degree = 0 if measure.number == len(measures) and end == measure.duration else progression[index % len(progression)]
            if sampled:
                degree = sampled_harmony[measure.number-1]['root_degree'] - 1
            phrase = next(p for p in phrases if p.start_measure <= measure.number <= p.end_measure)
            if phrase.end_measure == measure.number and end == measure.duration and phrase.cadence != "continuation":
                degree = 0 if phrase.cadence == "tonic" else 4
            root = spelled_scale_pitch(28 + tonic_step(state.concert_key_fifths, state.key_mode) + degree,
                state.concert_key_fifths, state.key_mode, state.minor_policy, ascending=False)
            preferred = ("minor" if degree in {0, 3} else "diminished" if degree == 1 else "major") if state.key_mode == "minor" else ("minor" if degree in {1, 5} else "major")
            if degree == 4:
                preferred = "minor" if state.key_mode == "minor" and state.minor_policy == "natural" else "dominant7"
            if (intent["harmony"].get("policy_id") == "structured-harmony-v1"
                    or intent.get("composition", {}).get("policy_id") == "composable-music-v1"
                    and intent["harmony"].get("policy_id") == "structured-harmony-extensions-v1"):
                from .structured_harmony import from_recipe
                hpolicy = intent["harmony"]
                harmony = from_recipe(f"harm_{identity}_{index + 1:03d}",
                    TimeAnchor(measure.number, start, staves[0].part_id, staves[0].staff_id),
                    end - start, root.step, root.alter,
                    hpolicy["symbols"][index % len(hpolicy["symbols"])], hpolicy,
                    slash=hpolicy["slash_bass"] and index % 3 == 1,
                    **(({'bass_degree': intent['harmony_bass']['degrees'][index % len(hpolicy['symbols'])]}
                        if intent['harmony_bass']['policy_id'] == 'chord-member-bass-v1' else
                        {'bass_selection': intent['harmony_bass']['selections'][index % len(hpolicy['symbols'])]})
                        if 'harmony_bass' in intent else {}))
                rows.append(harmony)
                decisions.append(GrammarHarmony(harmony.harmony_id, degree,
                    "tonic" if degree == 0 else "dominant" if degree == 4 else "predominant" if degree in {1, 3} else "continuation"))
                continue
            qualities = intent["harmony"]["qualities"]
            quality = preferred if preferred in qualities and policy.style == "naturalistic" else qualities[index % len(qualities)]
            bass, bass_alter = None, 0
            if intent["harmony"]["slash_bass"] and index % 3 == 1:
                # Explicit chord-member spelling, including minor thirds. Do
                # not use a key's diatonic third when the chord changes it.
                for offset, semitones in ((2, QUALITY_INTERVALS[quality][1]), (4, 7)):
                    step = "cdefgab"[("cdefgab".index(root.step) + offset) % 7]
                    alter = ((root.midi + semitones - WrittenPitch(step, 4).midi + 6) % 12) - 6
                    if -1 <= alter <= 1:
                        bass, bass_alter = step, alter
                        break
            harmony = Harmony(f"harm_{identity}_{index + 1:03d}", TimeAnchor(measure.number, start, staves[0].part_id, staves[0].staff_id),
                end - start, root.step, root.alter, quality, 7 if quality.endswith("7") else None,
                bass, bass_alter, display=intent["harmony"]["display"])
            rows.append(harmony)
            decisions.append(GrammarHarmony(harmony.harmony_id, degree,
                "tonic" if degree == 0 else "dominant" if degree == 4 else "predominant" if degree in {1, 3} else "continuation"))
    return tuple(rows), tuple(decisions)


def _chord_pitches(part, harmony):
    if getattr(harmony, "semantic_policy", None) in {
            "structured-harmony-v1", "structured-harmony-extensions-v1", "structured-harmony-timeline-v1"}:
        from .structured_harmony import pitch_candidates
        return pitch_candidates(part, None, harmony)
    result = []
    offsets = (0, 3, 4) if harmony.quality == "sus4" else (0, 2, 4, 6)
    for octave in (range(0, 9) if part.declared_range.written_min < 24 or part.declared_range.written_max > 96 else range(1, 8)):
        root = WrittenPitch(harmony.root_step, octave, harmony.root_alter)
        for offset, semitones in zip(offsets, QUALITY_INTERVALS[harmony.quality]):
            diatonic = root.diatonic + offset - part.transposition_diatonic
            natural = WrittenPitch("cdefgab"[diatonic % 7], diatonic // 7)
            midi = root.midi + semitones - part.transposition_semitones
            alter = midi - natural.midi
            if -2 <= alter <= 2 and part.declared_range.written_min <= midi <= part.declared_range.written_max:
                result.append(replace(natural, alter=alter))
    if not result:
        raise ValueError("GRAMMAR_CHORD_REGISTER_CONFLICT")
    return sorted(set(result), key=lambda p: p.midi)


def _cells(rng, duration, state, density, role, target, start=Fraction(0), midbar=False,
           align_tuplets_to_groups=False, mixed_tuplet=None, nested_tuplet=None,
           bar_meter_timeline=False):
    if target == "rhythm:syncopation":
        boundary = sum((Fraction(g, state.meter_unit) for g in state.beat_groups[:1]), Fraction(0))
        lead = min(Fraction(1, 8), boundary / 2)
        return tuple(Cell((d,)) for d in (*durations_for(boundary - lead), *durations_for(2 * lead),
            *durations_for(duration - boundary - lead)))
    prefix = ()
    if target in {"rhythm:base_32", "rhythm:base_64"}:
        base = int(target.rsplit("_", 1)[1])
        prefix = (Cell(tuple(NotatedDuration(base) for _ in range(4)), True),)
        start += Fraction(4, base)
    remaining = duration - sum((d.effective for c in prefix for d in c.durations), Fraction(0))
    # Reuse the shared grouped-meter packet owner. Local accompaniment spans
    # are exact lengths; groups are translated to their remaining boundaries.
    groups = state.beat_groups if not start else (remaining * state.meter_unit,)
    if bar_meter_timeline:
        # Translate this span's active bar boundaries before selecting cells.
        # A requested binary prefix may end inside a beat; its suffix still
        # closes that beat rather than merging later beats into one beam.
        cursor, boundaries = Fraction(0), [start]
        end = start + remaining
        for group in state.beat_groups:
            cursor += Fraction(group, state.meter_unit)
            if start < cursor < end:
                boundaries.append(cursor)
        boundaries.append(end)
        groups = tuple((b - a) * state.meter_unit for a, b in zip(boundaries, boundaries[1:]))
    return prefix + allocate_metric_cells(rng, duration=remaining, count=state.meter_count, unit=state.meter_unit,
        groups=groups, complexity=density, role=role, targets=target if isinstance(target, tuple) else (target,) if target else (), midbar=midbar,
        align_tuplets_to_groups=align_tuplets_to_groups, mixed_tuplet=mixed_tuplet, nested_tuplet=nested_tuplet)


@dataclass(frozen=True, slots=True)
class PreparedPianoSpan:
    """One actual A1 cell packet consumed by pitch allocation and materialization."""
    voice_id: str
    measure_index: int
    start: Fraction
    duration: Fraction
    state: object
    cells: tuple[Cell, ...]
    cell_index_before: int
    ordinal_before: int
    constraints: tuple


def _prepare_hand_schedule(texture, voices, measures, states, harmonies, *, extensions, response=False, metric_rhythm=None,
                           section_form=None, source_seed=None, state_context=None, controlled=None, metric_context=None):
    from score_data_generator.notation.accompaniment_patterns import POLICY as A1, GROUPED_POLICIES
    grouped = texture is not None and texture.policy.policy_id in GROUPED_POLICIES
    from score_data_generator.notation.phrase_texture import PIANO_POLICY
    inner = texture is not None and texture.policy.policy_id == PIANO_POLICY and texture.policy.piano_voice_count == 4
    if (texture is None or texture.policy.policy_id not in (A1, *GROUPED_POLICIES)
            or texture.meter_aware and not grouped
            or len(voices) != (4 if inner else 3) or {v.role for v in voices} != ({"melody", "broken_chord", "bass", "support"} if inner else {"melody", "broken_chord", "bass"})
            or not grouped and any(m.duration != 1 for m in measures)):
        raise ValueError("PIANO_LAYOUT_PREPARED_SCHEDULE_CONTEXT")
    result = []
    for voice in voices:
        ordinal = 0
        for measure in measures:
            state = _state(states, voice.semantic_staff_id, measure.number)
            here = tuple(h for h in harmonies if h.anchor.measure_index == measure.number)
            segments = ((Fraction(0), measure.duration),) if voice.role == "melody" else tuple(
                (h.anchor.onset, h.duration) for h in here)
            cell_index, end = 0, Fraction(0)
            for start, duration in segments:
                if start != end:
                    raise ValueError("PIANO_LAYOUT_PREPARED_INTERVAL_PARTITION")
                cells = texture.cells(voice, measure.number, start, duration, None, state, None,
                    **({'virtual': True} if getattr(texture, 'planned_textures', False)
                        and texture.policy.policy_id != 'rule-planned-piano-textures-v1' else {}))
                if metric_rhythm is not None and voice.role == "melody":
                    from .part_rhythm import metric_cells
                    tied = state_context is not None and any(t.voice_id == voice.voice_id and measure.number in
                        {t.from_measure, t.from_measure + 1} for t in state_context.ties)
                    cells = metric_cells(metric_rhythm, voice, measure.number, start, duration, state,
                        section_form=section_form, source_seed=source_seed, piano=True, controlled=controlled,
                        metrics=metric_context,
                        **({'metric_phase': metric_context[measure.number - 1].metric_phase} if metric_context is not None else {}),
                        force_attacks=tied or measure.number == len(measures))
                if (type(cells) is not tuple or not cells
                        or sum((d.effective for cell in cells for d in cell.durations), Fraction(0)) != duration):
                    raise ValueError("PIANO_LAYOUT_PREPARED_CELL_CLOSURE")
                harmony = next((h for h in here if h.anchor.onset == start), None)
                silent = response and voice.role in {"bass", "broken_chord"} and harmony is not None and harmony.harmony_kind == "no_chord"
                from score_data_generator.notation.sectional_form import selected_v2, descriptor
                if selected_v2(section_form):
                    from score_data_generator.core.wire import json_value
                    silent = silent or descriptor(source_seed,json_value(section_form),voice.voice_id,measure.number)['silent']
                if silent:
                    from score_data_generator.notation.harmony_response import rest_cells
                    cells = rest_cells(cells)
                constraints = ()
                if extensions and voice.role == "broken_chord" and not silent:
                    from .planned_extensions import reserve_interval
                    harmony = next(h for h in here if h.anchor.onset == start)
                    from score_data_generator.notation.planned_extensions import GROUPED_ALGORITHM
                    constraints = reserve_interval(harmony, voice, cells, start=start,
                        cell_index=cell_index, pattern=texture.pattern_for_voice(voice.voice_id, measure.number),
                        **({"algorithm": GROUPED_ALGORITHM, "meter": (state.meter_count, state.meter_unit),
                            "groups": state.beat_groups} if grouped else {}))
                result.append(PreparedPianoSpan(voice.voice_id, measure.number, start, duration,
                    state, cells, cell_index, ordinal, constraints))
                cell_index += len(cells)
                # Prepared A1/grouped contracts count every prescribed leaf,
                # including rests, before pitches and materialization.
                ordinal += sum(sum(p['fragment_index']==0 for p in cell.global_fragments)
                    if getattr(cell,'global_fragments',()) else len(cell.durations) for cell in cells)
                end = start + duration
            if end != measure.duration:
                raise ValueError("PIANO_LAYOUT_PREPARED_INTERVAL_PARTITION")
    return tuple(result)


def compose_planned(identity, seed, intent, policy, parts, staves, voices, measures, states, density, *, target_identity=None):
    from score_data_generator.notation.harmony_response import selected as response_selected, no_chord
    from score_data_generator.notation.metric_rhythm import pickup_selected, metric_context_from_grammar
    pickup = pickup_selected(intent)
    from score_data_generator.notation.rational_tuplets import crosses
    cross_tuplets=crosses(policy)
    metrics = (metric_context_from_grammar(policy, (intent['meter_count'], intent['meter_unit']),
        policy.beat_groups, len(measures)) if pickup or cross_tuplets else None)
    response = response_selected(intent)
    from .planned_piano_joint import allocate_joint
    texture = None
    if "polyphony" in intent:
        from .polyphony import allocate_piano_texture
        texture = allocate_piano_texture(intent, parts, staves, voices, measures, seed=seed)
    joint = allocate_joint(intent.get("notation") or {}, parts, staves, voices, measures,
                           texture.plan if texture is not None else None)
    phrase_seed, rhythm_seed, harmony_seed = (component_seed(seed, name) for name in ("phrases", "rhythm", "harmony"))
    plan = phrase_plan(identity, seed, intent, parts, staves, voices, states, ())
    packets = [t for t in policy.rhythm_targets if t != "relation:tie"]
    if getattr(policy, "tuplet_presentation", None) is not None:
        # Explicit presentation opts into adjacent complete groups. Group
        # capacity is a rational quarter span, never nested or cross-bar.
        tuplets = [t for t in packets if t.startswith("rhythm:tuplet_")]
        group_span = getattr(policy, "mixed_tuplet", None)
        capacity = max(1, int(next(m.duration for m in measures if m.kind == "complete") /
            (group_span.span if group_span else Fraction(1, 4))))
        if texture and texture.meter_aware:
            capacity = len(policy.beat_groups)
        packets = [tuple(tuplets[i:i + capacity]) for i in range(0, len(tuplets), capacity)] + [
            t for t in packets if t not in tuplets]
    first_full = 2 if policy.pickup_duration else 1
    rhythm_requirements = {first_full + i: target for i, target in enumerate(packets)}
    reserved = set(rhythm_requirements) | ({first_full, first_full + 1} if "relation:tie" in policy.rhythm_targets else set())
    rest_by_part = {}
    ensemble = None
    if 'ensemble_context' in intent:
        from .ensemble_context import Allocation
        ensemble = Allocation(intent['ensemble_context'], parts, staves, voices, measures)
    rng = random.Random(phrase_seed)
    for part in parts:
        rest = ()
        if intent["rest_plan"] == "planned":
            options = [n for n in range(2, len(measures)) if not (part.part_id == voices[0].part_id and n in reserved)
                and not (joint and part.part_id == joint.part_id and joint.active(joint.tremolo_voice, n))
                and not (texture and part.part_id == texture.part.part_id and texture.fast(n))]
            if options:
                start = rng.choice(options)
                length = rng.choice((1, 2, 3))
                rest = tuple(n for n in range(start, min(start + length, len(measures)))
                    if n in options and all(k in options for k in range(start, n + 1)))
        if hasattr(policy,'part_rhythm_plan'):
            from .part_rhythm import silent_bars
            declared=silent_bars(policy,part.part_id)
            if declared:
                if rest:raise ValueError('PART_SILENCE_REST_AUTHORITY_CONFLICT')
                rest=declared
        rest_by_part[part.part_id] = rest
    rows = []
    for old in plan.voices:
        voice = next(v for v in voices if v.voice_id == old.voice_id)
        rest = rest_by_part[voice.part_id]
        if ensemble is not None:
            rest = tuple(sorted(set(rest) | {m.number for m in measures if ensemble.inactive(voice,m.number)}))
        rows.append(replace(old, rest_measures=rest, entry_measure=1,
            entry_onset=texture.entry(voice.voice_id)
                if texture and hasattr(texture, 'entry') else Fraction(0),
            reentry_measures=tuple(n for n in range(2, len(measures) + 1) if n - 1 in rest and n not in rest)))
    plan = replace(plan, voices=tuple(rows))
    continuity_policy = getattr(policy, "continuity", None)
    phrases = _phrases(phrase_seed, voices, len(measures), plan.motive_degrees,
        continuity_policy.phrase_measures if continuity_policy else None)
    section_form = getattr(policy, "section_form", None)
    from score_data_generator.notation.sectional_form import selected_v2
    long_form = selected_v2(policy)
    if section_form is not None:
        from score_data_generator.core.wire import json_value
        from score_data_generator.notation.sectional_form import phrase_rows, validate_voice_roles
        if long_form:
            validate_voice_roles(json_value(section_form), voices)
        phrases = tuple(GrammarPhrase(**row) for voice in voices for row in
            phrase_rows(seed, json_value(section_form), voice.voice_id, plan.motive_degrees))
    if hasattr(policy, "phrase_variation"):
        from dataclasses import asdict
        from .phrase_sketch import variation_phrases
        from score_data_generator.notation.rule_sampling import selected as rule_selected
        phrases = variation_phrases(seed, asdict(policy.phrase_variation), voices, plan.motive_degrees,
            controlled=intent.get('score_variation') if rule_selected(intent.get('score_variation')) else None)
    phrases = tuple(replace(p, cadence="continuation") if p.end_measure in
        next(v.rest_measures for v in plan.voices if v.voice_id == p.voice_id) else p for p in phrases)
    harmonies, harmonic_decisions = _harmonies(identity, harmony_seed, intent, policy, staves, measures, states,
        [p for p in phrases if p.voice_id == voices[0].voice_id])
    chart_pitches = None
    from score_data_generator.notation.guitar_chart import realization_selected as rhythm_selected, realization_path
    from score_data_generator.notation.guitar_realization import selected as event_realization_selected
    chart_selection = intent.get('tablature', {}).get('harmony_chart')
    if rhythm_selected(chart_selection):
        from score_data_generator.core.tablature import setups_for_intent
        from score_data_generator.core.wire import json_value
        explicit_events=event_realization_selected(chart_selection)
        if (len(parts)!=1 or (not 1<=len(voices)<=2 if explicit_events else len(voices)!=1)
                or parts[0].instrument_id!='guitar' or continuity_policy is not None):
            raise ValueError('GUITAR_CHART_EXPLICIT_RHYTHM_OWNER_SCOPE')
        if explicit_events and ('relation:tie' in policy.rhythm_targets or texture is not None):
            raise ValueError('GUITAR_REALIZATION_PRE_EVENT_OWNER_CONFLICT')
    plan = replace(plan, harmony_ids=tuple(h.harmony_id for h in harmonies))
    by_harmony = {d.harmony_id: d for d in harmonic_decisions}
    synchronized = []
    for phrase in phrases:
        voice_plan = next(p for p in plan.voices if p.voice_id == phrase.voice_id)
        ending = next(h for h in reversed(harmonies) if h.anchor.measure_index == phrase.end_measure)
        function = by_harmony[ending.harmony_id].function
        cadence = function if function in {"tonic", "dominant"} else "continuation"
        if phrase.end_measure in voice_plan.rest_measures or voice_plan.register_direction != "none" or response and no_chord(ending):
            cadence = "continuation"
        synchronized.append(phrase if long_form else replace(phrase, cadence=cadence))
    phrases = tuple(synchronized)
    # This state boundary is known before either register or rhythmic material.
    if policy.midbar_clef:
        staff = next(s for s in reversed(staves) if s.sound_kind == "pitched")
        rest = rest_by_part[staff.part_id]
        measure = next(m for m in measures if m.kind != "pickup" and m.number not in rest)
        original = _state(states, staff.staff_id, measure.number)
        shape, line = ("C", 4) if original.clef_shape == "F" else ("C", 3) if original.clef_shape == "G" else ("G", 2)
        states += (replace(original, state_id=f"state_{identity}_{staff.staff_id}_midbar", measure_index=measure.number,
            onset=measure.duration / 2, clef_shape=shape, clef_line=line),)
    from score_data_generator.notation.register_feasibility import selected as joint_register_selected
    from score_data_generator.core.wire import json_value
    joint_register = joint_register_selected(intent.get('instrumentation'), intent.get('voicing'),
        json_value(policy), intent.get('harmony'))
    controlled = None
    early_schedule = None
    early_passings = ()
    early_changed_bass = frozenset()
    instrument_cells = None
    joint_register_context = None
    if joint_register:
        from score_data_generator.core.wire import json_value
        from score_data_generator.notation.score_variation import plan as variation_plan, kind_for
        from score_data_generator.notation.register_feasibility import prepare as register_context
        from .part_rhythm import schedule as part_schedule
        from .constrained_voicing import prepared_schedule
        controlled = variation_plan(intent['score_variation'], kind_for('ensemble_score_bounded', intent.get('polyphony')),
            len(measures), (intent['meter_count'], intent['meter_unit']),
            [(v.voice_id, v.role) for v in voices], pickup=pickup, music_context=intent)
        instrument_cells = (part_schedule(policy, parts, measures, harmonies, intent['meter_unit'])
            if hasattr(policy, 'part_rhythm_plan') else None)
        early_schedule, early_passings, early_changed_bass = prepared_schedule((intent['voicing'], intent['harmony']),
            voices, parts, measures, states, harmonies, instrument_cells, None,
            grammar_policy=policy, source_seed=seed, controlled=controlled)
        joint_register_context = dict(context=register_context(early_schedule, voices,
                silent_measures=[(v.voice_id, v.rest_measures) for v in plan.voices], measures=measures),
            instrumentation=intent['instrumentation'], selection=controlled, harmony_policy=intent['harmony'],
            harmonies=json_value(harmonies), voicing=intent['voicing'], measures=json_value(measures),
            grammar=json_value(policy))
    register_plan = None
    if 'register_plan' in intent:
        from score_data_generator.notation.register_plan import resolve
        from score_data_generator.core.wire import json_value
        obligations = None
        if form_graph(intent.get('score_variation')):
            from score_data_generator.notation.register_plan import fixed_obligations
            obligations = fixed_obligations(intent['harmony'], json_value(harmonies), json_value(voices), json_value(parts))
        from score_data_generator.notation.guitar_chart import register_context
        chart_context=None
        if rhythm_selected(chart_selection):
            chart_context=register_context(chart_selection,json_value(setups_for_intent(intent)[0]),json_value(harmonies))
        register_plan = resolve(intent['register_plan'], json_value(parts), json_value(voices),
            json_value(phrases), len(measures), obligations=obligations,guitar_chart=chart_context,
            joint_context=joint_register_context)
        if texture is not None and hasattr(texture,'register_plan'):
            texture.register_plan=register_plan
    from score_data_generator.notation.phrase_variation import sustained_clock
    sustained_chords = {}
    if sustained_clock(intent.get('score_variation')):
        for harmony in harmonies:
            n = harmony.anchor.measure_index
            if not texture or n in sustained_chords or harmony.anchor.onset or harmony.duration != measures[n-1].duration:
                raise ValueError('SUSTAINED_HARMONIC_CLOCK')
            sustained_chords[n] = tuple(_chord_pitches(texture.part, harmony))
        texture.bind_arpeggio_domains(sustained_chords, harmonies, phrases)
    if rhythm_selected(chart_selection):
        path,_=realization_path(json_value(harmonies),json_value(setups_for_intent(intent)[0]),json_value(parts[0]),
            chart_selection,register_plan,voices[0].voice_id)
        chart_pitches={h.harmony_id:v for h,v in zip(harmonies,path,strict=True)}
    elif chart_selection is not None and intent.get('score_variation',{}).get('policy_id')=='rule-sampled-tonal-music-v1':
        from score_data_generator.core.tablature import setups_for_intent
        from score_data_generator.core.wire import json_value
        # Even a lead sheet must have a legal finite shape before melody events.
        realization_path(json_value(harmonies),json_value(setups_for_intent(intent)[0]),json_value(parts[0]),
            chart_selection,register_plan,voices[0].voice_id)
    continuity = None
    planned_extensions = (intent.get("composition", {}).get("policy_id") == "composable-music-v1"
                          and intent["harmony"].get("policy_id") == "structured-harmony-extensions-v1")
    if continuity_policy is not None:
        from .continuity import ContinuityAllocation
        from score_data_generator.notation.phrase_continuity import METERED_POLICY, GROUPED_POLICY
        continuity = ContinuityAllocation(seed, continuity_policy, voices, parts, phrases,
            register_plan=register_plan,
            **({'rule_sampling': intent['score_variation']}
                if intent.get('score_variation', {}).get('policy_id') in RULE_SAMPLING_POLICIES
                    and 'voicing' not in intent and 'piano_layout' not in intent else {}),
            piano_layout=intent.get("piano_layout"),
            **({"pitch_motion": intent["pitch_motion"]} if "pitch_motion" in intent else {}),
            **({"harmony_response": True} if response else {}),
            **({"exact_slash": True} if "harmony_bass" in intent or planned_extensions and intent["harmony"]["slash_bass"] else {}),
            **({"planned_extensions": True} if planned_extensions else {}),
            **({'metric_context': metrics} if pickup else {}),
            **({"measure_durations": tuple(m.duration for m in measures)}
                if continuity_policy.policy_id in {METERED_POLICY, GROUPED_POLICY} else {}))
    hand_pitches, hand_schedule, hand_candidate_rows = None, early_schedule, []
    composable_hand = (intent.get("composition", {}).get("policy_id") == "composable-music-v1"
                       and "piano_layout" in intent)
    grouped = bool(texture and getattr(texture, "grouped", False))
    if planned_extensions and (continuity is None or texture is None
            or intent.get("polyphony", {}).get("policy_id") not in {
                "piano-accompaniment-patterns-v1", "grouped-piano-accompaniment-v1", "grouped-piano-accompaniment-v2"}):
        raise ValueError("PLANNED_EXTENSION_COMPONENTS_REQUIRED")
    if 'score_variation' in intent and controlled is None:
        from score_data_generator.notation.score_variation import plan as variation_plan,kind_for
        controlled=variation_plan(intent['score_variation'],kind_for('ensemble_score_bounded' if 'instrumentation' in intent else 'piano_grand_staff',intent.get('polyphony')),
            len(measures),(intent['meter_count'],intent['meter_unit']),[(v.voice_id,v.role) for v in voices], pickup=pickup, music_context=intent)
    if composable_hand or grouped or response:
        if continuity is None:
            raise ValueError("PIANO_LAYOUT_CONTINUITY_REQUIRED")
        hand_schedule = _prepare_hand_schedule(texture, voices, measures, states, harmonies,
            extensions=planned_extensions, response=response,
            metric_rhythm=getattr(policy, "metric_rhythm", None), section_form=section_form,
            source_seed=seed, state_context=getattr(policy, "state_context", None), controlled=controlled,
            **({'metric_context': metrics} if pickup or cross_tuplets else {}))
    if "piano_layout" in intent:
        from .piano_layout import allocate_pitches
        hand_pitches = allocate_pitches(texture, continuity, voices, parts, measures, states, harmonies, phrases,
            **({'register_window': intent['piano_layout']['register_window']}
                if 'register_window' in intent['piano_layout'] else {}),
            **({"prepared_schedule": hand_schedule, "candidate_rows": hand_candidate_rows}
               if composable_hand else {}))
    voicing_allocation = None
    from score_data_generator.notation.constrained_voicing import selected as constrained_selection
    constrained=constrained_selection(intent.get('voicing'))
    if 'voicing' in intent and not constrained:
        from .continuity import freeze_prepared_melody
        from .voicing import allocate_voicings
        frozen_pitches = freeze_prepared_melody(continuity, voices, parts, measures,
            harmonies, phrases, hand_schedule)
        voicing_allocation = allocate_voicings(intent['voicing'], intent['harmony'], texture,
            continuity, voices, parts, measures, states, harmonies, phrases,
            prepared_schedule=hand_schedule, frozen_pitches=frozen_pitches)
        hand_pitches = voicing_allocation.pitches
    prepared_by_span = ({(s.voice_id, s.measure_index, s.start): s for s in hand_schedule}
                        if hand_schedule is not None else None)
    from .part_rhythm import schedule as part_schedule, slice_cells as part_cells
    if not joint_register:
        instrument_cells = part_schedule(policy, parts, measures, harmonies, intent["meter_unit"]) if hasattr(policy, "part_rhythm_plan") else None
    from score_data_generator.notation.tonal_grammar import selected as contextual_tonal
    if contextual_tonal(controlled) and not constrained and chart_pitches is None:
        from .constrained_voicing import prepared_schedule
        from .tonal_melody import allocate as allocate_tonal_melody
        hand_schedule,_,_=prepared_schedule(None,voices,parts,measures,states,harmonies,instrument_cells,
            hand_schedule,grammar_policy=policy,source_seed=seed,controlled=controlled)
        hand_pitches=allocate_tonal_melody(controlled,intent['harmony'],voices,parts,measures,harmonies,
            hand_schedule,register_plan,phrases)
        prepared_by_span={(s.voice_id,s.measure_index,s.start):s for s in hand_schedule}
    chart_surface_pitches = None
    chart_surface_ties = None
    chart_event_rows = None
    from score_data_generator.notation.guitar_surface import selected as surface_selected
    if surface_selected(chart_selection) and not event_realization_selected(chart_selection):
        from .constrained_voicing import prepared_schedule
        from .guitar_surface import prepare as prepare_guitar_surface
        hand_schedule, _, _ = prepared_schedule(None, voices, parts, measures, states, harmonies,
            instrument_cells, hand_schedule, grammar_policy=policy, source_seed=seed, controlled=controlled)
        hand_schedule, chart_surface_pitches, chart_surface_ties = prepare_guitar_surface(
            intent, policy, voices, parts, measures, states, harmonies, hand_schedule,
            register_plan, controlled, chart_pitches)
        prepared_by_span = {(s.voice_id, s.measure_index, s.start): s for s in hand_schedule}
    if event_realization_selected(chart_selection):
        from .constrained_voicing import prepared_schedule
        from .guitar_realization import prepare as prepare_guitar_realization
        if not hasattr(policy,'metric_rhythm') and instrument_cells is None:
            raise ValueError('GUITAR_REALIZATION_DECLARED_RHYTHM_OWNER_REQUIRED')
        hand_schedule,_,_=prepared_schedule(None,voices,parts,measures,states,harmonies,
            instrument_cells,hand_schedule,grammar_policy=policy,source_seed=seed,controlled=controlled)
        hand_schedule,chart_event_rows,chart_surface_pitches,chart_surface_ties,chart_pitches=prepare_guitar_realization(
            intent,policy,seed,voices,parts,measures,states,harmonies,hand_schedule,
            register_plan,controlled,chart_pitches,plan,phrases)
        prepared_by_span={(s.voice_id,s.measure_index,s.start):s for s in hand_schedule}
    changed_bass_bars=frozenset()
    if constrained:
        if target_identity is None:raise ValueError('CONSTRAINED_TARGET_IDENTITY_REQUIRED')
        from .constrained_voicing import prepared_schedule,allocate
        if getattr(getattr(policy,'state_context',None),'ties',()):
            # Passing never cuts a selected held leaf. Other tie-aware domains
            # remain the existing owner's responsibility.
            windows=intent['voicing']['passing']['windows']
            refs={r['event_id']:r['measure_index'] for r in intent['harmony']['events']}
            if any(t.voice_id==w['voice_id'] and t.from_measure in
                    {refs[w['from_harmony']]-1,refs[w['from_harmony']]} for t in policy.state_context.ties for w in windows):
                raise ValueError('PASSING_HELD_TIE_CUT')
        if joint_register:
            if hand_schedule is not early_schedule:
                raise ValueError('REGISTER_JOINT_PREPARED_SCHEDULE_BINDING')
            passings, changed_bass_bars = early_passings, early_changed_bass
        else:
            hand_schedule,passings,changed_bass_bars=prepared_schedule((intent['voicing'],intent['harmony']),
                voices,parts,measures,states,harmonies,instrument_cells,hand_schedule, grammar_policy=policy, source_seed=seed,
                **({'controlled':controlled} if intent['voicing'].get('algorithm') in ('global-contextual-voice-leading-v1','global-development-voice-leading-v1',
                    'global-advanced-functional-voice-leading-v1','global-strict-four-part-voice-leading-v1',
                    'global-phrase-role-voice-leading-v1') else {}))
        voicing_allocation=allocate(intent['voicing'],intent['harmony'],continuity,voices,parts,measures,
            states,harmonies,phrases,hand_schedule,passings, grammar_policy=policy, register_plan=register_plan,
            controlled=controlled, texture=texture)
        hand_pitches=voicing_allocation.pitches
        if getattr(texture, 'planned_textures', False):
            from .constrained_voicing import realize_texture_cells
            hand_schedule, hand_pitches, voicing_allocation = realize_texture_cells(
                voicing_allocation, hand_schedule, texture, voices)
        prepared_by_span={(s.voice_id,s.measure_index,s.start):s for s in hand_schedule}
    if instrument_cells is not None and policy.part_rhythm_plan.policy_id == "part-rhythm-cells-v2":
        from .part_rhythm import planned_entry
        entries = {v.voice_id: planned_entry(policy, v.part_id, intent["meter_unit"]) for v in voices}
        plan = replace(plan, voices=tuple(replace(v, entry_measure=entries[v.voice_id][0],
            entry_onset=entries[v.voice_id][1]) for v in plan.voices))
    if ensemble is not None:
        entries = {}
        for voice in voices:
            rests = next(v.rest_measures for v in plan.voices if v.voice_id == voice.voice_id)
            for measure in measures:
                if measure.number in rests:continue
                cursor = Fraction(0)
                if instrument_cells is not None:
                    entry_cells = part_cells(instrument_cells,voice.part_id,measure.number,Fraction(0),measure.duration)
                elif controlled is not None and controlled['kind'] == 'wind' and hasattr(policy, 'metric_rhythm'):
                    from .part_rhythm import metric_cells
                    tied = any(t.voice_id == voice.voice_id and measure.number in {t.from_measure, t.from_measure+1}
                        for t in policy.state_context.ties)
                    entry_cells = metric_cells(policy.metric_rhythm, voice, measure.number, Fraction(0),
                        measure.duration, _state(states, voice.semantic_staff_id, measure.number), metrics=metrics,
                        section_form=section_form, source_seed=seed, controlled=controlled,
                        force_attacks=tied)
                else:
                    raise ValueError('ENSEMBLE_CONTEXT_ENTRY_RHYTHM_OWNER_REQUIRED')
                for cell in entry_cells:
                    for index,d in enumerate(cell.durations):
                        if index not in cell.rest_indices:
                            entries.setdefault(voice.voice_id,(measure.number,cursor))
                        cursor += d.effective
                if voice.voice_id in entries:break
            if voice.voice_id not in entries:raise ValueError('ENSEMBLE_CONTEXT_NO_ACTIVE_SUBGROUP_MUSIC')
        plan=replace(plan,voices=tuple(replace(v,entry_measure=entries[v.voice_id][0],
            entry_onset=entries[v.voice_id][1]) for v in plan.voices))
    events, relations, decisions, extension_reservations = [], [], [], []
    bass_motion_attacks, bass_motion_previous = {}, {}
    from .phrase_distribution import WindMotion
    wind_motion = WindMotion(seed, intent.get("phrase_distribution"), harmonies)
    from score_data_generator.notation.pitch_motion import behavior_for, bass_descriptor, bass_selection_key
    motion_policy = intent.get("pitch_motion")
    harmony_indices = {h.harmony_id: index for index, h in enumerate(harmonies)}
    from score_data_generator.notation.tonal_context import selected as tonal_selected
    tonal = tonal_selected(policy)
    state_ties = None
    if hasattr(policy, "state_context"):
        from .state_context import TieObligations
        state_ties = TieObligations(policy.state_context, voices, measures,
            phrase_distribution=intent.get("phrase_distribution"),
            section_form=section_form,
            **({'prepared_leaves': chart_surface_ties} if chart_surface_ties is not None else {}),
            **({"tonal_states": states} if tonal else {}))
    from score_data_generator.notation.measure_repeats import selected_v2
    repeats=None
    if selected_v2(intent.get('measure_repeats')):
        from .repeat_allocation import RepeatAllocation
        repeats=RepeatAllocation(intent['measure_repeats'],parts,staves,voices,measures,states)
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
    beat_allocation = None
    if beat_v2(intent.get('beat_repeats')):
        from .repeat_allocation import BeatAllocation
        beat_allocation = BeatAllocation(intent['beat_repeats'],parts,staves,voices,measures,states,harmonies)
    from .rational_boundaries import BoundaryAllocation, group_id
    boundary_allocation=BoundaryAllocation(identity,policy.metric_rhythm) if cross_tuplets else None
    for vi, voice in enumerate(voices):
        part = next(p for p in parts if p.part_id == voice.part_id)
        staff = next(s for s in staves if s.staff_id == voice.semantic_staff_id)
        phrase_voice = next(p for p in plan.voices if p.voice_id == voice.voice_id)
        developed_wind_bass = (controlled is not None
            and form_graph(controlled)
            and controlled['policy']['bass_style'] == 'developed'
            and controlled['kind'] == 'wind' and voice.role == 'bass')
        entry_pending = (pickup and (len(parts) > 1 or controlled is not None and controlled['kind'] == 'wind')
            or sentence_selected(controlled)
            or texture is not None and getattr(texture, 'local_textures', False)
            and voice.voice_id == texture.accompaniment_voice)
        if sustained_chords and voice.role == 'broken_chord':
            texture.bind_melody(events)
        ordinal = 0
        for measure in measures:
            metric_phase = metrics[measure.number - 1].metric_phase if pickup else Fraction(0)
            event_identity=(target_identity if constrained and (voice.role not in {'melody','bass'}
                or intent['voicing']['algorithm']=='global-strict-four-part-voice-leading-v1' and voice.role=='melody'
                or (voice.voice_id,measure.number) in changed_bass_bars) else identity)
            prefix = f"e_{event_identity}_m{measure.number:03d}_{voice.voice_id}"
            if measure.number in phrase_voice.rest_measures:
                if beat_allocation is not None and beat_allocation.active(voice.voice_id,measure.number):
                    raise ValueError('BEAT_REPEAT_V2_PLANNED_REST_CONFLICT')
                events.append(MeasureRest(prefix + "_rest", prefix + "_rest", measure.number, Fraction(0), measure.duration,
                    NotatedDuration(1), "mrest", (), staff.staff_id, staff.staff_id, voice.voice_id, sound_kind=staff.sound_kind))
                continue
            state = _state(states, staff.staff_id, measure.number)
            hs = [h for h in harmonies if h.anchor.measure_index == measure.number]
            independent = voice.role in {"melody", "vocal_melody"}
            # Developed bass cells and attack indices belong to each actual
            # harmony interval, including changes inside a local measure.
            independent_rhythm = not developed_wind_bass and (independent or (
                hasattr(policy, "metric_rhythm") and (voice.role == "support" or controlled is not None and controlled['kind']=='wind')) or (
                beat_allocation is not None and beat_allocation.active(voice.voice_id,measure.number)))
            if event_realization_selected(chart_selection) and voice.role=='bass':
                independent_rhythm=False  # Existing bass cells remain harmonic-span owned.
            if constrained and intent['voicing']['algorithm'] in ('global-contextual-voice-leading-v1','global-development-voice-leading-v1',
                    'global-advanced-functional-voice-leading-v1','global-strict-four-part-voice-leading-v1',
                    'global-phrase-role-voice-leading-v1') and not independent:
                independent_rhythm=False
            segments = [(Fraction(0), measure.duration)] if independent_rhythm else [(h.anchor.onset, h.duration) for h in hs]
            # A clef state is an explicit event boundary even when an
            # accompaniment's harmonic span would otherwise cross it.
            cuts = [s.onset for s in states if s.staff_id == staff.staff_id and s.measure_index == measure.number and s.onset]
            if state_ties is not None:
                # Selected clefs must land on existing attacks. They never split cells.
                cuts = []
            from score_data_generator.notation.metric_segments import selected as segmented
            if segmented(policy):
                cuts=sorted({s.onset for s in states if s.staff_id==staff.staff_id
                    and s.measure_index==measure.number and s.onset})
            segments = [(a, b - a) for start, duration in segments for a, b in zip(
                [start, *(c for c in cuts if start < c < start + duration)],
                [*(c for c in cuts if start < c < start + duration), start + duration])]
            joint_bar = joint is not None and joint.active(voice.voice_id, measure.number)
            if joint_bar:
                # These rhythm cells are selected before event IDs/durations.
                # Harmonic changes at quarter boundaries remain real pitch
                # choices within them; ordinary suffix cells retain each span.
                half = Fraction(1, 2)
                segments = [(Fraction(0), half), *((max(start, half), start + duration - max(start, half))
                    for start, duration in segments if start + duration > half)]
            cell_index = 0
            for start, duration in segments:
                if ensemble is not None:
                    part = ensemble.part(voice, measure.number, start)
                    state = _state(states, staff.staff_id, measure.number, start)
                if segmented(policy):state=_state(states,staff.staff_id,measure.number,start)
                target = rhythm_requirements.get(measure.number) if vi == 0 and start == 0 else None
                role = "held" if voice.role in {"block_chord", "support"} and not target else voice.role
                if joint is not None and voice.voice_id == joint.beam_voice:
                    # The extra voice contributes one motion gesture, then
                    # sustained harmony above the independent accompaniment.
                    # Allocate that rhythm here, not a second rapid packet.
                    role = "held"
                complexity = "medium" if policy.style == "naturalistic" and density == "dense" else density
                fallback = lambda: _cells(
                    random.Random(component_seed(rhythm_seed, f"{voice.voice_id}:{measure.number}:{start}")),
                    duration, state, complexity, role, target, start=start,
                    align_tuplets_to_groups=bool(texture and texture.meter_aware),
                    mixed_tuplet=getattr(policy, "mixed_tuplet", None), nested_tuplet=getattr(policy, "nested_tuplet", None),
                    bar_meter_timeline=hasattr(policy, "meter_timeline"))
                prepared_span = (prepared_by_span[(voice.voice_id, measure.number, start)]
                                 if prepared_by_span is not None else None)
                if prepared_span is not None:
                    if (prepared_span.duration != duration or prepared_span.cell_index_before != cell_index
                            or prepared_span.ordinal_before != ordinal or prepared_span.state != state):
                        raise ValueError("PIANO_LAYOUT_MATERIALIZATION_SCHEDULE_BINDING")
                    cells = prepared_span.cells
                elif pickup and measure.number == 1 and len(parts)>1 and voice.role != 'melody':
                    # The pickup is a short source measure, not a complete-bar
                    # rest and not a fictitious prelude before source time zero.
                    cells = tuple(Cell((d,), rest_indices=(0,)) for d in durations_for(duration))
                elif instrument_cells is not None:
                    cells = part_cells(instrument_cells, part.part_id, measure.number, start, duration)
                elif developed_wind_bass:
                    from score_data_generator.notation.developed_bass import rhythm as bass_rhythm
                    declared = next(h for h in intent['harmony']['events'] if h['measure_index'] == measure.number
                        and Fraction(*h['onset']) == start and Fraction(*h['duration']) == duration)
                    cells = tuple(Cell((NotatedDuration(base, dots),), rest_indices=(0,) if rest else ()) for base, dots, rest in
                        bass_rhythm(controlled, voice.voice_id, measure.number, duration,
                            fixed='octave' in (declared['bass'] or {}), onset=start))
                elif hasattr(policy, "metric_rhythm") and (voice.role in {"melody", "support"} or controlled is not None and controlled['kind']=='wind'):
                    from .part_rhythm import metric_cells
                    tied = any(t.voice_id == voice.voice_id and measure.number in {t.from_measure, t.from_measure + 1}
                        for t in policy.state_context.ties)
                    cells = metric_cells(policy.metric_rhythm, voice, measure.number, start, duration, state,
                        metrics=metrics,
                        section_form=section_form, source_seed=seed, controlled=controlled, force_attacks=tied,
                        **({'metric_phase': metric_phase} if pickup else {}))
                else:
                    cells = joint.cells(voice.voice_id) if joint_bar and start == 0 else texture.cells(
                        voice, measure.number, start, duration, target, state, fallback) if texture else fallback()
                if chart_pitches is not None:
                    from score_data_generator.notation.guitar_chart import realization_cells
                    cells=realization_cells(cells,hs,start)
                if repeats is not None:
                    cells=repeats.cells(voice.voice_id,measure.number,start,duration,cells,
                        explicit=instrument_cells is not None)
                if beat_allocation is not None:
                    cells=beat_allocation.cells(voice.voice_id,measure.number,start,duration,cells)
                extension_cells = prepared_span.constraints if prepared_span is not None else ()
                if prepared_span is None and planned_extensions and voice.role == "broken_chord":
                    from .planned_extensions import reserve_interval
                    active_interval = next(h for h in hs if h.anchor.onset == start)
                    extension_cells = reserve_interval(active_interval, voice, cells,
                        start=start, cell_index=cell_index,
                        pattern=texture.pattern_for_voice(voice.voice_id, measure.number))
                if entry_pending:
                    # Bind entry to the already selected packet before its
                    # Events exist. Pickup silence may delay a whole voice or
                    # an ordinary body rest may delay its first local attack.
                    # Local accompaniment may differ from the initial bar
                    # pattern, so its selected cells also own the entry.
                    cursor = start
                    for entry_cell in cells:
                        for index, notated in enumerate(entry_cell.durations):
                            active_harmony = max((h for h in hs if h.anchor.onset <= cursor),
                                key=lambda h: h.anchor.onset)
                            silent = (index in entry_cell.rest_indices
                                or response and voice.role in {'bass', 'broken_chord'} and no_chord(active_harmony))
                            if not silent:
                                plan = replace(plan, voices=tuple(replace(row,
                                    entry_measure=measure.number, entry_onset=cursor)
                                    if row.voice_id == voice.voice_id else row for row in plan.voices))
                                entry_pending = False
                                break
                            cursor += notated.effective
                        if not entry_pending:
                            break
                sampled_last_attack = None
                if (controlled is not None and controlled['kind'] == 'wind'
                        and controlled['policy']['policy_id'] in RULE_SAMPLING_POLICIES and independent):
                    cursor = start
                    for planned_cell in cells:
                        for index, value in enumerate(planned_cell.durations):
                            if index not in planned_cell.rest_indices:
                                sampled_last_attack = cursor
                            cursor += value.effective
                onset = start
                for cell in cells:
                    cell_index += 1
                    beam_id = f"beam_{prefix}_{cell_index:02d}" if cell.beam and len(cell.durations) > 1 else None
                    beam_count = getattr(cell, "local_beam_size", None) or len(cell.durations)
                    ratio = getattr(cell, "outer_ratio", cell.durations[0].tuplet_ratio)
                    inner_range = getattr(cell, "inner_range", None)
                    rational_groups = getattr(cell, "rational_groups", ())
                    tuplet_id = f"tuplet_{prefix}_{cell_index:02d}" if ratio else None
                    if getattr(cell,'global_fragments',()):
                        tuplet_id=group_id(identity,voice.voice_id,cell.global_window)
                        if cell.global_beam:beam_id=tuplet_id+'_beam'
                    members, cell_onset = [], onset
                    phrase = next(p for p in phrases if p.voice_id == voice.voice_id and p.start_measure <= measure.number <= p.end_measure)
                    for j, notated in enumerate(cell.durations):
                        event_id = f"{prefix}_c{cell_index:02d}_n{j:02d}"
                        joint_prefix = joint_bar and onset < Fraction(1, 2)
                        display = joint.display(voice.voice_id, onset) if joint_prefix else staff.staff_id
                        if texture and not joint_prefix:
                            display = texture.display(voice.voice_id, measure.number, onset, display)
                        active = _state(states, staff.staff_id, measure.number, onset)
                        harmony = max((h for h in hs if h.anchor.onset <= onset), key=lambda h: h.anchor.onset)
                        constraints = tuple(c for c in extension_cells if c.event_onset == onset)
                        continued=boundary_allocation.required(voice.voice_id,cell,j) if boundary_allocation else None
                        repeated=repeats.value(voice.voice_id,measure.number,onset,notated) if repeats else None
                        beat_value=beat_allocation.value(voice.voice_id,measure.number,onset,notated) if beat_allocation else None
                        if beat_value is not None:
                            if repeated is not None:raise ValueError('BEAT_REPEAT_MULTIPLE_OWNERS')
                            repeated=beat_value
                        if ensemble is not None:
                            unison = ensemble.value(voice, measure.number, onset, notated)
                            if unison is not None:
                                if repeated is not None or continued is not None:
                                    raise ValueError('ENSEMBLE_CONTEXT_DUPLICATE_EVENT_AUTHORITY')
                                repeated = unison
                        if continued is not None:
                            notes=tuple(Note(event_id,n.written_pitch,n.sounding_midi) for n in continued)
                            cls=PitchedEvent;kind='note' if notes else 'rest'
                            if continuity is not None and notes:
                                prior=continuity.previous.get(voice.voice_id)
                                absolute=metrics[measure.number-1].absolute_start+onset
                                if prior is None or prior['end']!=absolute:
                                    raise ValueError('RATIONAL_CONTINUITY_HELD_BOUNDARY')
                                prior['end']=absolute+notated.effective
                        elif repeated is not None:
                            kind,values=repeated;cls=PitchedEvent
                            notes=tuple(Note(event_id if kind=='note' else f'{event_id}_n{k+1}',
                                pitch,sounding,accidental_display=accidental)
                                for k,(pitch,sounding,accidental) in enumerate(values))
                        elif j in cell.rest_indices or chart_pitches is not None and chart_pitches[harmony.harmony_id] is None:
                            notes, cls, kind = (), UnpitchedEvent if staff.sound_kind == 'unpitched' else PitchedEvent, "rest"
                            if response and voice.role in {"bass", "broken_chord"} and no_chord(harmony):
                                continuity.interrupt(voice.voice_id)
                        elif staff.sound_kind == "unpitched":
                            notes, cls, kind = (UnpitchedHit(event_id, "snare", 0, "normal", "ordinary", 38),), UnpitchedEvent, "note"
                        else:
                            center = (part.declared_range.written_min + part.declared_range.written_max) // 2
                            if part.instrument_id == "piano":
                                center = 48 if voice.role == "bass" else 67
                            if joint is not None and voice.voice_id == joint.beam_voice:
                                center = 76
                            if joint_prefix:
                                center = joint.center(voice.voice_id, onset)
                            elif texture and voice.voice_id in texture.voices:
                                center = texture.center(voice.voice_id, display)
                            from score_data_generator.notation.register_plan import window_for
                            register_window = window_for(register_plan, voice.voice_id, measure.number)
                            if register_window is not None:
                                center = register_window['center_midi']
                            nc_melody = response and no_chord(harmony) and voice.role == "melody"
                            harmonic = (list(sustained_chords[measure.number]) if sustained_chords
                                else [] if nc_melody else _chord_pitches(part, harmony))
                            if register_window is not None:
                                harmonic = [p for p in harmonic if register_window['written_min'] <= p.midi <= register_window['written_max']]
                                if not harmonic and not nc_melody:
                                    raise ValueError('REGISTER_PLAN_HARMONIC_CAPACITY')
                            if part.instrument_id == "piano":
                                from .piano_notation import ottava_displacement
                                displacement = ottava_displacement(intent,
                                    next(s for s in staves if s.staff_id == display), part, staves)
                                harmonic = [p for p in harmonic if part.declared_range.sounding_min <=
                                    p.midi + part.transposition_semitones + 12 * displacement <= part.declared_range.sounding_max]
                                if not harmonic and not nc_melody:
                                    raise ValueError("GRAMMAR_OTTAVA_HARMONIC_REGISTER_CONFLICT")
                            harmonic.sort(key=lambda p: (abs(p.midi - center), p.midi))
                            if chart_event_rows is not None:
                                row=chart_event_rows[voice.voice_id,measure.number,onset]
                                domain=chart_surface_pitches.get((voice.voice_id,measure.number,onset),harmonic)
                                selected=[]
                                for midi,_,_ in row['positions']:
                                    # A prepared structural shape can contain the
                                    # same written pitch on two strings. The event
                                    # planner has already selected one string leaf;
                                    # identical spellings are one spelling candidate.
                                    match=list(dict.fromkeys(p for p in domain
                                        if p.midi+part.transposition_semitones==midi))
                                    if len(match)!=1:
                                        raise ValueError('GUITAR_REALIZATION_WRITTEN_SPELLING_DOMAIN:'
                                            + repr(dict(voice_id=voice.voice_id,measure=measure.number,
                                                onset=str(onset),sounding_midi=midi,positions=row['positions'],
                                                written_domain=[(p.step,p.octave,p.alter,p.midi) for p in domain],
                                                register_window=register_window,
                                                transposition=part.transposition_semitones)))
                                    selected.append(match[0])
                            elif chart_surface_pitches is not None and (voice.voice_id, measure.number, onset) in chart_surface_pitches:
                                selected = list(chart_surface_pitches[voice.voice_id, measure.number, onset])
                            elif chart_pitches is not None:
                                actual=sorted(p for p in chart_pitches[harmony.harmony_id].sounding_midi if p is not None)
                                selected=[]
                                for pitch in actual:
                                    match=[p for p in harmonic if p.midi+part.transposition_semitones==pitch]
                                    if len(match)!=1:raise ValueError(f'GUITAR_CHART_WRITTEN_SPELLING_DOMAIN:{pitch}:{[(p.midi,p.step,p.alter) for p in harmonic]}:{part.transposition_semitones}')
                                    selected.append(match[0])
                            elif hand_pitches is not None:
                                selected = hand_pitches[(voice.voice_id, measure.number, onset)]
                            elif continuity is not None:
                                form_choice = {}
                                if (section_form is not None and voice.role == 'melody'
                                        and intent.get('score_variation', {}).get('policy_id') in RULE_SAMPLING_POLICIES):
                                    prior = [e for e in events if e.voice_id == voice.voice_id and e.notes]
                                    incoming = {e.event_id for e in prior if state_ties is not None
                                        and (e.voice_id, e.measure_index) in state_ties.rows and not e.onset}
                                    form_choice = {'form_index': sum(phrase.start_measure <= e.measure_index <= phrase.end_measure
                                        and e.event_id not in incoming for e in prior),
                                        'form_cadence': phrase.cadence != 'continuation'
                                            and measure.number == phrase.end_measure and onset + notated.effective == measure.duration}
                                required_pitches = (state_ties.required_pitches(voice, measure.number, onset, events)
                                    if state_ties is not None and hasattr(policy, 'metric_rhythm') else ())
                                if (intent.get('score_variation', {}).get('policy_id') in RULE_SAMPLING_POLICIES
                                        and voice.role == 'bass'):
                                    from score_data_generator.notation.harmony_timeline import structural_pitch
                                    lock = structural_pitch(intent['harmony'], harmony_indices[harmony.harmony_id], harmony)
                                    if lock is not None:
                                        exact = tuple(p for p in harmonic if p.midi + part.transposition_semitones == lock[0])
                                        if len(exact) != 1 or required_pitches and required_pitches != exact:
                                            raise ValueError('RULE_MUSIC_STRUCTURAL_BASS_DOMAIN')
                                        required_pitches = exact
                                selected = continuity.choose(voice, part, active, harmony, hs[-1], phrase,
                                    measure.number, onset, notated.effective, ordinal,
                                    accompaniment_pattern=texture.pattern_for_voice(voice.voice_id, measure.number)
                                        if texture and hasattr(texture, 'pattern_for_voice') else None,
                                    required_pitches=required_pitches,
                                    **({"extension_degrees": tuple(c.degree for c in constraints)}
                                       if constraints else {}), **form_choice)
                            elif wind_motion.active(voice):
                                selected = [wind_motion.choose(voice, part, active, harmony, hs[-1], phrase,
                                    measure.number, onset, notated.effective, ordinal, measure.duration)]
                            elif controlled is not None and controlled['kind']=='wind' and independent:
                                from .continuity import form_melody_pitch
                                prior=[e for e in events if e.voice_id==voice.voice_id and e.notes]
                                tied_ids={e.event_id for e in prior if state_ties is not None and
                                    (e.voice_id,e.measure_index) in state_ties.rows and e.onset==0}
                                index=sum(phrase.start_measure<=e.measure_index<=phrase.end_measure and e.event_id not in tied_ids for e in prior)
                                previous=prior[-1].notes[0].written_pitch.diatonic if prior else None
                                selected=[form_melody_pitch(part,active,phrase,index,
                                    register_window['written_min'],register_window['written_max'],center,previous=previous,
                                    cadence=harmony if phrase.cadence!='continuation' and measure.number==phrase.end_measure
                                        and (onset == sampled_last_attack if sampled_last_attack is not None else
                                            onset+notated.effective==measure.duration) else None)]
                            elif independent and not joint_prefix:
                                selected=[independent_pitch(part,active,harmony,hs[-1],phrase,ordinal,
                                    measure.number,onset,notated.effective,measure.duration,phrase_voice.register_direction,
                                    register_window=register_window)]
                            elif voice.role == 'broken_chord' and sustained_chords:
                                midi = texture.arpeggio_path[measure.number, onset]
                                selected = [p for p in harmonic if p.midi == midi]
                                if len(selected) != 1:
                                    raise ValueError('SUSTAINED_ARPEGGIO_HARMONY')
                            elif (voice.role == 'bass' and sustained_chords and harmony.bass_step is None
                                  and texture.bass_domains):
                                midi = texture.bass_path[measure.number, onset]
                                selected = [p for p in harmonic if p.midi == midi]
                                if len(selected) != 1:
                                    raise ValueError('SUSTAINED_BASS_HARMONY')
                            elif voice.role == "block_chord":
                                selected = sorted(harmonic[:3], key=lambda p: p.midi)
                            elif voice.role == "bass":
                                pc = _pc(harmony.bass_step or harmony.root_step, harmony.bass_alter if harmony.bass_step else harmony.root_alter)
                                selected = [next((p for p in harmonic if (p.midi + part.transposition_semitones) % 12 == pc), harmonic[0])]
                                from score_data_generator.notation.harmony_timeline import structural_pitch
                                required = structural_pitch(intent['harmony'],harmony_indices[harmony.harmony_id],harmony)
                                if required is not None:
                                    selected = [p for p in harmonic if p.midi+part.transposition_semitones == required[0]]
                                    if len(selected)!=1:
                                        raise ValueError(f'HARMONY_TIMELINE_BASS_REGISTER:measure={measure.number}:required={required}:candidates={[(p.midi, p.step, p.alter) for p in harmonic]}:range={part.declared_range}')
                                if behavior_for(motion_policy, voice.part_id, voice.voice_id) == "chordal_bass":
                                    if harmony.bass_step is not None or getattr(harmony, "harmony_kind", None) == "no_chord":
                                        raise ValueError("PITCH_MOTION_FIXED_OR_NC_BASS_CONFLICT")
                                    key = (voice.voice_id, harmony.harmony_id)
                                    attack = bass_motion_attacks.get(key, 0)
                                    cadence = (phrase.cadence != "continuation" and measure.number == phrase.end_measure
                                        and onset + notated.effective == measure.duration)
                                    if attack == 0 or cadence:
                                        if (selected[0].midi + part.transposition_semitones) % 12 != pc:
                                            raise ValueError("PITCH_MOTION_STRUCTURAL_ROOT_CAPACITY")
                                    else:
                                        legal = [p for p in harmonic if part.declared_range.sounding_min <=
                                            p.midi + part.transposition_semitones <= part.declared_range.sounding_max]
                                        harmonic_members = sorted({p.midi % 12 for p in legal},
                                            key=lambda value: ((value + part.transposition_semitones - pc) % 12, value))
                                        if not harmonic_members:
                                            raise ValueError("PITCH_MOTION_BASS_REGISTER_CAPACITY")
                                        descriptor = bass_descriptor(seed, motion_policy, voice.voice_id,
                                            phrase.start_measure, harmony_indices[harmony.harmony_id], attack, len(harmonic_members))
                                        target_pc = harmonic_members[descriptor["member_index"]]
                                        previous_midi = bass_motion_previous.get(voice.voice_id)
                                        selected = [min(legal, key=lambda p: bass_selection_key(
                                            (p.midi, p.diatonic, p.alter), target_pc, previous_midi, center))]
                                    bass_motion_attacks[key] = attack + 1
                                from score_data_generator.notation.developed_bass import octave_selected as developed, domain as bass_domain, monophonic_choice
                                if developed(controlled):
                                    from score_data_generator.core.wire import json_value
                                    key = (voice.voice_id, harmony.harmony_id)
                                    values, _ = bass_domain(controlled, voice.voice_id, measure.number,
                                        bass_motion_attacks.get(key, 0), json_value(harmony),
                                        intent['harmony']['events'][harmony_indices[harmony.harmony_id]], register_window,
                                        cadence=phrase.cadence != 'continuation' and measure.number == phrase.end_measure
                                            and onset+notated.effective == measure.duration)
                                    chosen = monophonic_choice(values, center+part.transposition_semitones,
                                        bass_motion_previous.get(voice.voice_id))
                                    selected = [p for p in harmonic if p.midi+part.transposition_semitones == chosen[0]]
                                    if len(selected) != 1: raise ValueError('DEVELOPED_BASS_WRITTEN_DOMAIN')
                                    bass_motion_attacks[key] = bass_motion_attacks.get(key, 0) + 1
                                    bass_motion_previous[voice.voice_id] = chosen[0]
                            else:
                                index = ordinal + (ensemble.member_offset(voice,measure.number) if ensemble else 0) + ((0 if phrase.transform == 'harmonic_owner' and not phrase.motive_degrees else phrase.motive_degrees[ordinal % len(phrase.motive_degrees)])
                                    if section_form is not None else 0)
                                selected = [harmonic[index % min(4, len(harmonic))]]
                            if texture and not joint_prefix and continuity is None:
                                selected = texture.pitches(voice, measure.number, onset, notated.effective, selected, harmonic, phrase, active)
                            # A prepared tonal graph already owns harmonic spelling
                            # and directional nonchords. Do not respell its chosen
                            # chord tone as a free melodic-minor scale tone.
                            if (hand_pitches is None and chart_event_rows is None and tonal and continuity is None and independent
                                    and not (texture and voice.voice_id in texture.voices)
                                    and active.key_mode == "minor" and active.minor_policy == "melodic"):
                                from .state_context import incoming_direction
                                selected = [spelled_scale_pitch(p.diatonic, active.key_fifths,
                                    active.key_mode, active.minor_policy,
                                    ascending=incoming_direction(events, voice.voice_id, p.diatonic)) for p in selected]
                            if state_ties is not None:
                                planned_guitar_pitches=tuple(selected) if chart_event_rows is not None else None
                                selected = state_ties.pitches(voice, measure.number, onset, selected, events, part, texture,
                                    **({"duration": notated.effective,
                                        "cadence": phrase.cadence != "continuation" and measure.number == phrase.end_measure
                                            and onset + notated.effective == measure.duration} if tonal else {}))
                            if chart_event_rows is not None and state_ties is not None and tuple(selected)!=planned_guitar_pitches:
                                raise ValueError('GUITAR_REALIZATION_TIE_PREPLAN_MISMATCH')
                            if register_window is not None and any(not register_window['written_min'] <= p.midi <= register_window['written_max'] for p in selected):
                                raise ValueError('REGISTER_PLAN_REQUIRED_PITCH_OR_TIE_CONFLICT')
                            wind_motion.observe(voice, selected)
                            if behavior_for(motion_policy, voice.part_id, voice.voice_id) == "chordal_bass":
                                bass_motion_previous[voice.voice_id] = selected[0].midi
                            if nc_melody and any(not part.declared_range.sounding_min <=
                                    p.midi + part.transposition_semitones + 12 * displacement <=
                                    part.declared_range.sounding_max for p in selected):
                                raise ValueError("GRAMMAR_OTTAVA_HARMONIC_REGISTER_CONFLICT")
                            kind, cls = ("chord" if len(selected) > 1 else "note"), PitchedEvent
                            notes = tuple(Note(event_id if kind == "note" else f"{event_id}_n{k + 1}", p,
                                p.midi + part.transposition_semitones) for k, p in enumerate(selected))
                        if constraints:
                            from .planned_extensions import bind_constraints
                            extension_reservations.extend(bind_constraints(
                                constraints, part, active, harmony, event_id, notes))
                        if repeats is not None:
                            repeats.record(voice.voice_id,measure.number,onset,notated,kind,notes)
                        if beat_allocation is not None:
                            beat_allocation.record(voice.voice_id,measure.number,onset,notated,kind,notes)
                        if ensemble is not None:
                            ensemble.record(voice,measure.number,onset,notated,kind,notes)
                        events.append(cls(event_id, event_id, measure.number, onset, notated.effective, notated, kind,
                            notes, staff.staff_id, display, voice.voice_id, beam_id if j < beam_count else None,
                            tuplet_id + cell.rational_owners[j] if rational_groups else
                            tuplet_id + "_inner" if inner_range and inner_range[0] <= j < inner_range[1] else tuplet_id))
                        if boundary_allocation:
                            boundary_allocation.record(voice.voice_id,cell,j,events[-1],relations)
                        members.append(event_id)
                        onset += notated.effective
                        if continued is None and (continuity_policy is None or continuity_policy.policy_id != "role-aware-phrase-continuity-v2" or notes):
                            ordinal += 1
                    if beam_id and not getattr(cell,'global_beam',False):
                        presentation = getattr(policy, "tuplet_presentation", None)
                        subdivision = presentation.beam_subdivision if presentation is not None and ratio else 0
                        levels = tuple(d.beam_level for d in cell.durations[:beam_count])
                        breaks = tuple(BeamBreak(members[i-1], 1) for i in range(subdivision,beam_count,subdivision)) if subdivision and min(levels)>1 else ()
                        relations.append(Relation(beam_id, "beam", tuple(members[:beam_count]), staff_id=staff.staff_id,
                            voice_id=voice.voice_id, value="mixed" if (joint_bar and cell_onset == 0 and voice.voice_id == joint.beam_voice)
                            or texture and (len({e.display_staff_id for e in events[-len(members):]}) > 1
                                or texture.meter_aware and any(e.display_staff_id!=e.semantic_staff_id for e in events[-len(members):])) else None,
                            beam_levels=levels, breaks=breaks))
                    if tuplet_id:
                        if getattr(cell,'global_fragments',()):
                            pass  # Bind the source group after every bar fragment exists.
                        elif rational_groups:
                            from score_data_generator.core.nested_tuplets import NestedTupletRelation
                            for group in rational_groups:
                                relations.append(NestedTupletRelation(tuplet_id + group['key'], 'tuplet',
                                    tuple(members[group['lo']:group['hi']]), staff_id=staff.staff_id,
                                    voice_id=voice.voice_id, ratio=group['ratio'],
                                    parent_tuplet_id=tuplet_id + group['parent'] if group['parent'] is not None else None))
                        elif inner_range:
                            from score_data_generator.core.nested_tuplets import NestedTupletRelation
                            relations.append(NestedTupletRelation(tuplet_id, "tuplet", tuple(members),
                                staff_id=staff.staff_id, voice_id=voice.voice_id, ratio=ratio))
                            relations.append(NestedTupletRelation(tuplet_id + "_inner", "tuplet",
                                tuple(members[inner_range[0]:inner_range[1]]), staff_id=staff.staff_id,
                                voice_id=voice.voice_id, ratio=(cell.inner_ratio if hasattr(policy, "metric_rhythm")
                                    else policy.nested_tuplet.inner_ratio), parent_tuplet_id=tuplet_id))
                        else:
                            relations.append(Relation(tuplet_id, "tuplet", tuple(members), staff_id=staff.staff_id, voice_id=voice.voice_id, ratio=ratio))
                    decisions.append(GrammarCell(voice.voice_id, measure.number, cell_onset, cell.durations, tuple(members),
                        "strong" if cell_onset + metric_phase == 0 else "weak"))
                if onset != start + duration:
                    raise ValueError("GRAMMAR_EXACT_CELL_DURATION")
        if entry_pending:
            raise ValueError('METRIC_PICKUP_NO_PLANNED_PITCHED_ENTRY')
    if boundary_allocation:
        relations.extend(boundary_allocation.relations())
    if state_ties is not None:
        relations.extend(state_ties.relations(identity, events))
    if hasattr(policy, "metric_rhythm"):
        for row in policy.metric_rhythm.slurs or ():
            members = [e for e in events if e.voice_id == row.voice_id and e.measure_index == row.measure_index
                and e.notes and e.tuplet_group_id is None]
            if getattr(row,'group',None) is not None:
                if metrics is None:
                    metrics = metric_context_from_grammar(policy,(intent['meter_count'],intent['meter_unit']),
                        policy.beat_groups,len(measures))
                left,right = metrics[row.measure_index-1].group_intervals[row.group]
                members = [e for e in members if left <= e.onset and e.onset+e.duration <= right]
                if sum((e.duration for e in members),Fraction()) != right-left:
                    raise ValueError('METRIC_SLUR_MUST_SOUND_CONTINUOUSLY')
            if len(members) < 2:
                raise ValueError("METRIC_SLUR_TWO_ORDINARY_ATTACKS_REQUIRED")
            first, last = members[0], members[-1]
            relations.append(Relation(f"slur_{identity}_metric_{row.voice_id}_{row.measure_index}", "slur",
                (first.event_id, last.event_id), (first.notes[0].note_id, last.notes[0].note_id),
                first.semantic_staff_id, row.voice_id))
    if "relation:tie" in policy.rhythm_targets:
        primary = sorted((e for e in events if e.voice_id == voices[0].voice_id and e.notes), key=lambda e: (e.measure_index, e.onset))
        pair = next(((a, b) for a, b in zip(primary, primary[1:]) if b.measure_index == a.measure_index + 1), None)
        if pair is None:
            raise ValueError("GRAMMAR_NO_CROSSBAR_TIE_BOUNDARY")
        first, last = pair
        last = replace(last, notes=(replace(last.notes[0], written_pitch=first.notes[0].written_pitch,
            sounding_midi=first.notes[0].sounding_midi),))
        events = [last if e.event_id == last.event_id else e for e in events]
        relations.append(Relation(f"tie_{identity}_grammar", "tie", (first.event_id, last.event_id),
            (first.notes[0].note_id, last.notes[0].note_id), first.semantic_staff_id, first.voice_id))
    # Cadence resolutions and cross-bar ties are already known. Resolve the
    # melodic-minor sixth/seventh from the actual incoming contour, including
    # a changed key after silence, rather than from a pre-cadence oscillator.
    melody_ids = {v.voice_id for v in voices if v.role in {"melody", "vocal_melody"}}
    previous, directions, replacements = {}, {}, {}
    tied_ends = {r.event_ids[-1]: r.event_ids[0] for r in relations if r.kind == "tie"}
    for event in sorted(events, key=lambda e: (e.voice_id, e.measure_index, e.onset)):
        if chart_event_rows is not None or tonal or continuity is not None or event.voice_id not in melody_ids or not event.notes:
            continue
        if texture and event.voice_id in texture.voices:
            # The piano allocation has already selected every independent
            # chord leaf and retained tie pitch, before event construction.
            continue
        state = _state(states, event.semantic_staff_id, event.measure_index, event.onset)
        pitch = event.notes[0].written_pitch
        prior = previous.get(event.voice_id)
        if prior is not None and pitch.diatonic != prior:
            directions[event.voice_id] = pitch.diatonic > prior
        ascending = directions.get(event.voice_id, True)
        if event.event_id in tied_ends:
            first = replacements[tied_ends[event.event_id]]
            pitch = first.notes[0].written_pitch
        elif state.key_mode == "minor" and state.minor_policy == "melodic":
            pitch = spelled_scale_pitch(pitch.diatonic, state.key_fifths, state.key_mode, state.minor_policy, ascending=ascending)
        event = replace(event, notes=(replace(event.notes[0], written_pitch=pitch,
            sounding_midi=pitch.midi + state.transposition_semitones),))
        replacements[event.event_id] = event
        previous[event.voice_id] = pitch.diatonic
    events = [replacements.get(e.event_id, e) for e in events]
    if texture:
        relations.extend(texture.relations(identity, events))
    grammar_plan = GrammarPlan(policy, phrase_seed, rhythm_seed, harmony_seed, phrases, tuple(decisions), harmonic_decisions)
    if continuity is not None:
        from score_data_generator.core.grammar import ContinuityGrammarPlan
        grammar_plan = ContinuityGrammarPlan(**{k: getattr(grammar_plan, k) for k in GrammarPlan.__dataclass_fields__},
            continuity_phrases=continuity.phrases)
        if planned_extensions:
            from score_data_generator.core.grammar import PlannedExtensionGrammarPlan
            from score_data_generator.notation.planned_extensions import ALGORITHM, GROUPED_ALGORITHM
            grammar_plan = PlannedExtensionGrammarPlan(
                **{k: getattr(grammar_plan, k) for k in ContinuityGrammarPlan.__dataclass_fields__},
                extension_algorithm=GROUPED_ALGORITHM if grouped else ALGORITHM,
                extension_reservations=tuple(extension_reservations),
                candidate_counts=tuple(continuity.candidate_counts))
        if composable_hand:
            from score_data_generator.core.grammar import (
                HandAllocation, HandContinuityGrammarPlan, HandPlannedExtensionGrammarPlan)
            from score_data_generator.notation.piano_layout import EXTENSION_ALGORITHM, WINDOW_ALGORITHM
            base = type(grammar_plan)
            hand_type = HandPlannedExtensionGrammarPlan if planned_extensions else HandContinuityGrammarPlan
            if hasattr(continuity, 'register_window_receipt'):
                from score_data_generator.core.grammar import RegisterHandAllocation
                allocation = RegisterHandAllocation(WINDOW_ALGORITHM, tuple(hand_candidate_rows),
                    continuity.register_window_receipt)
            else:
                allocation = HandAllocation(EXTENSION_ALGORITHM, tuple(hand_candidate_rows))
            grammar_plan = hand_type(**{k: getattr(grammar_plan, k) for k in base.__dataclass_fields__},
                hand_allocation=allocation)
    polyphony = None
    if texture is not None:
        polyphony = (texture.bind(events, harmonies=harmonies, states=states)
                     if hasattr(texture, "bind") else texture.plan)
    return (tuple(events), tuple(relations), states, harmonies, plan, grammar_plan,
        voicing_allocation.bind(events) if voicing_allocation is not None else None, register_plan, polyphony)
