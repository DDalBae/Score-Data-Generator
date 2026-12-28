"""Pre-event rhythmic material shared by two existing functional voices."""
from fractions import Fraction
from functools import lru_cache
from itertools import permutations, product

from .binary_rhythm import split_binary
from .selection_law import draw, laws_for, mode_for

MODES = ('handoff', 'held_answer', 'ostinato')


def requested(selection):
    return (selection or {}).get('policy', selection or {}).get('sampling', {}).get(
        'variety', {}).get('phrase_interaction')


def ratio(value):
    return [value.numerator, value.denominator]


@lru_cache(maxsize=32)
def motif_domain(beat, bar_length, grade, held, response_onset=None):
    entry = beat if response_onset is None else response_onset
    # The variation owner also uses this as a pure single-span partitioner.
    # Only a held call or an explicit two-voice entry reserves answer time.
    if entry < beat or (held or response_onset is not None) and entry + beat > bar_length:
        return ()
    max_base = (8, 16, 16, 32, 32)[grade - 1]
    lengths = tuple(sorted({Fraction(2**(dots + 1) - 1, base * 2**dots)
        for base in (1, 2, 4, 8, 16, 32) if base <= max_base for dots in (0, 1)
        if Fraction(2**(dots + 1) - 1, base * 2**dots) < beat}))
    # A single sustained sound and the remaining printed rests must both
    # fit the ordinary metric and grade. Check the actual notated split.
    releases = {}
    if held:
        carriers = sorted({Fraction(2**(dots + 1) - 1, base * 2**dots)
            for base in (1, 2, 4, 8, 16, 32) if base <= max_base for dots in (0, 1)})
        for last in lengths:
            start = beat - last
            for duration in carriers:
                release = start + duration
                if entry + beat <= release <= bar_length and all(base <= max_base
                        for base, _, _ in split_binary(bar_length - release, max_dots=1)):
                    releases[last] = release
                    break
    motifs = []
    for size in range(2, 5):
        for atoms in product(lengths, repeat=size):
            if sum(atoms) != beat:
                continue
            # The final call attack can carry over the entire answer without
            # a second attack. Select a real notatable sustain before pitches.
            if held:
                if atoms[-1] not in releases:
                    continue
                release = releases[atoms[-1]]
            else:
                release = beat
            motifs.append((atoms, release))
    return tuple(motifs)


def _upper_entries(atoms, beat, bar_length, grade):
    """Keep both lower cycles and both upper gestures, including attack count."""
    choices = {Fraction(): (atoms,)}
    if bar_length >= beat * 3:
        # Move the complete melody into the time previously silent at the end.
        choices[beat] = (atoms,)
    elif beat == Fraction(3, 8) and bar_length == 2 * beat:
        # There is no trailing space in 6/8. The first gesture can instead
        # approach the second pulse with shorter values on the grade's grid.
        for rest in (Fraction(1, 8), Fraction(1, 16)):
            if grade == 1 and rest.denominator > 8:
                continue
            figures = tuple(figure for figure, _ in motif_domain(beat-rest, bar_length, grade, False)
                            if len(figure) == len(atoms) and all(a <= b for a, b in zip(figure, atoms)))
            if figures:
                choices[rest] = figures
    return choices


