"""Recover performed functional rhythmic dialogue from package events and Cells."""
from fractions import Fraction
from itertools import permutations, product

from score_data_generator.notation.binary_rhythm import split_binary
from .contract import require
from .grouped_graph import _ratio


def binding(source, voice, measure):
    matches = [r for r in source.get('score_variation', {}).get('development', {}).get(
        'interactions', ()) if r['measure_index'] == measure and voice in (r['donor'], r['responder'])]
    require(len(matches) <= 1, 'FUNCTIONAL_DIALOGUE_DUPLICATE_OWNER')
    return next(iter(matches), None)


def expected(row, voice, bar_duration):
    motif = tuple(Fraction(*a) for a in row['atom_lengths'])
    response = Fraction(*row['response_onset'])
    release = Fraction(*row['release'])
    call_span = sum(motif)
    start = Fraction(*row.get('donor_onset', (0, 1)))
    first = tuple(Fraction(*d) for d in row.get('opening_atoms', row['atom_lengths']))
    require(2 <= len(motif) <= 4 and all(v > 0 for v in motif)
        and call_span <= response and response + call_span <= bar_duration,
        'FUNCTIONAL_DIALOGUE_MATERIAL_FRAME')
    if 'donor_onset' in row or 'opening_atoms' in row:
        require(row['mode'] == 'ostinato' and response == call_span
            and ((start == call_span and 'opening_atoms' not in row and 3 * call_span <= bar_duration)
                 or (bar_duration == 2 * call_span == Fraction(3, 4)
                     and start in (Fraction(1, 8), Fraction(1, 16))
                     and len(first) == len(motif) and all(0 < a <= b for a,b in zip(first, motif))
                     and start + sum(first) == call_span)), 'FUNCTIONAL_DIALOGUE_UPPER_PHASE')
    require(row['mode'] in ('handoff', 'held_answer', 'ostinato')
        and row['transformation'] in ('identity', 'retrograde')
        and (row['mode'] != 'ostinato' or row['transformation'] == 'identity')
        and row['donor'] != row['responder'] and voice in (row['donor'], row['responder'])
        and (response + call_span <= release <= bar_duration if row['mode'] == 'held_answer'
             else release == start + sum(first)), 'FUNCTIONAL_DIALOGUE_SELECTION')
    if 'answer_atoms' in row:
        answer = tuple(Fraction(*duration) for duration in row['answer_atoms'])
        require(2 <= len(answer) <= 4 and all(d > 0 for d in answer)
            and sum(answer) == call_span, 'FUNCTIONAL_DIALOGUE_ANSWER_FRAME')
    else:
        answer = motif if row['transformation'] == 'identity' else motif[::-1]
    attacks = []
    if voice == row['donor']:
        cursor = start
        for d in first:
            attacks.append((cursor, d))
            cursor += d
        attacks[-1] = (attacks[-1][0], release - attacks[-1][0])
        if row['mode'] == 'ostinato':
            for d in motif[::-1]:
                attacks.append((cursor, d))
                cursor += d
    else:
        cursor = Fraction()
        if row['mode'] == 'ostinato':
            require(answer == motif, 'FUNCTIONAL_DIALOGUE_OSTINATO_MATERIAL')
            for d in motif:
                attacks.append((cursor, d))
                cursor += d
        elif row['responder_role'] == 'bass':
            attacks.append((cursor, response))
        cursor = response
        for d in answer:
            attacks.append((cursor, d))
            cursor += d
    cells = []
    cursor = Fraction()
    for onset, duration in (*attacks, (bar_duration, Fraction())):
        require(onset >= cursor and onset + duration <= bar_duration, 'FUNCTIONAL_DIALOGUE_EXACT_PARTITION')
        if onset > cursor:
            cells.extend((b, d, True) for b, d, _ in split_binary(onset - cursor, max_dots=1))
        if duration:
            pieces = split_binary(duration, max_dots=1)
            require(len(pieces) == 1 and pieces[0][0] <= 32, 'FUNCTIONAL_DIALOGUE_SUSTAIN_CARRIER')
            cells.append((*pieces[0][:2], False))
        cursor = onset + duration
    return tuple(cells)


def _direction_of_call(events, beat):
    sounding = [event for event in events if _ratio(event['onset']) < beat and event['notes']]
    require(len(sounding) >= 2 and all(len(e['notes']) == 1 for e in sounding),
        'FUNCTIONAL_DIALOGUE_CONTOUR_DONOR')
    a, b = (e['notes'][0]['written_pitch'] for e in sounding[:2])
    steps = 'cdefgab'
    delta = (b['octave'] - a['octave']) * 7 + steps.index(b['step']) - steps.index(a['step'])
    require(delta != 0, 'FUNCTIONAL_DIALOGUE_CONTOUR_DONOR')
    return 1 if delta > 0 else -1


