"""Independent actual-interval, rhythm-cell and extension witnesses.

Requirements come from the source harmony and the public A1 bar rhythm. Stored
reservations and counters are compared with these reconstructed facts; neither
is an instruction to the reader. This module imports no composer or typed core.
"""
from fractions import Fraction
from itertools import combinations

from score_data_generator.notation.accompaniment_patterns import POLICY as A1, pattern_for_measure
from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY, recipe_tones
from score_data_generator.notation.meter_timeline import selected as grouped_meter
from .contract import require
from .grouped_graph import _index, _ratio

ALGORITHM = "planned-extension-reservations-v1"
GROUPED_ALGORITHM = "grouped-planned-extension-reservations-v1"
MAX_POOL = 25
MAX_ENUMERATED = 2300
RESERVATION_FIELDS = {"harmony_id", "voice_id", "measure_index", "cell_onset", "cell_index",
    "event_onset", "degree", "event_id", "note_id", "written_pitch", "sounding_midi"}
COUNT_FIELDS = {"voice_id", "measure_index", "onset", "pool_count", "enumerated_count",
    "legal_count", "scored_count"}
NATURALS = (0, 2, 4, 5, 7, 9, 11)


def composable(source):
    value = source.get("composition")
    return type(value) is dict and value.get("policy_id") == "composable-music-v1"


def planned_extensions(source):
    plan = source.get("structured_harmony")
    return (composable(source) and type(source.get("grammar_plan")) is dict
        and type(plan) is dict and type(plan.get("policy")) is dict
        and plan["policy"].get("policy_id") == EXTENSIONS_POLICY)


def _rational(value):
    fraction = _ratio(value)
    require(value == {"numerator": fraction.numerator, "denominator": fraction.denominator},
        "PLANNED_EXTENSION_CANONICAL_TIME")
    return fraction