def bind(plan, voices):
    mode = requested(plan)
    if mode is None:
        return
    from .rule_sampling import address
    family = plan['policy']['sampling']['logical_family']
    if family not in ('grouped_piano', 'fretted_guitar') or mode not in MODES:
        raise ValueError('FUNCTIONAL_DIALOGUE_TOPOLOGY')
    donor = next(v for v, role in voices if role == 'melody')
    target_role = 'broken_chord' if family == 'grouped_piano' else 'bass'
    responder = next(v for v, role in voices if role == target_role)
    from .tonal_grammar import metric_groups
    from .rule_music import fretted_harmonic_measure
    beat = metric_groups(plan['meter'])[0]
    bar_length = Fraction(*plan['meter'])
    theory = plan['theory']
    blocked = {d['from_measure'] + step for d in theory.get('suspensions', ())
        for step in (0, 1) if d['voice_id'] in (donor, responder)}
    blocked.update(d['start_measure'] + step for d in theory.get('pedals', ())
        for step in range(3) if d['voice_id'] in (donor, responder))
    blocked.add(fretted_harmonic_measure(plan['policy']))
    blocks = {r['measure_index'] for r in theory['intervals'] if Fraction(*r['duration']) == bar_length}
    grade = int(plan['policy']['difficulty'][1])
    domain = motif_domain(beat, bar_length, grade, mode == 'held_answer')
    choices = []
    for s in plan['sections']:
        end = s['start_measure'] + s['measure_count'] - 1
        bars = [bar for bar in range(s['start_measure'], end)
            if bar in blocks and bar not in blocked and all(
                r['activity'] != 'silence' for r in plan['bars']
                if r['voice_id'] in (donor, responder) and r['measure_index'] == bar)]
        if bars:
            choices.append((s, bars))
    if not choices or not domain:
        raise ValueError('NO_FEASIBLE_DOMAIN:functional_dialogue')
    rows = []
    for section, bars in choices:
        sid = section['section_id']
        law = laws_for(mode_for(plan), plan['policy']['root_seed'], 'phrase_dialogue', (sid,))[0]
        m = draw(law, address(plan, 'activity', 'functional_dialogue', sid), bars)
        entry = beat
        caller = donor
        target, role = responder, target_role
        arrivals = {}
        selected_domain = domain
        if family == 'fretted_guitar' and mode != 'ostinato' and m > 1:
            # The bass must attack its structural note at the bar opening.
            # A movable bass can state the material there while the upper
            # string voice waits. Fixed bass octaves and held obligations
            # keep the original direction. String feasibility belongs to the
            # same joint allocation used by both sounding voices.
            bass_bar = next(r for r in plan['bars'] if r['voice_id'] == responder and r['measure_index'] == m)
            if bass_bar.get('bass_pattern') in ('chord_member', 'pulse') and plan['policy']['sampling']['harmony_mode'] == 'auto':
                # An actual bass foreground states this call. Where the
                # upper voice leads, either direction is still available.
                upper_answers = bass_bar.get('phrase_role') == 'lead' or draw(
                    law, address(plan, 'activity', 'guitar_answering_role', sid, m), (False, True))
                if upper_answers:
                    caller, target, role = responder, donor, 'melody'
        if family == 'grouped_piano' and mode != 'ostinato':
            from .developed_bass import joint_members_selected
            from .advanced_tonality import structural_bass_degree
            targets = [(responder, target_role, 'chord_member'),
                       (responder, target_role, 'common_tone')]
            # The structural bass must sound at the bar opening. Only give
            # its interior attacks to the exchange when its harmony/texture
            # owner already permits independent chord-member motion.
            bass = next(v for v, r in voices if r == 'bass')
            bass_bar = next(b for b in plan['bars'] if b['voice_id'] == bass and b['measure_index'] == m)
            harmony = next(h for h in theory['intervals'] if h['measure_index'] == m)
            protected = any(d['voice_id'] == bass and d['from_measure'] <= m <= d['from_measure'] + 1
                            for d in theory.get('suspensions', ())) or any(
                d['voice_id'] == bass and d['start_measure'] <= m <= d['start_measure'] + 2
                for d in theory.get('pedals', ()))
            if (joint_members_selected(plan) and structural_bass_degree(harmony) == 1
                    and bass_bar['activity'] != 'silence'
                    and bass_bar['bass_pattern'] == 'chord_member' and not protected):
                targets.append((bass, 'bass', 'bass_anchor'))
            # Draw one feasible musical function/voice/entry tuple. A tuple
            # with more legal rhythmic spellings does not gain extra votes.
            slots = {}
            for start in (beat, beat + beat / 2, 2 * beat):
                if (start + beat > bar_length or len(split_binary(start, max_dots=1)) != 1
                        or any(b > (8,16,16,32,32)[grade-1] for b, _, _ in
                               split_binary(bar_length - start - beat, max_dots=1))):
                    continue
                motifs = motif_domain(beat, bar_length, grade, mode == 'held_answer', start)
                if motifs:
                    for voice, candidate_role, function in targets:
                        slots[voice, candidate_role, start, function] = motifs
            from .music_development import movable_phrases
            if movable_phrases(plan):
                # A handoff is a joint choice of voice, onset and goal. Do
                # not give an easier-to-subdivide voice more probability.
                from .music_development import section_arrival
                destination = section_arrival(theory, sid) or 'continuation'
                foreground = next(s['lead_voice'] for s in plan['development']['sections']
                                  if s['section_id'] == sid)
                if foreground == responder:
                    # The foreground chord lane carries the answer itself,
                    # rather than silently delegating it to a bass attack.
                    slots = {slot: motifs for slot,motifs in slots.items() if slot[0] == foreground}
                previous = rows[-1] if rows else {}
                def cost(slot):
                    voice, _, start, function = slot
                    repeat = voice == previous.get('responder')
                    same_time = ratio(start) == previous.get('response_onset')
                    pressure = destination in ('HC', 'deceptive', 'continuation')
                    return (3 * repeat + 2 * same_time
                            + int((start > beat) != pressure)
                            + int((function == 'common_tone') == pressure))
                key = draw(law, address(plan, 'activity', 'answer_route', sid, m, destination,
                           previous.get('responder', 'opening')), tuple(slots), costs=list(map(cost, slots)))
            else:
                key = draw(law, address(plan, 'activity', 'phrase_entry_arrival', sid, m),
                           tuple(slots), costs=[int(start != beat) + int(function == 'common_tone')
                                               for _, _, start, function in slots])
            target, role, entry, function = key
            selected_domain = slots[key]
            arrivals = dict(arrival_function=function)
        atoms, release = draw(law, address(plan, 'rhythm', 'dialogue_motif', sid),
            selected_domain, costs=[abs(len(a) - 3) for a, _ in selected_domain])
        if mode == 'ostinato' and plan['policy']['sampling']['variety'].get('form_scope') == 'outline':
            options = _upper_entries(atoms, beat, bar_length, grade)
            last = rows[-1].get('donor_onset', [0, 1]) if rows else None
            # Draw the attack phase first. A delay with more legal spellings
            # must not gain extra probability simply because of its spelling.
            start = draw(law, address(plan, 'activity', 'above_ostinato', sid, m), tuple(options),
                         costs=[3 * (ratio(t) == last) for t in options])
            if start:
                arrivals['donor_onset'] = ratio(start)
                if start == beat:
                    release += start
                else:
                    first = draw(law, address(plan, 'rhythm', 'upper_approach', sid, m), options[start],
                                 costs=[sum(a != b for a, b in zip(fig, atoms)) for fig in options[start]])
                    arrivals['opening_atoms'] = [ratio(d) for d in first]
        transform = 'identity' if mode == 'ostinato' else draw(law,
            address(plan, 'motive', 'dialogue_rhythm_operation', sid), ('identity', 'retrograde'))
        rows.append(dict(section_id=sid, measure_index=m, mode=mode, donor=caller,
            responder=target, responder_role=role,
            atom_lengths=[ratio(a) for a in atoms], transformation=transform,
            response_onset=ratio(entry), release=ratio(release), **arrivals))
    if family == 'grouped_piano' and mode != 'ostinato':
        # The development owner supplies the earlier reference. Transfer its
        # performed opening gesture only when both sections have a real call.
        by_section = {row['section_id']: row for row in rows}
        for intent in plan['development']['sections']:
            direction = {'response': 'contrary', 'return': 'parallel'}.get(intent['purpose'])
            parent = by_section.get(intent['reference'])
            target = by_section.get(intent['section_id'])
            if direction and parent and target and parent['measure_index'] < target['measure_index']:
                parent['contour_operation'] = 'statement'
                target['contour_operation'] = direction
                figure = answer_atoms(parent)
                if direction == 'contrary':
                    # Develop the actual preceding answer, including phrases
                    # whose call and response had different rhythmic orders.
                    law = laws_for(mode_for(plan), plan['policy']['root_seed'],
                        'phrase_dialogue', (target['section_id'],))[0]
                    alternatives = reply_variants(figure, grade)
                    if alternatives:
                        # When both are feasible, make a variation distinct
                        # from a literal echo of this bar as well as its parent.
                        local_echo = answer_atoms(target)
                        displaced = [option for option in alternatives if option != local_echo]
                        figure = draw(law, address(plan, 'rhythm', 'answer_displacement',
                            target['section_id']), displaced or alternatives)
                target['answer_atoms'] = [ratio(d) for d in figure]
    plan['development']['interactions'] = rows


