"""Finite support-window eligibility from actual timed bass material.

No composer, Event allocation, or reader imports. A context contains timing and
rest ownership, never selected pitches or a persisted feasibility assertion.
"""
from copy import deepcopy
from fractions import Fraction

ALGORITHM = 'timed-bass-support-register-v1'


def require(ok, reason):
    if not ok:
        raise ValueError('REGISTER_JOINT_' + reason)


def selected(instrumentation, voicing, grammar, harmony_policy):
    """Prune ordinary current material; explicit other owners keep allocation.

    This applicability choice precedes all window/domain construction. It is
    never a retry after a failed filter, and omitted context makes no joint
    feasibility claim for passing notes, explicit ties or no-chord intervals.
    """
    from .instrument_profiles import RESOURCE_PROFILE
    return (instrumentation or {}).get('range_profile') == RESOURCE_PROFILE and (
        voicing or {}).get('arrangement_order') == 'instrumental_roles' and not (
        voicing.get('passing', {}).get('windows')
        or (grammar or {}).get('state_context', {}).get('ties')
        or 'relation:tie' in (grammar or {}).get('rhythm_targets', ())
        or any(row.get('bass') is None for row in (harmony_policy or {}).get('events', ())))


def ratio(value):
    require(type(value) is dict and set(value) == {'numerator', 'denominator'}
        and all(type(value[k]) is int for k in value) and value['denominator'] > 0, 'RATIONAL')
    result = Fraction(value['numerator'], value['denominator'])
    require(wire(result) == value, 'CANONICAL_RATIONAL')
    return result


def wire(value):
    return {'numerator': value.numerator, 'denominator': value.denominator}


def prepare(schedule, voices, *, silent_measures=(), measures=()):
    """Project the already prepared common Cells without choosing rhythm again."""
    owners = [dict(voice_id=v.voice_id, part_id=v.part_id, role=v.role)
        for v in voices if v.role in {'melody', 'support', 'bass'}]
    ids = {v['voice_id'] for v in owners}
    silent = {(v, m) for v, rows in silent_measures for m in rows}
    rows = []
    for span in schedule:
        if span.voice_id not in ids or (span.voice_id, span.measure_index) in silent:
            continue
        onset = span.start
        for cell in span.cells:
            for index, duration in enumerate(cell.durations):
                rows.append(dict(voice_id=span.voice_id, measure_index=span.measure_index,
                    onset=wire(onset), duration=wire(duration.effective), rest=index in cell.rest_indices))
                onset += duration.effective
    durations = {m.number: m.duration for m in measures}
    rows.extend(dict(voice_id=v, measure_index=m, onset=wire(Fraction(0)),
        duration=wire(durations[m]), rest=True) for v, m in silent if v in ids)
    order = {v['voice_id']: i for i, v in enumerate(owners)}
    rows.sort(key=lambda r: (order[r['voice_id']], r['measure_index'], ratio(r['onset'])))
    return dict(algorithm=ALGORITHM, owners=owners, cells=rows)