def reply_endings(source):
    """Independently anchor the constrained edge to the actual package events."""
    targets = {}
    rows = (source.get('score_variation') or {}).get('development', {}).get('interactions', ())
    for row in rows:
        function = row.get('arrival_function')
        if 'answer_atoms' not in row and function not in ('common_tone', 'bass_anchor'):
            continue
        m = row['measure_index']
        events = sorted((e for e in source['events'] if e['measure_index'] == m
            and e['voice_id'] == row['donor']), key=lambda e: _ratio(e['onset']))
        beat = Fraction(*row['response_onset'])
        if 'answer_atoms' in row:
            figure = row['answer_atoms']
        else:
            figure = row['atom_lengths']
            if row['transformation'] == 'retrograde':
                figure = figure[::-1]
        duration = sum(Fraction(*item) for item in figure[:-1])
        targets[row['responder'], m, beat + duration] = (function if function in (
            'common_tone', 'bass_anchor') else _direction_of_call(events, beat))
    return targets


def _material_relation(earlier, current, local_echo, returning, grade):
    require(len(current) == len(earlier) and sum(current) == sum(earlier),
        'FUNCTIONAL_DIALOGUE_ANSWER_RHYTHM')
    if returning:
        require(current == earlier, 'FUNCTIONAL_DIALOGUE_ANSWER_REPRISE')
    elif len(set(earlier)) > 1:
        require(sorted(current) == sorted(earlier) and current != earlier,
            'FUNCTIONAL_DIALOGUE_ANSWER_DISPLACEMENT')
        if current == local_echo:
            require(not any(v != earlier and v != local_echo for v in permutations(earlier)),
                'FUNCTIONAL_DIALOGUE_ANSWER_LOCAL_ECHO')
    else:
        # If equal subdivisions cannot be permuted, a grade-legal new
        # partition is required whenever one exists for this attack count.
        max_base = (8, 16, 16, 32, 32)[grade - 1]
        lengths = {Fraction(n, base * den) for base in (1, 2, 4, 8, 16, 32)
            if base <= max_base for n, den in ((1, 1), (3, 2))}
        require(all(d in lengths for d in current), 'FUNCTIONAL_DIALOGUE_ANSWER_GRADE')
        if current == earlier or current == local_echo:
            choices = [d for d in lengths if d < sum(earlier)]
            exclude = {earlier} if current == earlier else {earlier, local_echo}
            require(not any(sum(option) == sum(earlier) and option not in exclude
                    for option in product(choices, repeat=len(earlier))),
                'FUNCTIONAL_DIALOGUE_ANSWER_DISPLACEMENT')