def prepare_contours(rows, selection, voice):
    """Bind a section's opening interval to its second actual donor attack."""
    gestures = [item for item in (selection.get('development') or {}).get('interactions', ())
        if item['donor'] == voice and item.get('contour_operation')]
    if not gestures:
        return
    slots = {(item['measure_index'], Fraction(*item['atom_lengths'][0])): item['contour_operation']
        for item in gestures}
    final = max(slots)
    matched = set()
    for previous, current in zip(rows, rows[1:]):
        bar = current['harmony']['measure_index']
        key = (bar, current['onset'])
        if key in slots:
            if previous['harmony']['measure_index'] != bar or previous['onset'] != 0:
                raise ValueError('FUNCTIONAL_DIALOGUE_CONTOUR_FIRST_ATTACK')
            current['contour_operation'] = slots[key]
            current['contour_final'] = key == final
            matched.add(key)
    if matched != slots.keys():
        raise ValueError('FUNCTIONAL_DIALOGUE_CONTOUR_SECOND_ATTACK')


def contour_memory(direction, previous, current, row):
    """Carry the performed diatonic direction only until its last reference.

    None rejects the edge. The empty tuple is a discharged obligation; both
    signs remain possible until concrete harmonic pitches establish the theme.
    """
    operation = row.get('contour_operation')
    if operation is None:
        return direction
    movement = current[1] - previous[1]
    sign = (movement > 0) - (movement < 0)
    if operation == 'statement':
        return (sign,) if sign else None
    if operation not in ('parallel', 'contrary'):
        raise ValueError('FUNCTIONAL_DIALOGUE_CONTOUR_OPERATION')
    if not direction or (sign if operation == 'parallel' else -sign) != direction[0]:
        return None
    return () if row['contour_final'] else direction