def topology(context, instrumentation, policy, measures):
    """Rebuild complete declared owners even for a complete-part projection."""
    from .instrumentation import normalize_declaration
    require(type(context) is dict and set(context) == {'algorithm', 'owners', 'cells'}
        and context['algorithm'] == ALGORITHM and type(context['owners']) is list
        and type(context['cells']) is list, 'CONTEXT')
    declared = normalize_declaration(instrumentation)
    require(declared == instrumentation, 'DECLARATION_CANONICAL')
    by_part = {p['part_id']: p for p in declared['parts']}
    registered = {r['voice_id']: r for r in policy['voices']}
    owners = context['owners']
    require(len(owners) == len(registered) and all(type(v) is dict
        and set(v) == {'voice_id', 'part_id', 'role'}
        and all(type(v[k]) is str for k in v) for v in owners), 'OWNERS')
    require([v['voice_id'] for v in owners] == [r['voice_id'] for r in policy['voices']], 'OWNER_ORDER')
    parts, voices = [], []
    for owner in owners:
        voice, part_id = owner['voice_id'], owner['part_id']
        require(part_id in by_part and registered[voice]['part_id'] == part_id, 'PART_BINDING')
        part = by_part[part_id]
        require(owner['role'] == part['role'] and owner['role'] in {'melody', 'support', 'bass'}
            and part['voice_count'] == 1, 'ROLE_BINDING')
        offset = part['chromatic_transposition'] + 12 * part['octave_transposition']
        parts.append(dict(part_id=part_id, instrument_id=part['instrument_id'], sound_kind='pitched',
            transposition_semitones=offset, declared_range=dict(
                written_min=part['written_range'][0], written_max=part['written_range'][1],
                sounding_min=part['sounding_range'][0], sounding_max=part['sounding_range'][1],
                policy='conservative_synthetic_profile_not_universal_instrument_range')))
        voices.append(deepcopy(owner))
    lengths = {m['number']: ratio(m['duration']) for m in measures}
    require(set(lengths) == set(range(1, len(measures) + 1)), 'MEASURES')
    cursor = {(v['voice_id'], m): Fraction(0) for v in owners for m in lengths}
    order = {v['voice_id']: i for i, v in enumerate(owners)}
    previous = None
    for row in context['cells']:
        require(type(row) is dict and set(row) == {'voice_id', 'measure_index', 'onset', 'duration', 'rest'}
            and type(row['voice_id']) is str and row['voice_id'] in registered
            and type(row['measure_index']) is int and row['measure_index'] in lengths
            and type(row['rest']) is bool, 'CELL')
        start, duration = ratio(row['onset']), ratio(row['duration'])
        key = row['voice_id'], row['measure_index']
        marker = order[key[0]], key[1], start
        require((previous is None or previous < marker) and cursor[key] == start
            and duration > 0 and start + duration <= lengths[key[1]], 'CELL_PARTITION')
        cursor[key] += duration
        previous = marker
    require(all(value == lengths[m] for (_, m), value in cursor.items()), 'COMPLETE_CELLS')
    return parts, voices


def support_domains(context, selection, harmony_policy, harmonies, voicing, parts, voices,
                    measures, phrases, bass_windows, *, guides=None):
    """Necessary local order domains; the full voice-leading graph stays final."""
    from .constrained_voicing import candidates, slot_for, requires_melody_ceiling
    from .developed_bass import selected as developed, joint_member_domain
    from .voicing import pitch
    from .register_plan import window_for
    starts, cursor = {}, Fraction(0)
    lengths = {}
    for measure in measures:
        number = measure['number']; starts[number] = cursor
        lengths[number] = ratio(measure['duration']); cursor += lengths[number]
    declarations = {h['harmony_id']: d for h, d in zip(harmonies, harmony_policy['events'], strict=True)}
    owners = {v['voice_id']: v for v in voices}
    by_part = {p['part_id']: p for p in parts}
    def harmony_at(cell):
        return next(h for h in harmonies if h['anchor']['measure_index'] == cell['measure_index']
            and ratio(h['anchor']['onset']) <= ratio(cell['onset'])
            < ratio(h['anchor']['onset']) + ratio(h['duration']))
    bass, support, counts = [], [], {}
    guide_pair = (guides is not None and sum(v['role'] == 'support' for v in voices) >= 2
        and selection.get('policy', selection).get('sampling', {}).get('harmony_mode') == 'auto')
    for cell in context['cells']:
        if cell['rest']:
            continue
        voice = owners[cell['voice_id']]; role = voice['role']
        if role not in {'bass', 'support'}:
            continue
        number = cell['measure_index']; onset = ratio(cell['onset']); duration = ratio(cell['duration'])
        harmony = harmony_at(cell)
        declaration = declarations[harmony['harmony_id']]
        start, end = starts[number] + onset, starts[number] + onset + duration
        part = by_part[voice['part_id']]
        if role == 'bass':
            window = window_for({'windows': bass_windows}, voice['voice_id'], number)
            count_key = voice['voice_id'], harmony['harmony_id']
            if developed(selection):
                phrase = next(p for p in phrases if p['voice_id'] == voice['voice_id']
                    and p['start_measure'] <= number <= p['end_measure'])
                members = joint_member_domain(selection, voice['voice_id'], number, counts.get(count_key, 0),
                    harmony, declaration, window, cadence=phrase['cadence'] != 'continuation'
                    and number == phrase['end_measure'] and onset + duration == lengths[number])
                values = tuple(value for _, value in members)
                counts[count_key] = counts.get(count_key, 0) + 1
            else:
                spec = declaration['bass']
                require(spec is not None and 'octave' in spec, 'FIXED_BASS_AUTHORITY')
                values = (pitch(harmony['bass_step'] or harmony['root_step'], spec['octave'],
                    harmony['bass_alter'] if harmony['bass_step'] else harmony['root_alter']),)
            bounds = part['declared_range']; offset = part['transposition_semitones']
            values = [p[0] for p in values if window['sounding_min'] <= p[0] <= window['sounding_max']
                and window['written_min'] <= p[0] - offset <= window['written_max']
                and bounds['sounding_min'] <= p[0] <= bounds['sounding_max']
                and bounds['written_min'] <= p[0] - offset <= bounds['written_max']]
            require(bool(values), 'BASS_DOMAIN_EMPTY')
            bass.append((start, end, min(values)))
        else:
            spec = slot_for(voicing, voice['voice_id'], declaration['event_id'])
            recipe = harmony_policy['symbols'][declaration['recipe_ref']]
            values = candidates(harmony['root_step'], harmony['root_alter'], recipe, harmony_policy['policy_id'], spec)
            bounds = part['declared_range']; offset = part['transposition_semitones']
            valid = tuple(candidate for candidate in values if all(
                bounds['sounding_min'] <= p[0] <= bounds['sounding_max']
                and bounds['written_min'] <= p[0] - offset <= bounds['written_max'] for p in candidate.pitches))
            values = tuple(tuple(p[0] for p in candidate.pitches) for candidate in valid)
            notes = ()
            if (guide_pair and spec['placement'] == 'single'
                    and not requires_melody_ceiling(voicing, role, part['instrument_id'])):
                notes = tuple((degree, p[0]) for candidate in valid
                    for _, degree, p in candidate.leaves if degree in (3, 7))
            support.append((voice['voice_id'], number, start, end, values, harmony['harmony_id'], notes))
    result = {}
    for voice, number, start, end, values, harmony_id, notes in support:
        floor = max((minimum for a, b, minimum in bass if a < end and start < b), default=None)
        eligible = tuple(value for value in values if floor is None or min(value) > floor)
        if notes and floor is not None:
            lane = guides.setdefault((number, harmony_id), {}).setdefault(voice, set())
            lane.update((degree, midi) for degree, midi in notes if midi > floor)
        result.setdefault(voice, []).append((number, eligible))
    return result


