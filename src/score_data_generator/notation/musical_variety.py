"""Explicit structural/surface melody and phrase texture rules.

Pure finite mathematics shared by producer and independent reconstruction. No
Score construction, optimizer, rendering or task files belong in this module.
"""
from fractions import Fraction
from .functional_dialogue import contour_memory, prepare_contours

POLICY = 'rule-sampled-varied-tonal-music-v1'
PHRASE_POLICY = 'rule-sampled-varied-tonal-music-v2'
ROLE_POLICY = 'rule-sampled-varied-tonal-music-v3'
FUNCTIONAL_POLICY = 'rule-sampled-varied-tonal-music-v4'
POLICIES = (POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY)
ACCOMPANIMENT = ('auto', 'offbeat_chords', 'sustained_chords',
                 'ascending', 'descending', 'pendulum', 'alberti')
# Declared before selecting the cohort. Legacy graphs retain their 64-state
# contract. The new state includes two attacks and bounded repetition memory.
GRAPH_LIMITS = (1024, 4096, 524288, 16777216)


def selected(value):
    return isinstance(value, dict) and value.get('policy', value).get('policy_id') in POLICIES


def phrase_selected(value):
    return isinstance(value, dict) and value.get('policy', value).get('policy_id') in (PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY)


def options(value):
    policy = value.get('policy', value)
    return policy.get('sampling', policy)['variety']


def normalize(value, *, policy=POLICY):
    if policy in (PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY):
        from .phrase_texture import normalize as phrase_normalize
        return phrase_normalize(value, role_policy=policy in (ROLE_POLICY, FUNCTIONAL_POLICY))
    if (type(value) is not dict or set(value) != {'development', 'expression', 'accompaniment', 'repetition_windows'}
            or type(value['development']) is not bool or type(value['expression']) is not bool
            or value['accompaniment'] not in ACCOMPANIMENT or type(value['repetition_windows']) is not list):
        raise ValueError('MUSICAL_VARIETY_SELECTION')
    seen = set()
    for row in value['repetition_windows']:
        if (type(row) is not dict or set(row) != {'voice_id', 'start_measure', 'end_measure', 'intent'}
                or type(row['voice_id']) is not str or not row['voice_id']
                or any(type(row[k]) is not int for k in ('start_measure', 'end_measure'))
                or not 1 <= row['start_measure'] <= row['end_measure'] <= 128
                or row['intent'] not in ('ostinato', 'pedal', 'repeated_note')):
            raise ValueError('MUSICAL_VARIETY_REPETITION_INTENT')
        keys = {(row['voice_id'], n) for n in range(row['start_measure'], row['end_measure'] + 1)}
        if seen & keys:
            raise ValueError('MUSICAL_VARIETY_REPETITION_OVERLAP')
        seen |= keys
    from copy import deepcopy
    return deepcopy(value)


def prepare_rows(rows, selection, voice):
    """Assign motive targets to metric/harmonic anchors before selecting pitch."""
    from .tonal_grammar import metric_groups
    groups = metric_groups(selection['meter'])
    strong = {sum(groups[:i], Fraction(0)) for i in range(len(groups))}
    ordinal = {}
    declarations = options(selection)['repetition_windows']
    calls = {r['measure_index']: r for r in (selection.get('development') or {}).get('interactions', ())
             if r['donor'] == voice and r.get('arrival_function')}
    for row in rows:
        row['structural'] = row['onset'] in strong or row['onset'] == Fraction(*row['harmony']['onset'])
        call = calls.get(row['harmony']['measure_index'])
        if call:
            notes = tuple(Fraction(*a) for a in call['atom_lengths'])
            if row['onset'] in (0, sum(notes[:-1])):
                # The sustained call landing is a structural event, including
                # when its attack anticipates the next metric accent.
                row['phrase_anchor'] = True
                row['structural'] = True
            elif row['onset'] < sum(notes) and not row['structural']:
                row['phrase_surface'] = call['section_id']
        row['intentional_repetition'] = any(d['voice_id'] == voice and
            d['start_measure'] <= row['harmony']['measure_index'] <= d['end_measure'] for d in declarations)
        if phrase_selected(selection):
            # A declaration never disables history in v2. Its actual material
            # and surrounding activity are separately verified on the source.
            row['intentional_repetition'] = False
        section = row.get('development_section', row['harmony']['section_ref'])
        motive = row.pop('variety_motive')
        tonic = row.pop('variety_tonic')
        n = ordinal.get(section, 0)
        row['target'] = tonic + motive[n % len(motive)]
        # Surface attacks do not advance the structural motive clock.
        if row['structural']:
            ordinal[section] = n + 1
        row['motive_delta'] = None  # Anchor direction is not an adjacent surface duty.
    prepare_contours(rows, selection, voice)
    return rows