def _wire_ratio(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def required_degrees(harmony):
    """Surviving degree origins, including altered compound spellings."""
    require(harmony.get("semantic_policy") == EXTENSIONS_POLICY,
        "PLANNED_EXTENSION_HARMONY_POLICY")
    tones = recipe_tones({"kind": harmony["harmony_kind"], "quality": harmony["quality"],
        "degrees": harmony["degrees"]}, policy_id=EXTENSIONS_POLICY)
    return tuple(sorted((degree, interval) for degree, interval in tones if degree >= 11))


def degree_spellings(harmony, degree, interval, lower, upper):
    """Reconstruct a named compound degree, rather than accept its pitch class."""
    result = []
    for octave in range(1, 8):
        root_degree = 7 * octave + "cdefgab".index(harmony["root_step"])
        root_midi = 12 * (octave + 1) + NATURALS[root_degree % 7] + harmony["root_alter"]
        diatonic, midi = root_degree + degree - 1, root_midi + interval
        alteration = midi - (12 * (diatonic // 7 + 1) + NATURALS[diatonic % 7])
        if lower <= midi <= upper and -2 <= alteration <= 2:
            result.append((midi, diatonic, alteration))
    return tuple(sorted(set(result)))


def _pitch(note):
    pitch = note.get("written_pitch")
    require(type(pitch) is dict and set(pitch) == {"step", "octave", "alter"}
        and type(pitch["step"]) is str and pitch["step"] in "cdefgab"
        and len(pitch["step"]) == 1 and type(pitch["octave"]) is int
        and type(pitch["alter"]) is int and -2 <= pitch["alter"] <= 2
        and type(note.get("sounding_midi")) is int, "PLANNED_EXTENSION_NOTE_PRIMITIVES")
    diatonic = pitch["octave"] * 7 + "cdefgab".index(pitch["step"])
    midi = 12 * (pitch["octave"] + 1) + NATURALS[diatonic % 7] + pitch["alter"]
    require(midi == note["sounding_midi"], "PLANNED_EXTENSION_WRITTEN_SOUNDING")
    return midi, diatonic, pitch["alter"]


def interval_attacks(harmony, pattern, *, metric=None):
    """Hand-checkable first fully contained attacks in one actual interval."""
    start = _rational(harmony["anchor"]["onset"])
    end = start + _rational(harmony["duration"])
    if metric is not None:
        from score_data_generator.notation.accompaniment_patterns import grouped_cells
        meter, groups = metric
        cells = grouped_cells(meter, groups, role='accompaniment', measure=harmony['anchor']['measure_index'],
            start=start, duration=end-start, pattern=pattern)
        attacks, cursor = [], start
        for cell in cells:
            for index, (base, dots) in enumerate(cell.durations):
                duration = Fraction(2**(dots+1)-1, base*2**dots)
                if index not in cell.rest_indices and start <= cursor and cursor + duration <= end:
                    attacks.append(cursor)
                cursor += duration
        required = required_degrees(harmony)
        require(cursor == end and (not required or attacks and len(required) <=
            (3 if pattern == 'offbeat_chords' else len(attacks))), 'GROUPED_EXTENSION_ATTACK_CAPACITY')
        return tuple((attacks[0] if pattern == 'offbeat_chords' else attacks[index], degree, interval)
            for index, (degree, interval) in enumerate(required))
    require(0 <= start < end <= 1 and (start * 4).denominator == 1
        and (end * 4).denominator == 1 and pattern in {"broken_eighths", "offbeat_chords"},
        "PLANNED_EXTENSION_ACTUAL_INTERVAL_GRID")
    attacks = [Fraction(slot, 8) for slot in range(int(start * 8), int(end * 8))
        if pattern == "broken_eighths" or slot % 2 == 1]
    required = required_degrees(harmony)
    capacity = 3 if pattern == "offbeat_chords" else len(attacks)
    require(not required or attacks and len(required) <= capacity,
        "PLANNED_EXTENSION_ACTUAL_ATTACK_CAPACITY")
    return tuple((attacks[0] if pattern == "offbeat_chords" else attacks[index], degree, interval)
        for index, (degree, interval) in enumerate(required))


def _cells(source, voice, patterns, phrase_measures):
    """Reconstruct absolute bar phase and beat groups from actual intervals."""
    expected = []
    grouped = grouped_meter(source)
    from .harmony_response import response_selection
    response = response_selection(source)
    for measure in source["measures"]:
        number = measure["number"]
        pattern = pattern_for_measure(patterns, phrase_measures, number)
        rows = [h for h in source["harmonies"] if h["anchor"]["measure_index"] == number]
        cursor, cell_index = Fraction(0), 0
        for harmony in rows:
            start = _rational(harmony["anchor"]["onset"])
            end = start + _rational(harmony["duration"])
            require(start == cursor and start < end <= _rational(measure["duration"])
                and (grouped or (start * 4).denominator == (end * 4).denominator == 1),
                "PLANNED_EXTENSION_ACTUAL_INTERVAL_PARTITION")
            if grouped:
                from score_data_generator.notation.accompaniment_patterns import grouped_cells
                staff = next(v['semantic_staff_id'] for v in source['voices'] if v['voice_id'] == voice)
                state = max((s for s in source['state_timeline'] if s['staff_id'] == staff and s['measure_index'] <= number),
                    key=lambda s:s['measure_index'])
                cells = grouped_cells((state['meter_count'], state['meter_unit']), state['beat_groups'],
                    role='accompaniment', measure=number, start=start, duration=end-start, pattern=pattern)
                for cell in cells:
                    cell_index += 1
                    prefix = f"e_{source['score_id']}_m{number:03d}_{voice}_c{cell_index:02d}"
                    expected.append({'voice_id':voice, 'measure_index':number, 'onset':_wire_ratio(cursor),
                        'durations':[{'base':base,'dots':dots,'tuplet_ratio':None} for base,dots in cell.durations],
                        'event_ids':[f'{prefix}_n{index:02d}' for index in range(len(cell.durations))],
                        'accent':'strong' if cursor == 0 else 'weak', 'cell_index':cell_index,
                        'pattern':pattern, 'rest_indices':list(range(len(cell.durations)))
                            if response and harmony['harmony_kind'] == 'no_chord' else list(cell.rest_indices)})
                    cursor += sum((Fraction(2**(dots+1)-1,base*2**dots) for base,dots in cell.durations),Fraction(0))
                require(cursor == end, 'GROUPED_EXTENSION_CELL_CLOSURE')
                continue
            slot, end_slot = int(start * 8), int(end * 8)
            while slot < end_slot:
                count = min(2 - slot % 2, end_slot - slot) if pattern == "broken_eighths" else 1
                cell_index += 1
                prefix = f"e_{source['score_id']}_m{number:03d}_{voice}_c{cell_index:02d}"
                expected.append({"voice_id": voice, "measure_index": number,
                    "onset": _wire_ratio(Fraction(slot, 8)),
                    "durations": [{"base": 8, "dots": 0, "tuplet_ratio": None} for _ in range(count)],
                    "event_ids": [f"{prefix}_n{index:02d}" for index in range(count)],
                    "accent": "strong" if slot == 0 else "weak", "cell_index": cell_index,
                    "pattern": pattern})
                slot += count
            cursor = end
        require(cursor == _rational(measure["duration"]), "PLANNED_EXTENSION_ACTUAL_INTERVAL_PARTITION")
    return expected


def requirements(source):
    """Read actual cells/events; stored extension reservations are never read."""
    grammar, polyphony = source["grammar_plan"], source["polyphony"]
    policy = grammar["policy"]["continuity"]
    voices = [v for v in source["voices"] if v["role"] == "broken_chord"]
    require(len(voices) == 1, "PLANNED_EXTENSION_ACCOMPANIMENT_VOICE")
    voice = voices[0]["voice_id"]
    cells = _cells(source, voice, polyphony["policy"]["patterns"], policy["phrase_measures"])
    actual_cells = [c for c in grammar["cells"] if c["voice_id"] == voice]
    require(actual_cells == [{k: v for k, v in row.items() if k not in {"cell_index", "pattern", "rest_indices"}}
        for row in cells], "PLANNED_EXTENSION_ACTUAL_RHYTHM_CELLS")
    events = _index(source["events"], "event_id", "PLANNED_EXTENSION_EVENT_IDS")
    by_time, cell_for_event = {}, {}
    for cell in cells:
        onset = _rational(cell["onset"])
        for leaf, identity in enumerate(cell["event_ids"]):
            require(identity in events, "PLANNED_EXTENSION_ACTUAL_ATTACK_EVENT")
            event = events[identity]
            rest = leaf in cell['rest_indices'] if grouped_meter(source) else cell["pattern"] == "offbeat_chords" and int(onset * 8) % 2 == 0
            from .harmony_response import response_selection
            rest = rest or response_selection(source) and any(h['harmony_kind'] == 'no_chord'
                and h['anchor']['measure_index'] == cell['measure_index']
                and _rational(h['anchor']['onset']) <= onset
                    < _rational(h['anchor']['onset']) + _rational(h['duration']) for h in source['harmonies'])
            notation = cell['durations'][leaf]
            base, dots = notation['base'], notation['dots']
            duration = Fraction(2**(dots+1)-1, base*2**dots)
            size = 0 if rest else (4 if 'voicing' in source else 3) if cell["pattern"] == "offbeat_chords" else 1
            require(event.get("source_event_id") == identity and event.get("voice_id") == voice
                and type(event.get("measure_index")) is int and event["measure_index"] == cell["measure_index"]
                and event.get("onset") == _wire_ratio(onset)
                and event.get("duration") == _wire_ratio(duration)
                and event.get("notated_duration") == notation
                and event.get("kind") == ("rest" if rest else "chord" if size > 1 else "note")
                and type(event.get("notes")) is list and len(event["notes"]) == size,
                "PLANNED_EXTENSION_ACTUAL_ATTACK_CELL")
            require(len({_pitch(note)[0] % 12 for note in event["notes"]}) == size,
                "PLANNED_EXTENSION_DISTINCT_PITCH_CLASSES")
            require([n.get("note_id") for n in event["notes"]] == (
                [identity] if size == 1 else [f"{identity}_n{index+1}" for index in range(size)]),
                "PLANNED_EXTENSION_ACTUAL_NOTE_IDS")
            by_time[(cell["measure_index"], onset)] = event
            cell_for_event[identity] = cell
            onset += duration
    require({e["event_id"] for e in source["events"] if e["voice_id"] == voice} == set(cell_for_event),
        "PLANNED_EXTENSION_ACTUAL_EVENT_MEMBERSHIP")
    result = []
    for harmony in source["harmonies"]:
        number = harmony["anchor"]["measure_index"]
        pattern = pattern_for_measure(polyphony["policy"]["patterns"], policy["phrase_measures"], number)
        metric = None
        if grouped_meter(source):
            staff = voices[0]['semantic_staff_id']
            state = max((s for s in source['state_timeline'] if s['staff_id'] == staff and s['measure_index'] <= number),
                key=lambda s:s['measure_index'])
            metric = ((state['meter_count'], state['meter_unit']), state['beat_groups'])
        for onset, degree, interval in interval_attacks(harmony, pattern, metric=metric):
            event = by_time.get((number, onset))
            require(event is not None and event["notes"], "PLANNED_EXTENSION_ACTUAL_ATTACK_EVENT")
            result.append({"harmony": harmony, "event": event, "cell": cell_for_event[event["event_id"]],
                "degree": degree, "interval": interval})
    return result


def constrained_candidates(pool, size, *, offbeat, required, lower, upper):
    """Independent finite enumeration before the historical twelve-choice cap."""
    require(len(pool) <= MAX_POOL, "PLANNED_EXTENSION_LEGAL_POOL_BOUND")
    choices = list(combinations(pool, size)) if offbeat and required else [
        tuple(pool[index:index + size]) for index in range(len(pool) - size + 1)]
    enumerated = len(choices)
    require(enumerated <= MAX_ENUMERATED, "PLANNED_EXTENSION_ENUMERATION_BOUND")
    degree_pools = [set(degree_spellings(row["harmony"], row["degree"], row["interval"], lower, upper))
        for row in required]
    require(all(degree_pools), "PLANNED_EXTENSION_REGISTER_CAPACITY")
    choices = [choice for choice in choices if len({p[0] for p in choice}) == size
        and (not offbeat or len({p[0] % 12 for p in choice}) == 3)
        and all(any(pitch in degree_pool for pitch in choice) for degree_pool in degree_pools)]
    return choices, enumerated


def validate_candidate_counts(source, reconstructed):
    rows = source["grammar_plan"].get("candidate_counts")
    require(type(rows) is list and all(type(row) is dict and set(row) == COUNT_FIELDS
        and type(row["voice_id"]) is str and type(row["measure_index"]) is int
        and all(type(row[k]) is int and 0 <= row[k] <= limit for k, limit in
            (("pool_count", MAX_POOL), ("enumerated_count", MAX_ENUMERATED),
             ("legal_count", MAX_ENUMERATED), ("scored_count", 12)))
        for row in rows), "PLANNED_EXTENSION_CANDIDATE_COUNT_FIELDS")
    for row in rows:
        _rational(row["onset"])
    require(rows == reconstructed, "PLANNED_EXTENSION_CANDIDATE_COUNTS_RECONSTRUCTED")


def validate_planned_extensions(source):
    """Compare typed reservation claims to independently derived actual leaves."""
    require(planned_extensions(source), 'PLANNED_EXTENSION_COMPOSABLE_REQUIRED')
    grammar, polyphony = (source['grammar_plan'], source.get('polyphony'))
    continuity = grammar['policy'].get('continuity')
    grouped = grouped_meter(source)
    require(source.get('family') == 'piano_grand_staff' and type(polyphony) is dict and (type(polyphony.get('policy')) is dict) and (polyphony['policy'].get('policy_id') == (('grouped-piano-accompaniment-v2' if 'voicing' in source else 'grouped-piano-accompaniment-v1') if grouped else A1)) and (type(continuity) is dict) and (continuity.get('policy_id') == ('role-aware-phrase-continuity-v3' if grouped else 'role-aware-phrase-continuity-v1')) and (type(continuity.get('register_radius')) is int) and (continuity['register_radius'] == 12) and (grammar.get('extension_algorithm') == (GROUPED_ALGORITHM if grouped else ALGORITHM)), 'PLANNED_EXTENSION_COMPONENT_BINDING')
    claims = grammar.get('extension_reservations')
    require(type(claims) is list and all((type(row) is dict and set(row) == RESERVATION_FIELDS and all((type(row[k]) is str and row[k] for k in ('harmony_id', 'voice_id', 'event_id', 'note_id'))) and all((type(row[k]) is int for k in ('measure_index', 'cell_index', 'degree', 'sounding_midi'))) for row in claims)), 'PLANNED_EXTENSION_RESERVATION_FIELDS')
    for row in claims:
        _rational(row['cell_onset'])
        _rational(row['event_onset'])
    expected, witnesses, used = ([], [], set())
    for row in requirements(source):
        harmony, event, cell = (row['harmony'], row['event'], row['cell'])
        voice = next((v for v in source['voices'] if v['voice_id'] == event['voice_id']))
        part = next((p for p in source['parts'] if p['part_id'] == voice['part_id']))
        window = next((w for w in grammar['continuity_phrases'] if w['voice_id'] == event['voice_id'] and w['start_measure'] <= event['measure_index'] <= w['end_measure']))
        bounds = part['declared_range']
        lower = max(bounds['written_min'], bounds['sounding_min'], window['center_midi'] - 12)
        upper = min(bounds['written_max'], bounds['sounding_max'], window['center_midi'] + 12)
        if 'voicing' in source:
            lower, upper = (max(lower, 48), min(upper, 79))
        if 'piano_layout' in source:
            from score_data_generator.notation.piano_layout import REGISTERS
            lower = max(lower, REGISTERS['accompaniment'][0])
            upper = min(upper, REGISTERS['accompaniment'][1])
        pool = degree_spellings(harmony, row['degree'], row['interval'], lower, upper)
        require(pool, 'PLANNED_EXTENSION_REGISTER_CAPACITY')
        matches = [n for n in event['notes'] if _pitch(n) in pool and n['note_id'] not in used]
        require(len(matches) == 1, 'PLANNED_EXTENSION_COMPOUND_SPELLING_ATTACK')
        note = matches[0]
        used.add(note['note_id'])
        expected.append({'harmony_id': harmony['harmony_id'], 'voice_id': event['voice_id'], 'measure_index': event['measure_index'], 'cell_onset': cell['onset'], 'cell_index': cell['cell_index'], 'event_onset': event['onset'], 'degree': row['degree'], 'event_id': event['event_id'], 'note_id': note['note_id'], 'written_pitch': note['written_pitch'], 'sounding_midi': note['sounding_midi']})
        witnesses.append({**expected[-1], 'compound_interval_semitones': row['interval'], 'part_id': part['part_id'], 'staff_id': event['semantic_staff_id'], 'duration': event['duration'], 'register_center': window['center_midi'], 'register_radius': 12, 'declared_range': bounds})
    require(claims == expected, 'PLANNED_EXTENSION_RESERVATIONS_RECONSTRUCTED')
    from .harmony_display import display_text
    return {'policy_id': EXTENSIONS_POLICY, 'allocation_algorithm': GROUPED_ALGORITHM if grouped else ALGORITHM, 'source_seed': source['seed'], 'actual_harmony_count': len(source['harmonies']), 'display_labels': [display_text(h) for h in source['harmonies'] if h['display']], 'required_extension_degree_count': len(expected), 'actual_extension_degree_count': len(witnesses), 'actual_extension_note_count': len({w['note_id'] for w in witnesses}), 'actual_extension_event_count': len({w['event_id'] for w in witnesses}), 'required_extension_attack_count': len(expected), 'actual_extension_attack_count': len(witnesses), 'attack_count_unit': 'DEGREE_OBLIGATIONS_DISTINCT_EVENTS_REPORTED_SEPARATELY', 'extension_attack_witnesses': witnesses, 'event_count': len(source['events']), 'note_count': sum((len(e['notes']) for e in source['events'])), 'voice_count': len(source['voices']), 'accompaniment_status': 'ACTUAL_PLANNED_INTERVAL_CELL_COMPOUND_EXTENSIONS_RECONSTRUCTED', 'candidate_statistics': 'PRODUCER_INSTRUMENTED_COUNTS_INDEPENDENTLY_RECONSTRUCTED', 'continuous_process_memory_peak': 'UNKNOWN', 'performance_quality': 'NOT_COMPUTED'}