def binding(plan, voice, bar):
    return next((r for r in (plan or {}).get('development', {}).get('interactions', ())
        if r['measure_index'] == bar and voice in (r['donor'], r['responder'])), None)


def answer_atoms(row):
    if 'answer_atoms' in row:
        return tuple(Fraction(*d) for d in row['answer_atoms'])
    atoms = tuple(Fraction(*d) for d in row['atom_lengths'])
    return atoms[::-1] if row['transformation'] == 'retrograde' else atoms


def reply_variants(figure, grade):
    """Keep attacks and beat span, shifting accents inside the earlier answer."""
    displaced = sorted(set(permutations(figure)) - {figure})
    if displaced:
        return displaced
    # Reordering equal lengths has no musical effect. Shift a boundary on
    # the permitted grid. The simplest grade can have no alternative.
    span = sum(figure)
    return [atoms for atoms, _ in motif_domain(span, span, grade, False)
        if len(atoms) == len(figure) and atoms != figure]


def reply_endings(plan, melody_pitches):
    """Reserve the last chord's approach against the already composed call."""
    targets = {}
    for row in (plan or {}).get('development', {}).get('interactions', ()):
        function = row.get('arrival_function')
        if 'answer_atoms' not in row and function not in ('common_tone', 'bass_anchor'):
            continue
        measure, donor = row['measure_index'], row['donor']
        onset = Fraction(*row['response_onset']) + sum(answer_atoms(row)[:-1])
        key = row['responder'], measure, onset
        if function in ('common_tone', 'bass_anchor'):
            targets[key] = function
            continue
        first = melody_pitches[donor, measure, Fraction(0)][0]
        second = melody_pitches[donor, measure, Fraction(*row['atom_lengths'][0])][0]
        # Use diatonic contour just as the theme does; spelled semitones need
        # not coincide across different harmonies.
        opening = tuple(p.octave * 7 + 'cdefgab'.index(p.step) for p in (first, second))
        if opening[0] == opening[1]:
            raise ValueError('FUNCTIONAL_DIALOGUE_STATIC_CALL_ENDING')
        targets[key] = 1 if opening[1] > opening[0] else -1
    return targets


def voice_durations(row, voice, bar_length):
    """Yield (notated length, rest) with exactly one physical donor sustain."""
    atoms = tuple(Fraction(*d) for d in row['atom_lengths'])
    at = Fraction(*row['response_onset'])
    release = Fraction(*row['release'])
    answer = answer_atoms(row)
    if voice == row['donor']:
        start = Fraction(*row.get('donor_onset', (0, 1)))
        first = tuple(Fraction(*d) for d in row.get('opening_atoms', row['atom_lengths']))
        lengths = [(start, True)] if start else []
        lengths.extend((v, False) for v in first[:-1])
        lengths.append((release - start - sum(first[:-1]), False))
        if row['mode'] == 'ostinato':
            # The caller can continue developing the line above the repeating pulse.
            lengths.extend((v, False) for v in reversed(atoms))
    elif voice == row['responder']:
        if row['mode'] == 'ostinato':
            lengths = [(v, False) for v in atoms]
        else:
            # A guitar's structural bass may ring under the call before it answers.
            lengths = [(at, row['responder_role'] != 'bass')]
        lengths.extend((v, False) for v in answer)
    else:
        raise ValueError('FUNCTIONAL_DIALOGUE_VOICE')
    end = sum(v for v, _ in lengths)
    if end > bar_length:
        raise ValueError('FUNCTIONAL_DIALOGUE_BAR')
    if end < bar_length:
        lengths.append((bar_length - end, True))
    return tuple((d, rest) for length, rest in lengths
        for d in split_binary(length, max_dots=1))