def prefer_support_pairs(windows, legal, guides):
    """Keep a third and seventh reachable on distinct lanes before allocation.

    The melody has not sounded yet, so this is a preference, never a new
    coverage requirement. Try only a single existing legal window at a time.
    Keep earlier reachable pairs and leave all actual resolutions to the graph.
    """
    pairs = []
    for (number, _), lanes in guides.items():
        group = {i: lanes[w['voice_id']] for i, w in enumerate(windows)
            if i in legal and w['voice_id'] in lanes and w['start_measure'] <= number <= w['end_measure']}
        if len(group) >= 2 and any(d == 7 for notes in group.values() for d, _ in notes):
            pairs.append(group)

    def reachable(group, moved=None, delta=0):
        owners = {3: set(), 7: set()}
        for i, notes in group.items():
            w = windows[i]
            shift = delta if i == moved else 0
            for degree, midi in notes:
                if w['sounding_min'] + shift <= midi <= w['sounding_max'] + shift:
                    owners[degree].add(i)
        return bool(owners[3] and owners[7] and len(owners[3] | owners[7]) >= 2)

    for group in pairs:
        if reachable(group):
            continue
        protected = [other for other in pairs if reachable(other)]
        moves = []
        for i in group:
            for center in legal[i]:
                delta = center - windows[i]['center_midi']
                if (delta and reachable(group, i, delta) and
                        all(reachable(other, i, delta) for other in protected if i in other)):
                    moves.append((abs(delta), i, delta))
        if moves:
            _, index, delta = min(moves)
            for key in ('written_min', 'written_max', 'sounding_min', 'sounding_max', 'center_midi'):
                windows[index][key] += delta


def filter_centers(centers, width, offset, region, domains):
    active = [values for measure, values in domains
        if region['start_measure'] <= measure <= region['end_measure']]
    result = [center for center in centers if all(any(all(
        center - width // 2 <= value - offset <= center + width // 2 for value in candidate)
        for candidate in values) for values in active)]
    require(bool(result), 'SUPPORT_WINDOW_EMPTY')
    return result