def transition(state, current, before, row):
    """Exact state for pending NCT, same-note and period-two history.

    Counts saturate at four because the declared cost saturates there; elapsed
    repeated time saturates at half a whole note. Neither a section ID nor a
    short rest resets history. Tie-held surface continuations are not attacks.
    """
    from .tonal_grammar import melody_edge
    previous = state[0] if state else None
    ancestor = state[1] if state else None
    ordinary = {k: v for k, v in row.items() if k not in ('development_section', 'motive_delta')}
    edge = melody_edge(previous, current, before, ordinary, ancestor)
    if edge is None:
        return None
    direction = state[7:]
    if 'contour_operation' in row:
        direction = contour_memory(direction, previous, current, row)
        if direction is None:
            return None
    target_distance = abs((current[1] - row['target'] + 3) % 7 - 3)
    # Reuse the old motion/range preference, with a strong structural target
    # and a weak surface target instead of a strong target at every sixteenth.
    edge += (13 if row['structural'] else -2) * target_distance
    held = row.get('nonchord') in ('suspension', 'retardation', 'pedal')
    last_attack = state[5] if state else None
    older_attack = state[6] if state else None
    if held and state:
        return (current, previous, state[2], state[3], state[4], last_attack, older_attack, *direction), edge
    same = last_attack is not None and current[0] == last_attack[0]
    run = min(4, state[2] + 1) if same else 1
    elapsed = min(Fraction(1, 2), state[4] + row['duration']) if same else min(Fraction(1, 2), row['duration'])
    alternating = bool(older_attack is not None and current[0] == older_attack[0]
        and current[0] != last_attack[0])
    cycle = min(4, state[3] + 1) if alternating else 0
    if not row['intentional_repetition']:
        if same:
            edge += (0, 0, 12, 36, 72)[run] + int(48 * elapsed)
        if alternating:
            edge += (0, 4, 12, 28, 48)[cycle]
    return (current, previous, run, cycle, elapsed, current, last_attack, *direction), edge


def texture_order(selection, voice, measure, lanes, count, *, durations=None, start=None):
    """A phrase-stable order of actual optimized chord members."""
    from .rule_sampling import address, choose
    section = next(s for s in selection['sections'] if s['start_measure'] <= measure < s['start_measure'] + s['measure_count'])
    choice = options(selection)['accompaniment']
    row = None
    if phrase_selected(selection) and choice == 'auto':
        row = next(b for b in selection['bars']
            if b['voice_id'] == voice and b['measure_index'] == measure)
        choice = row['tone_order']
    if choice == 'auto':
        choice = choose(address(selection['policy'], 'texture', voice, section['section_id'], 'member_order'),
                        ('ascending', 'descending', 'pendulum', 'alberti'))
    order = tuple(range(lanes))
    if choice == 'descending':
        order = order[::-1]
    elif choice == 'pendulum':
        order = (*order, *order[-2:0:-1])
    elif choice == 'alberti':
        order = tuple(i for j in range(lanes - 1) for i in (j, lanes - 1))
    if count < lanes:
        raise ValueError('MUSICAL_VARIETY_TEXTURE_ALL_LANES_REQUIRED')
    if row is not None and 'pulse_contour' in row.get('development',{}):
        from .phrase_figures import shape_order
        if durations is None or count != len(durations) or start is None:
            raise ValueError('PIANO_FIGURE_CLOCK')
        shaped = shape_order(selection, row, order, lanes, durations, start)
        if shaped is not None:
            return shaped
    # Preserve phase after the first presentation. Restarting at 'lanes'
    # made a triadic pendulum identical to repeated ascent for six attacks.
    sequence = tuple(order[i % len(order)] for i in range(count))
    if len(set(sequence)) == lanes:
        return sequence
    # A very short four-lane Alberti figure may need the final inner
    # member before another top note. Keep every selected chord member.
    return tuple(dict.fromkeys(order)) + sequence[lanes:]