def validate(source):
    plan = source['score_variation']
    mode = plan['policy']['sampling']['variety'].get('phrase_interaction')
    rows = plan['development'].get('interactions')
    if mode is None:
        require(rows is None, 'FUNCTIONAL_DIALOGUE_UNSELECTED_MATERIAL')
        return
    require(rows and len(rows) <= len(plan['sections']), 'FUNCTIONAL_DIALOGUE_REQUIRED_MATERIAL')
    sections = {s['section_id']: s for s in plan['sections']}
    require(len({r['section_id'] for r in rows}) == len(rows)
        and len({r['measure_index'] for r in rows}) == len(rows),
        'FUNCTIONAL_DIALOGUE_DUPLICATE_OWNER')
    voices = {v['voice_id']: v for v in source['voices']}
    ties = {n for r in source['relations'] if r['kind'] == 'tie' for n in r['note_ids'][1:]}
    observed = {}
    replies = {}
    for row in rows:
        m = row['measure_index']
        section = sections.get(row['section_id'])
        require(section is not None and type(m) is int and 1 <= m <= len(source['measures'])
            and section['start_measure'] <= m < section['start_measure'] + section['measure_count'] - 1,
            'FUNCTIONAL_DIALOGUE_SECTION_OWNERSHIP')
        total = _ratio(source['measures'][m - 1]['duration'])
        function = row.get('arrival_function')
        current_piano = plan['policy']['sampling'].get('logical_family') == 'grouped_piano' and mode != 'ostinato'
        require(isinstance(function, str) if current_piano else function is None,
                'FUNCTIONAL_DIALOGUE_ARRIVAL_REQUIRED')
        if current_piano:
            require((row['responder_role'], function) in {
                ('bass', 'bass_anchor'), ('broken_chord', 'common_tone'), ('broken_chord', 'chord_member')},
                'FUNCTIONAL_DIALOGUE_ARRIVAL_ROLE')
        donor = voices.get(row['donor'], {}).get('role')
        receiver = voices.get(row['responder'], {}).get('role')
        if donor == 'bass':
            bass = [r for r in plan['bars'] if r['voice_id'] == row['donor'] and r['measure_index'] == m]
            protected = any(d['voice_id'] in (row['donor'], row['responder'])
                and d['from_measure'] <= m <= d['from_measure'] + 1 for d in plan['theory'].get('suspensions', ()))
            protected |= any(d['voice_id'] in (row['donor'], row['responder'])
                and d['start_measure'] <= m <= d['start_measure'] + 2 for d in plan['theory'].get('pedals', ()))
            require(plan['policy']['sampling'].get('logical_family') == 'fretted_guitar'
                and plan['policy']['sampling']['harmony_mode'] == 'auto' and mode != 'ostinato' and m > 1
                and len(bass) == 1 and bass[0]['bass_pattern'] in ('chord_member', 'pulse')
                and receiver == 'melody' and not protected, 'FUNCTIONAL_DIALOGUE_BASS_CALL')
        else:
            require(donor == 'melody' and receiver in ('broken_chord', 'bass'), 'FUNCTIONAL_DIALOGUE_ACTUAL_ROLES')
        require(row['mode'] == mode and receiver == row['responder_role'], 'FUNCTIONAL_DIALOGUE_ACTUAL_ROLES')
        for voice in (row['donor'], row['responder']):
            states = [s for s in source['state_timeline'] if s['staff_id'] == voices[voice]['semantic_staff_id']
                and (s['measure_index'], _ratio(s['onset'])) <= (m, 0)]
            require(states, 'FUNCTIONAL_DIALOGUE_METRIC_STATE')
            state = max(states, key=lambda s: (s['measure_index'], _ratio(s['onset'])))
            meter = (state['meter_count'], state['meter_unit'])
            beat = {(3, 4): Fraction(1, 4), (4, 4): Fraction(1, 4), (6, 8): Fraction(3, 8)}.get(meter)
            entry = Fraction(*row['response_onset'])
            require(beat == sum(Fraction(*a) for a in row['atom_lengths'])
                and entry in ((beat, beat + beat/2, 2*beat) if function else (beat,))
                and total == Fraction(*meter),
                'FUNCTIONAL_DIALOGUE_METRIC_STATE')
            events = sorted((e for e in source['events'] if e['voice_id'] == voice and e['measure_index'] == m),
                key=lambda e: _ratio(e['onset']))
            slots = expected(row, voice, total)
            if 'donor_onset' in row:
                maximum = (8, 16, 16, 32, 32)[int(plan['policy']['difficulty'][1]) - 1]
                require(plan['policy']['sampling']['variety'].get('form_scope') == 'outline'
                    and all(base <= maximum for base, _, _ in slots), 'FUNCTIONAL_DIALOGUE_UPPER_AUTHORITY')
            require(len(events) == len(slots), 'FUNCTIONAL_DIALOGUE_ACTUAL_ATTACK_COUNT')
            cursor = Fraction()
            for event, (base, dots, rest) in zip(events, slots, strict=True):
                duration = Fraction(2**(dots + 1) - 1, base * 2**dots)
                require(_ratio(event['onset']) == cursor and _ratio(event['duration']) == duration
                    and event['notated_duration'] == dict(base=base, dots=dots, tuplet_ratio=None)
                    and (event['kind'] == 'rest' and not event['notes'] if rest else
                        any(n['note_id'] not in ties for n in event['notes'])),
                    'FUNCTIONAL_DIALOGUE_ACTUAL_MATERIAL')
                cursor += duration
            require(cursor == total, 'FUNCTIONAL_DIALOGUE_BAR_CLOSURE')
            if voice == row['responder'] and (row.get('contour_operation') is not None or function):
                answered = [e for e in events if entry <= _ratio(e['onset']) < entry + beat and e['notes']]
                # The highest sounding leaf owns the answering line, regardless
                # of the array order or displayed staff. It must really attack.
                tops = [max(e['notes'], key=lambda n: n['sounding_midi']) for e in answered]
                if 'answer_atoms' in row or function:
                    require(all(n['note_id'] not in ties for n in tops), 'FUNCTIONAL_DIALOGUE_ANSWER_FRESH')
                if function == 'common_tone':
                    require(tops[-1]['sounding_midi'] == tops[-2]['sounding_midi'],
                        'FUNCTIONAL_DIALOGUE_COMMON_TONE')
                if function:
                    from score_data_generator.notation.structured_harmony import recipe_tones
                    hs = [h for h in source['harmonies'] if h['anchor']['measure_index'] == m
                          and _ratio(h['anchor']['onset']) == 0 and _ratio(h['duration']) == total]
                    require(len(hs) == 1 and hs[0]['harmony_kind'] == 'chord',
                            'FUNCTIONAL_DIALOGUE_HARMONY_AUTHORITY')
                    h = hs[0]
                    root = {'c':0,'d':2,'e':4,'f':5,'g':7,'a':9,'b':11}[h['root_step']] + h['root_alter']
                    semitones = (tops[-1]['sounding_midi'] - root) % 12
                    members = recipe_tones(dict(kind='chord', quality=h['quality'], degrees=h['degrees']),
                                           policy_id=h['semantic_policy'])
                    require(any(offset % 12 == semitones for _, offset in members),
                            'FUNCTIONAL_DIALOGUE_CHORD_MEMBER')
                    if function == 'bass_anchor':
                        declarations = [d for d in source['structured_harmony']['policy']['events']
                                        if d['measure_index'] == m and Fraction(*d['onset']) == 0]
                        require(len(declarations) == 1 and declarations[0]['bass'] == {
                            'degree': 1, 'octave_policy': 'phrase-register-bass-v1'} and semitones == 0,
                            'FUNCTIONAL_DIALOGUE_BASS_ARRIVAL')
                replies[row['section_id']] = (tuple(_ratio(e['duration']) for e in answered),
                    tuple(n['sounding_midi'] for n in tops))
            if voice == row['donor'] and row.get('contour_operation') is not None:
                sounding = [e for e in events if _ratio(e['onset']) < beat and e['notes']]
                require(len(sounding) == len(row['atom_lengths']) and all(
                    len(e['notes']) == 1 and e['notes'][0]['note_id'] not in ties and
                    'written_pitch' in e['notes'][0] for e in sounding),
                    'FUNCTIONAL_DIALOGUE_CONTOUR_DONOR')
                pitches = [e['notes'][0]['written_pitch'] for e in sounding]
                degrees = [p['octave'] * 7 + 'cdefgab'.index(p['step']) for p in pitches]
                observed[row['section_id']] = tuple(b - a for a, b in zip(degrees, degrees[1:]))
    # Recover the obligation independently from source section chronology and
    # the performed figures. The producer's path result is never consulted.
    expected_operations = {}
    calls = {row['section_id']: row for row in rows}
    if plan['policy']['sampling'].get('logical_family') == 'grouped_piano' and mode != 'ostinato':
        for intent in plan['development']['sections']:
            if intent['purpose'] not in ('response', 'return'):
                continue
            parent = intent['reference']
            target = intent['section_id']
            if parent not in calls or target not in calls:
                continue
            require(calls[parent]['measure_index'] < calls[target]['measure_index'] and
                calls[parent]['donor'] == calls[target]['donor'], 'FUNCTIONAL_DIALOGUE_EARLIER_DONOR')
            opposite = intent['purpose'] == 'response'
            expected_operations[parent] = 'statement'
            expected_operations[target] = 'contrary' if opposite else 'parallel'
            require(parent in observed and target in observed, 'FUNCTIONAL_DIALOGUE_CONTOUR_REQUIRED')
            product = observed[parent][0] * observed[target][0]
            require(product < 0 if opposite else product > 0, 'FUNCTIONAL_DIALOGUE_PERFORMED_CONTOUR')
            require('answer_atoms' in calls[target], 'FUNCTIONAL_DIALOGUE_ANSWER_REQUIRED')
            target_rhythm, pitches = replies[target]
            local_echo = tuple(Fraction(*d) for d in calls[target]['atom_lengths'])
            if calls[target]['transformation'] == 'retrograde':
                local_echo = local_echo[::-1]
            _material_relation(replies[parent][0], target_rhythm, local_echo, not opposite,
                int(plan['policy']['difficulty'][1]))
            if calls[target].get('arrival_function') not in ('common_tone', 'bass_anchor'):
                require(len(pitches) >= 2 and (pitches[-1] - pitches[-2]) * observed[target][0] > 0,
                    'FUNCTIONAL_DIALOGUE_ANSWER_TERMINAL_CONTOUR')
    require(all(r.get('contour_operation') == expected_operations.get(r['section_id']) for r in rows),
        'FUNCTIONAL_DIALOGUE_CONTOUR_OPERATION')
    require(all(('answer_atoms' in r) == (expected_operations.get(r['section_id'])
        in ('contrary', 'parallel')) for r in rows), 'FUNCTIONAL_DIALOGUE_ANSWER_REFERENCE')
