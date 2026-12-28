"""Soft phrase goals on one fixed structural/prepared guitar allocation.

This is an exact finite event graph, not a new harmony or rhythm composer.
The structural search keeps its v1 feasibility witness and objective. Every
candidate below retains that witness; goals cannot relax its hard contracts.
"""
from fractions import Fraction
from hashlib import sha256
import json

from .guitar_realization import (GOAL_POLICY, GOAL_ALGORITHM, MAX_EVENTS, selected_goal, key, q,
    _harmony, _positions, _shape, _domain, _finger_compatible, _cadence_edges, structural_feasibility_plan)

OBJECTIVE = 'tonal-relative-phrase-contour-density-bass-cost'
STRUCTURAL_AUTHORITY = 'fixed-structural-path-with-legacy-v1-event-witness'
GRAPH_SCOPE = 'exact-timed-event-graph-fixed-prepared-and-declared-locks-v1'


def _require(value, reason):
    if not value:
        raise ValueError('GUITAR_GOAL_' + reason)


def _activity_counts(activity, role):
    return (1,) if role == 'bass' else (2, 3) if activity == 'dense' else (1, 2) if activity == 'response' else (1,)


def _density_domain(domain, counts, *, locked, mode):
    """Condition on the declared activity palette before joint sampling."""
    if mode is None or locked:
        return domain
    _require(type(counts) is tuple and counts and tuple(sorted(set(counts))) == counts
        and all(type(count) is int and 1 <= count <= 6 for count in counts), 'COMPLEXITY_ACTIVITY_TARGET')
    result = tuple(positions for positions in domain if len(positions) in counts)
    _require(result, 'COMPLEXITY_ACTIVITY_DOMAIN_EMPTY')
    return result


def _fully_tied_events(rows, starts, baseline, declarations, surface):
    """Derive held leaves from pre-event tie authorities, not event-wide flags."""
    from .guitar_surface import LEAF_POLICY
    incoming = {}
    for declaration in declarations:
        voice, measure = declaration['voice_id'], declaration['from_measure']
        previous = [e for e in rows if e['voice_id'] == voice and e['measure_index'] == measure
            and starts[measure] + q(e['onset']) + q(e['duration']) == starts[measure + 1]]
        following = [e for e in rows if e['voice_id'] == voice and e['measure_index'] == measure + 1
            and q(e['onset']) == 0]
        _require(len(previous) == len(following) == 1, 'TIE_ADJACENT_ATTACK')
        before, after = key(previous[0]), key(following[0])
        old = tuple(baseline[before]['positions']); new = tuple(baseline[after]['positions'])
        if declaration.get('leaf_selection') is not None:
            a, b = surface.get(before), surface.get(after)
            _require(declaration['leaf_selection'] == LEAF_POLICY and a is not None and b is not None
                and a['role'] == 'preparation' and b['role'] == 'suspension'
                and tuple(a['held']) == tuple(b['held']) and a['string_number'] == b['string_number'],
                'TIE_PREPARED_LEAF_AUTHORITY')
            selected = tuple(position for position in old
                if position[0] == a['held'][0] and position[1] == a['string_number'])
            _require(len(selected) == 1, 'TIE_PREPARED_LEAF_MEMBERSHIP')
            held = selected[0]
        else:
            leaf = declaration.get('leaf_index')
            _require(type(leaf) is int and 0 <= leaf < len(old), 'TIE_LEAF_INDEX')
            held = old[leaf]
        _require(held in new, 'TIE_HELD_POSITION_MEMBERSHIP')
        incoming.setdefault(after, set()).add(held)
    return {event_key for event_key, held in incoming.items()
        if baseline[event_key]['positions'] and set(baseline[event_key]['positions']) <= held}


def _address(seed, *parts):
    raw = json.dumps([GOAL_POLICY, seed, *parts], separators=(',', ':'), ensure_ascii=True)
    return int.from_bytes(sha256(raw.encode('ascii')).digest()[:8], 'big')


def event_tonic(source, event):
    """Relative motive zero is the concert tonic at this semantic staff/time."""
    voices = [v for v in source['voices'] if v['voice_id'] == event['voice_id']]
    _require(len(voices) == 1 and 'semantic_staff_id' in voices[0], 'TONAL_VOICE_OWNER')
    position = event['measure_index'], q(event['onset'])
    states = [s for s in source['state_timeline'] if s['staff_id'] == voices[0]['semantic_staff_id']
        and (s['measure_index'], q(s['onset'])) <= position]
    _require(states, 'TONAL_STATE_REQUIRED')
    state = max(states, key=lambda s: (s['measure_index'], q(s['onset'])))
    _require(type(state['concert_key_fifths']) is int and state['key_mode'] in ('major', 'minor'),
        'TONAL_STATE_VALUE')
    return (4 * state['concert_key_fifths'] + (5 if state['key_mode'] == 'minor' else 0)) % 7


def _bounds(source, voice, bar):
    from .register_plan import window_for
    part = source['parts'][0]; limits = part['declared_range']
    window = window_for(source.get('register_plan'), voice, bar)
    _require(window is not None, 'REGISTER_WINDOW_REQUIRED')
    low = max(limits['sounding_min'], limits['written_min'] + part['transposition_semitones'], window['sounding_min'])
    high = min(limits['sounding_max'], limits['written_max'] + part['transposition_semitones'], window['sounding_max'])
    _require(low <= high, 'REGISTER_INTERSECTION')
    return low, high, window['center_midi'] + part['transposition_semitones']


def phrase_goals(source):
    """Reconstruct targets from actual form/motive/activity/register owners."""
    voices = {v['voice_id']: v for v in source['voices']}
    variation = source.get('score_variation') or {}
    bars = variation.get('bars', [])
    # The structural bass still owns the chord root. A temporary foreground
    # player borrows the actual developed section motive, not the same global
    # phrase on every return. The string graph applies it to unlocked attacks.
    lower_leads = {p['section_id']: p['lead_voice']
        for p in (variation.get('development') or {}).get('sections', ())
        if voices.get(p['lead_voice'], {}).get('role') == 'bass'}
    by_start = {(b['voice_id'], b['measure_index']): b['section_id'] for b in bars}
    result = []
    for phrase in source['grammar_plan']['phrases']:
        voice = phrase['voice_id']; start = phrase['start_measure']; end = phrase['end_measure']
        _require(voice in voices and voices[voice]['role'] in ('melody', 'bass'), 'PHRASE_VOICE')
        section = by_start.get((voice, start))
        motive = phrase.get('motive_degrees')
        motive_source = 'grammar_phrase'
        if motive == [] and phrase['transform'] == 'harmonic_owner' and voices[voice]['role'] == 'bass':
            # Sectional form deliberately leaves a harmony-owned bass without
            # a per-section melodic reference. Its common phrase motive may
            # guide unlocked interior attacks; structural locks still win.
            if lower_leads.get(section) == voice:
                form = source['grammar_plan']['policy'].get('section_form') or {}
                motive = form.get('motives', {}).get('develop_' + section)
                motive_source = 'developed_section'
            else:
                motive = (source.get('phrase_plan') or {}).get('motive_degrees')
                motive_source = 'common_phrase_plan'
        _require(type(motive) in (tuple, list) and 1 <= len(motive) <= 128
            and all(type(n) is int and -64 <= n <= 64 for n in motive), 'MOTIVE_REQUIRED')
        row = dict(goal_id=f'guitar_goal_{voice}_{start}_{end}', voice_id=voice,
            phrase_start=start, phrase_end=end, role=voices[voice]['role'],
            motive_degrees=list(motive), motive_source=motive_source,
            transform=phrase['transform'], cadence=phrase['cadence'], bars=[])
        for bar in range(start, end + 1):
            actual = [b for b in bars if b['voice_id'] == voice and b['measure_index'] == bar]
            _require(len(actual) == 1, 'ACTUAL_ACTIVITY_OWNER')
            activity = actual[0]['activity']; low, high, center = _bounds(source, voice, bar)
            palette = _activity_counts(activity, row['role'])
            density = 1 if row['role'] == 'bass' else palette[
                _address(source['seed'], 'density', voice, start, end, bar, activity) % len(palette)]
            if section in lower_leads and row['role'] == 'melody' and bar in (start, end):
                # Thin the answering treble at the entry, then let the
                # harmony fill out toward the landing. Only a preference:
                # every legal string assignment stays in the sampled domain.
                density = palette[-1] if bar == end else palette[0]
            row['bars'].append(dict(measure_index=bar, activity=activity,
                phrase_role=actual[0].get('phrase_role', row['role']),
                section_id=actual[0]['section_id'], reference_section=actual[0]['reference_section'],
                center_midi=center, sounding_min=low, sounding_max=high, target_leaf_count=density))
        result.append(row)
    _require(result and len({r['goal_id'] for r in result}) == len(result), 'PHRASE_GOAL_MEMBERSHIP')
    return result


def _problem(source, selection, structural, surface):
    from .guitar_surface import _joint_json
    from .guitar_voicing import PROCEDURAL_GRAPH_STATES, PROCEDURAL_GRAPH_EDGES
    # Finished pitches, event IDs and presentation receipts are not inputs to
    # pre-event planning. The reader separately checks every actual leaf.
    timed = {k: source.get(k) for k in ('seed', 'parts', 'voices', 'measures', 'state_timeline',
        'harmonies', 'score_variation', 'register_plan', 'phrase_plan')}
    # The completed source adds derived schedule metadata. The actual timed
    # harmonies above and the explicit bass policy are the solver inputs.
    timed['structured_harmony'] = {'policy': source['structured_harmony']['policy']}
    timed['grammar_plan'] = {k: source['grammar_plan'][k] for k in ('policy', 'phrases')}
    timed['tablature'] = {'setups': source['tablature']['setups']}
    timed['events'] = [dict(voice_id=e['voice_id'], measure_index=e['measure_index'],
        onset=e['onset'], duration=e['duration'], kind=e['kind'] if e['kind'] in ('rest', 'mrest') else 'note')
        for e in source['events']]
    prepared = [dict(voice_id=k[0], measure_index=k[1], onset=k[2], value={**v, 'shape': _shape(v['shape'])})
        for k, v in sorted((surface or {}).items())]
    shapes = {h: None if shape is None else _shape(shape) for h, shape in structural.items()}
    return _joint_json(dict(objective=OBJECTIVE, source=timed, selection=selection, structural=shapes, surface=prepared,
        limits=dict(states=PROCEDURAL_GRAPH_STATES, work=PROCEDURAL_GRAPH_EDGES, events=MAX_EVENTS)))


def goal_plan(source, selection, structural, *, surface=None):
    from score_data_generator.dataset.validation_session import operation_computation_result
    from .graph_profiles import current_observer
    _require(selected_goal(selection), 'EXPLICIT_SELECTION_REQUIRED')
    problem = _problem(source, selection, structural, surface)
    observer = current_observer()
    def calculate():
        frozen = problem['source']
        prepared = {(r['voice_id'], r['measure_index'], q(r['onset'])): r['value'] for r in problem['surface']}
        planned, goals, receipt = _solve(frozen, problem['selection'], problem['structural'], prepared)
        return dict(planned=[dict(voice_id=k[0], measure_index=k[1], onset=dict(
            numerator=k[2].numerator, denominator=k[2].denominator), value=row) for k, row in planned.items()],
            goals=goals, receipt=receipt)
    result, reused = operation_computation_result('guitar_phrase_goal_graph', GOAL_ALGORITHM, problem, calculate)
    _require(problem == _problem(source, selection, structural, surface), 'INPUT_CHANGED_DURING_CALCULATION')
    planned = {}
    for row in result['planned']:
        value = row['value']; value['positions'] = tuple(tuple(p) for p in value['positions'])
        planned[row['voice_id'], row['measure_index'], q(row['onset'])] = value
    if reused and observer is not None:
        observer(dict(owner='guitar_phrase_goals', algorithm=GOAL_ALGORITHM, event='computation_reuse',
            current_physical_computations=0, reused_logical_work=result['receipt']['checked_transitions']))
    return planned, result['goals'], result['receipt']


def _simultaneous_arrivals(theory, contexts, harmonies, cadence_keys, events, base, bass, interval):
    """Constrain only bass attacks needed at an actual upper cadence edge.

    A bass attack between its own two anchors can still sound under the
    upper voice's last attack. A later bass arrival cannot supply it.
    """
    from .tonal_grammar import tone_map
    goals = {r['to_harmony']: r['kind'] for r in theory.get('cadences', ())}
    required = {}
    for k in cadence_keys:
        if not bass or k[0] in bass:
            continue
        h = contexts[harmonies[k]['harmony_id']]
        kind = goals[h['harmony_ref']]
        degrees = ((3,5) if kind in ('IAC','modal_IAC') else
                   (3,) if kind in ('deceptive','modal_deceptive') else (1,))
        pcs = {( (0,2,4,5,7,9,11)[step] + alter) % 12
               for (step, alter), degree in tone_map(h).items() if degree in degrees}
        if any(p % 12 in pcs for p, _, _ in base[k]['positions']):
            continue
        start = interval(events[k])[0]
        for key, e in events.items():
            if key[0] in bass and interval(e)[0] <= start < interval(e)[1]:
                required[key] = required.get(key, pcs) & pcs
    return required


def _solve(source, selection, structural, surface):
    from .guitar_voicing import validate_setup, PROCEDURAL_GRAPH_STATES, PROCEDURAL_GRAPH_EDGES, PROCEDURAL_DOMAIN_LIMIT
    from .guitar_surface import _spelling
    from .tonal_grammar import harmonic_context
    from .graph_profiles import current_observer
    setup_rows = source['tablature']['setups']
    _require(len(setup_rows) == 1 and setup_rows[0]['part_id'] == source['parts'][0]['part_id'], 'SETUP_OWNER')
    setup = setup_rows[0]; validate_setup(setup)
    observer = current_observer(); checked = 0; reported = -1
    def work(amount=1):
        nonlocal checked, reported
        checked += amount
        _require(checked <= PROCEDURAL_GRAPH_EDGES, 'FINITE_WORK_BUDGET_EXHAUSTED')
        if observer is not None and checked // 256 != reported:
            reported = checked // 256
            observer(dict(owner='guitar_phrase_goals', algorithm=GOAL_ALGORITHM, event='progress',
                checked_transitions=checked, work_semantics='cold_exact_graph_logical_work'))
    # An explicit legal witness, not a fallback after a failed goal search.
    base = structural_feasibility_plan(source, selection, structural, surface=surface, _work=work, _memo={})
    goals = phrase_goals(source)
    voices = tuple(v['voice_id'] for v in source['voices']); roles = {v['voice_id']: v['role'] for v in source['voices']}
    bass = {v for v in voices if roles[v] == 'bass'}
    starts = {}; cursor = Fraction(0)
    for m in source['measures']:
        starts[m['number']] = cursor; cursor += q(m['duration'])
    rows = sorted((e for e in source['events'] if e['kind'] not in ('rest', 'mrest')),
        key=lambda e: (starts[e['measure_index']] + q(e['onset']), e['voice_id'] not in bass, e['voice_id']))
    _require(len(rows) <= MAX_EVENTS and rows, 'EVENT_BOUND')
    theory = (source.get('score_variation') or {}).get('theory')
    contexts = harmonic_context(theory, source['harmonies'], source['structured_harmony']['policy'],
        selection=source['score_variation']) if theory else {h['harmony_id']: dict(h, recipe=dict(
            kind=h.get('harmony_kind', 'chord'), quality=h['quality'], degrees=h.get('degrees', []))) for h in source['harmonies']}
    by_key = {key(e): e for e in rows}; reasons = {key(e): set() for e in rows}
    def interval(e):
        at = starts[e['measure_index']] + q(e['onset'])
        return at, at + q(e['duration'])
    for k in surface:
        _require(k in by_key, 'PREPARED_ATTACK_MEMBERSHIP')
        reasons[k].add('prepared_surface')
    ties = ((source['grammar_plan']['policy'].get('state_context') or {}).get('ties') or ())
    for tie in ties:
        bar = tie['from_measure']; voice = tie['voice_id']
        for e in rows:
            if e['voice_id'] == voice and (e['measure_index'] == bar and interval(e)[1] == starts[bar + 1]
                    or e['measure_index'] == bar + 1 and q(e['onset']) == 0):
                reasons[key(e)].add('tie_chain')
    harmony_at = {k: _harmony(source, e) for k, e in by_key.items()}
    cadence_keys = _cadence_edges(rows, lambda event: harmony_at[key(event)], contexts, theory or {})
    declarations = (source.get('structured_harmony') or {}).get('policy', {}).get('events', ())
    h_decl = {h['harmony_id']: d for h, d in zip(source['harmonies'], declarations, strict=bool(declarations))}
    for e in rows:
        k = key(e); h = harmony_at[k]
        if k in cadence_keys:
            reasons[k].add('cadence')
        if e['voice_id'] not in bass:
            if len(voices) == 1 and q(e['onset']) == q(h['anchor']['onset']):
                reasons[k].add('structural_bass_anchor')
            continue
        declared = h_decl.get(h['harmony_id'], {}).get('bass') or {}
        if q(e['onset']) == q(h['anchor']['onset']): reasons[k].add('structural_bass_anchor')
        if h.get('bass_step') is not None or 'octave' in declared or declared.get('degree', 1) != 1:
            reasons[k].add('explicit_bass')
        if q(e['duration']) >= Fraction(1, 4): reasons[k].add('held_bass')
        at, end = interval(e)
        if any(interval(by_key[p])[0] < end and at < interval(by_key[p])[1] for p in surface):
            reasons[k].add('prepared_bass_reservation')
    from .selection_law import mode_for
    mode = mode_for(source.get('score_variation'))
    arrivals = _simultaneous_arrivals(theory or {}, contexts, harmony_at, cadence_keys,
                                        by_key, base, bass, interval)
    tie_continuations = _fully_tied_events(rows, starts, base, ties, surface) if mode is not None else set()
    domains = []; infos = []; counters = {}; prior_end = {}
    for e in rows:
        work(); k = key(e); h = harmony_at[k]; voice = e['voice_id']; at, end = interval(e)
        matches = [g for g in goals if g['voice_id'] == voice and g['phrase_start'] <= e['measure_index'] <= g['phrase_end']]
        _require(len(matches) == 1, 'EVENT_GOAL_OWNER')
        goal = matches[0]; bar = next(b for b in goal['bars'] if b['measure_index'] == e['measure_index'])
        counts = _activity_counts(bar['activity'], goal['role'])
        ordinal = counters.get(goal['goal_id'], 0); counters[goal['goal_id']] = ordinal + 1
        positions = _positions(structural[h['harmony_id']])
        fixed = tuple(base[k]['positions'])
        if reasons[k]:
            domain = (fixed,)
        else:
            chord_pcs = {p % 12 for p, _, _ in positions}
            extra = []
            for string, opened in enumerate(setup['open_midi'], 1):
                for fret in range(setup['max_fret'] + 1):
                    work(); pitch = opened + setup['capo_fret'] + fret
                    if bar['sounding_min'] <= pitch <= bar['sounding_max'] and pitch % 12 in chord_pcs:
                        extra.append((pitch, string, fret))
            ordinary = _domain(positions, bass=voice in bass, _work=work)
            domain = tuple(sorted(set(ordinary) | {(p,) for p in extra}))
            if mode is not None and voice not in bass:
                # The unlocked pitch/string universe already contains every
                # declared chord position in this register. Combine those
                # positions within the activity palette before joint resource
                # feasibility; one structural shape's subsets are incomplete
                # when its bass string is already held by another voice.
                for count in counts:
                    if count > 1:
                        chords = _domain(tuple(sorted(extra)), leaf_count=count, _work=work)
                        domain = tuple(sorted(set(domain) | set(chords)))
        _require(fixed in domain, 'LEGACY_WITNESS_NOT_IN_GOAL_DOMAIN')
        _require(all(all(bar['sounding_min'] <= p <= bar['sounding_max']
            and 1 <= s <= 6 and 0 <= f <= setup['max_fret']
            and p == setup['open_midi'][s-1] + setup['capo_fret'] + f for p, s, f in d)
            for d in domain), 'ACTUAL_POSITION_DOMAIN')
        domain = _density_domain(domain, counts, locked=bool(reasons[k]), mode=mode)
        if mode is not None:
            _require(len(domain) <= PROCEDURAL_DOMAIN_LIMIT, 'FINITE_DOMAIN_BUDGET_EXHAUSTED')
        if k in arrivals:
            domain = tuple(shape for shape in domain if any(p % 12 in arrivals[k] for p, _, _ in shape))
            _require(bool(domain), 'SIMULTANEOUS_CADENCE_BASS')
        spelling = {}
        # The original feasible path remains an explicit cost reference, not
        # an automatic fallback into the newly conditioned musical domain.
        for d in (*domain, fixed) if mode is not None else domain:
            for p, _, _ in d:
                if p in spelling: continue
                work()
                special = [tuple(v) for v in surface.get(k, {}).get('pitches', ()) if v[0] == p]
                spelling[p] = special[0] if special else _spelling(p, contexts[h['harmony_id']])
        infos.append(dict(event=e, key=k, harmony=h, goal=goal, bar=bar, ordinal=ordinal,
            tonic=event_tonic(source, e),
            at=at, end=end, spelling=spelling, reset=voice in prior_end and prior_end[voice] < at,
            continuation=k in tie_continuations,
            count_group=(voice, e['measure_index']) if mode is not None and not reasons[k] else None))
        prior_end[voice] = end; domains.append(domain)
    sampling = None
    if mode is None:
        chosen, cost, baseline_cost, states = _event_graph(source['seed'], infos, domains, base, voices, work,
            state_limit=PROCEDURAL_GRAPH_STATES, bass_voices=bass)
    else:
        seed = source['score_variation']['policy']['root_seed']
        chosen, cost, baseline_cost, states, sampling = _sample_event_graph(
            seed, mode, infos, domains, base, voices, work,
            state_limit=PROCEDURAL_GRAPH_STATES, bass_voices=bass)
    result = {}
    for info, positions in zip(infos, chosen, strict=True):
        k = info['key']; goal = info['goal']
        if info['count_group'] is not None:
            bar = info['bar']
            _require(bar.get('selected_leaf_count', len(positions)) == len(positions), 'ACTIVITY_COUNT_PATH')
            bar['selected_leaf_count'] = len(positions)
        pattern = ('goal_locked' if reasons[k] else 'goal_bass' if goal['role'] == 'bass'
            else 'goal_line' if len(positions) == 1 else 'goal_partial_chord')
        result[k] = dict(harmony_id=info['harmony']['harmony_id'], phrase_start=goal['phrase_start'],
            phrase_end=goal['phrase_end'], pattern=pattern, positions=positions, goal_id=goal['goal_id'],
            tonal_target=info['tonic'] + goal['motive_degrees'][info['ordinal'] % len(goal['motive_degrees'])])
    locks = [dict(voice_id=k[0], measure_index=k[1], onset=dict(numerator=k[2].numerator,
        denominator=k[2].denominator), reasons=sorted(reasons[k])) for k in sorted(reasons) if reasons[k]]
    receipt = dict(algorithm=GOAL_ALGORITHM, objective=OBJECTIVE, structural_authority=STRUCTURAL_AUTHORITY,
        graph_scope=GRAPH_SCOPE, objective_cost=cost, baseline_objective_cost=baseline_cost,
        checked_transitions=checked, retained_states=states,
        work_semantics='cold-exact-calculation-including-v1-feasibility-witness', locks=locks)
    if sampling is not None:
        if 'correction' in sampling:
            receipt['correction'] = sampling.pop('correction')
        receipt['sampling'] = sampling
        receipt['objective'] = 'conditional-whole-chord-history-preference'
        receipt['graph_scope'] = 'semantic-pitch-path-with-existential-string-resources'
    if observer is not None:
        observer(dict(owner='guitar_phrase_goals', algorithm=GOAL_ALGORITHM, event='complete',
            checked_transitions=checked, retained_states=states, objective_cost=cost))
    return result, goals, receipt


def _cost(info, positions, previous):
    from .music_development import motive_cost
    role = info['goal']['role']; motive = info['goal']['motive_degrees']; index = info['ordinal']
    current = info['spelling'][min(p for p, _, _ in positions) if role == 'bass' else max(p for p, _, _ in positions)]
    if info['reset']: previous = None
    target = info['tonic'] + motive[index % len(motive)]
    delta = motive[index % len(motive)] - motive[(index - 1) % len(motive)] if index else 0
    center = info['bar']['center_midi']
    # The existing motive cost distinguishes intended repeated degrees from a
    # line that should move. Density is a soft goal, never note removal.
    value = motive_cost(current, target, previous, delta)
    value += abs(current[0] - center) + 20 * abs(len(positions) - info['bar']['target_leaf_count'])
    if previous is not None:
        value += abs(current[0] - previous[0])
    return value, current


def _event_graph(seed, infos, domains, baseline, voices, work, *, state_limit, bass_voices=(), baseline_bound=True):
    """Exact DAG optimum for fixed domains; finite states, no beam pruning."""
    # node = (cost, rank, predecessor, choice); state carries only future-relevant
    # held strings and last melodic/bass pitch. Full paths are not copied.
    nodes = [(0, 0, None, ())]
    layer = {((), (None,) * len(voices)): 0}
    finger_cache = {}
    # A rest already resets the next event's motion cost. Forget precisely
    # that dead history, not a beam-search approximation of live candidates.
    next_use = [None] * len(voices); required_after = [None] * len(infos)
    for index in range(len(infos)-1, -1, -1):
        required_after[index] = tuple(next_use)
        next_use[voices.index(infos[index]['event']['voice_id'])] = not infos[index].get('reset', False)
    for index, (info, domain) in enumerate(zip(infos, domains, strict=True)):
        voice = voices.index(info['event']['voice_id']); at = info['at']; end = info['end']
        following = {}; addresses = {}; costs = {}
        for (held, last), parent in layer.items():
            active = tuple(r for r in held if r[0] > at)
            occupied = {r[2] for r in active}
            for positions in domain:
                work()
                if any(s in occupied for _, s, _ in positions): continue
                together = tuple((p, s, f) for _, p, s, f, _ in active) + positions
                bass_pitches = [p for _, p, _, _, owner in active if voices[owner] in bass_voices]
                upper_pitches = [p for _, p, _, _, owner in active if voices[owner] not in bass_voices]
                (bass_pitches if voices[voice] in bass_voices else upper_pitches).extend(p for p, _, _ in positions)
                # The v1 shape-minimum bass never crosses another simultaneous
                # voice. New interior motion preserves this implicit ordering.
                if bass_pitches and upper_pitches and max(bass_pitches) > min(upper_pitches): continue
                finger_key = tuple(sorted(together))
                legal = finger_cache.get(finger_key)
                if legal is None:
                    legal = _finger_compatible(together)
                    if len(finger_cache) < 1024: finger_cache[finger_key] = legal
                if not legal: continue
                cost_key = positions, last[voice]
                cost_value = costs.get(cost_key)
                if cost_value is None:
                    cost_value = _cost(info, positions, last[voice])
                    if len(costs) < 1024: costs[cost_key] = cost_value
                local, current = cost_value
                updated = list(last); updated[voice] = current
                updated = tuple(p if needed else None for p, needed in zip(updated, required_after[index], strict=True))
                state = (tuple(sorted((*active, *((end, p, s, f, voice) for p, s, f in positions)), key=lambda r:r[2])), updated)
                cost = nodes[parent][0] + local
                # Evaluate only after the unchanged legality/work checks, so
                # cancellation and domain rejection retain their precedence.
                if positions not in addresses:
                    addresses[positions] = _address(seed, 'event', info['key'][0], info['key'][1],
                        info['key'][2].numerator, info['key'][2].denominator, positions)
                rank = (nodes[parent][1], addresses[positions], positions)
                row = (cost, rank, parent, positions)
                if state not in following or row[:2] < following[state][:2]: following[state] = row
        _require(following, 'FINITE_EVENT_GRAPH_EMPTY')
        _require(len(nodes) + len(following) <= state_limit, 'FINITE_STATE_BUDGET_EXHAUSTED')
        ranks = {value: i for i, value in enumerate(sorted({r[1] for r in following.values()}))}
        layer = {}
        for state, (cost, rank, parent, positions) in following.items():
            layer[state] = len(nodes); nodes.append((cost, ranks[rank], parent, positions))
    final = min(layer.values(), key=lambda n: nodes[n][:2]); cost = nodes[final][0]; path = []
    while nodes[final][2] is not None:
        path.append(nodes[final][3]); final = nodes[final][2]
    path.reverse()
    previous = [None] * len(voices); baseline_cost = 0
    for info in infos:
        voice = voices.index(info['event']['voice_id'])
        local, previous[voice] = _cost(info, tuple(baseline[info['key']]['positions']), previous[voice])
        baseline_cost += local
    if baseline_bound:
        _require(cost <= baseline_cost, 'EXACT_WITNESS_COST_BOUND')
    return tuple(path), cost, baseline_cost, len(nodes)


def _compatible_attacks(first, first_bass, second, second_bass):
    if {string for _, string, _ in first}.intersection(string for _, string, _ in second):
        return False
    if first_bass != second_bass:
        low, high = (first, second) if first_bass else (second, first)
        if max(pitch for pitch, _, _ in low) > min(pitch for pitch, _, _ in high):
            return False
    return _finger_compatible((*first, *second))


def _future_string_support(infos, domains, bass_voices, work):
    """Discard only physical choices with no partner at a mandatory overlap.

    This filter supplies future cost equivalence and speeds up existing hard
    transitions. The original ordered musical domain remains the sampling
    domain. Pairwise support is necessary, not sufficient; the ordinary
    union of complete held-string witnesses still decides every actual edge.
    """
    from collections import deque

    options = list(domains)
    overlaps = [[] for _ in infos]
    for index, row in enumerate(infos):
        for later in range(index + 1, len(infos)):
            if infos[later]['at'] >= row['end']:
                break
            overlaps[index].append(later)
            overlaps[later].append(index)
    bass = [row['event']['voice_id'] in bass_voices for row in infos]
    groups = {}
    for i, row in enumerate(infos):
        group = row.get('count_group')
        if group is not None:
            groups.setdefault(group, []).append(i)
    pending = deque(range(len(infos)))
    queued = set(pending)
    while pending:
        i = pending.popleft()
        queued.remove(i)
        group = groups.get(infos[i].get('count_group'), ())
        sizes = set.intersection(*({len(pos) for pos in options[k]} for k in group)) if group else None
        kept = []
        for pos in options[i]:
            if sizes is not None and len(pos) not in sizes:
                continue
            for j in overlaps[i]:
                for partner in options[j]:
                    work()
                    if _compatible_attacks(pos, bass[i], partner, bass[j]):
                        break
                else:
                    break
            else:
                kept.append(pos)
        if len(kept) == len(options[i]):
            continue
        options[i] = tuple(kept)
        for j in (*overlaps[i], *group):
            if j != i and j not in queued:
                pending.append(j)
                queued.add(j)
    return tuple(options)


class _ShapeHistory:
    """Exact thinning of a complete proposal path, never of individual notes.

    Keep movement, the adjacent repeat and all hard/resource constraints in
    the DAG. A lag 2..4 match adds 18 to c. Conditional on the proposed path,
    an independent coin with probability ((12+c)/(12+c+extra))² restores the
    original product weight. A rejected prefix also rejects its unexamined
    continuation. Singleton cuts can be reused only if no delayed edge crosses.
    """
    def __init__(self, seed, musical, delayed, work, laws=None):
        self.laws = laws
        self.scale = guitar_proposal_scale(len(musical)) if laws else 0
        self.seed, self.musical, self.work = seed, musical, work
        self.delayed = delayed
        self.crossing = {k for j, indices in enumerate(delayed) for i in indices for k in range(i, j)}
        self.attempts = [0] * len(musical)
        self.draws = [-1] * len(musical)
        # Keep the established short-graph draw order. Long paths use
        # two-level rejection to avoid multiplying independent retry costs.
        self.coupled_to_prefix = self._crosses if len(musical) > 128 else None

    def proposal_weight(self, cost):
        # A common power-of-two grid avoids a product of unrelated prime
        # denominators. Round UP, then thin the proposed path exactly.
        divisor = (12 + cost)**2
        if not self.scale:
            return Fraction(144, divisor)
        return Fraction((144*self.scale + divisor - 1)//divisor, self.scale)

    def _crosses(self, index, start):
        # All undiscounted movement and string constraints are in the DAG.
        # Only these older shapes can couple a proposal to a prior block.
        return any(i < start for i in self.delayed[index])

    def proposal_joins(self, counts):
        """Find narrow proposal separators inside long, densely coupled runs.

        Unlike a true singleton these require an independent entrance and
        an equality check. Bound the extra rejection factor to 4 per cut,
        with at most two cuts between true proposal separators.
        """
        start = 0
        for j, width in enumerate(counts):
            if width != 1 and j+1 < len(counts):
                continue
            stop = j+1
            if stop-start >= 48 and sum(len(self.delayed[k]) for k in range(start,stop)) >= 40:
                cuts = []
                for _ in range(min(2, (stop-start)//18-1)):
                    # A deterministic partition, independent of shape draws.
                    options = ((counts[p-1], abs(2*p-start-stop), p)
                        for p in range(start+14, stop-13) if 1 < counts[p-1] <= 4
                        and all(abs(p-i) >= 14 for i in cuts))
                    choice = min(options, default=None)
                    if choice is not None:
                        cuts.append(choice[-1])
                yield from sorted(cuts)
            start = stop

    def separates(self, index):
        return index not in self.crossing

    def accept(self, index, path, cost, attempt):
        from .path_sampling import _mass_integer
        self.work(1 + len(self.delayed[index]))
        self.attempts[index] = attempt
        self.draws[index] = -1
        current = self.musical[index][path[index]]
        extra = 18 * sum(self.musical[i][path[i]] == current for i in self.delayed[index])
        if self.scale and self.laws[index] != 'free':
            ratio = Fraction(144, (12 + cost + extra)**2) / self.proposal_weight(cost)
            if ratio == 1:
                return True
            draw = _mass_integer(['guitar_shape_accept', self.seed, index, attempt, path],
                                 ratio.denominator)
            self.draws[index] = draw
            return draw < ratio.numerator
        if not extra:
            return True
        draw = _mass_integer(['guitar_shape_accept', self.seed, index, attempt, path],
                             (12 + cost + extra)**2)
        self.draws[index] = draw
        return draw < (12 + cost)**2


def guitar_proposal_scale(length):
    # Keep the proposal denominator within the existing rational receipt.
    # For short lines use the original exact DAG directly.
    return 1 << min(26, 12000 // length) if length >= 96 else 0


def _live_widths(ends, pitch_sets):
    """Choice count across each cut, before and after half-open releases."""
    width = 1
    widths = []
    releases = [1] * len(ends)
    for i, end in enumerate(ends):
        width //= releases[i]
        if i < end:
            size = len(pitch_sets[i])
            width *= size
            releases[end] *= size
        widths.append(width)
    return widths


def _delayed_history(seed, musical, pitch_sets, following, laws, work, infos, layer_limit):
    """Put cheap older shapes in the proposal, then thin only the residue.

    A busy chord must not force all other bars to pay the product of many
    rejection probabilities. The schedule depends on admissible domains
    and actual overlap before the first draw. It never chooses pitches.
    Graph, resource, mass and correction limits are enforced independently.
    """
    from bisect import bisect_left
    from .guitar_voicing import PROCEDURAL_GRAPH_STATES

    n = len(infos)
    starts = [row['at'] for row in infos]
    last = list(range(n))
    wanted = list(range(n))
    lags = []
    for i, future in enumerate(following):
        size = len(pitch_sets[i])
        if size < 2:
            continue
        # All still-sounding shapes occupy strings, including those from a
        # free voice. Motion also reads the first following weighted attack.
        held = bisect_left(starts, infos[i]['end'], i + 1) - 1
        last[i] = max(held, future[0]) if future and laws[future[0]] != 'free' else held
        wanted[i] = last[i]
        for j in future[1:]:
            if laws[j] != 'free' and not pitch_sets[i].isdisjoint(pitch_sets[j]):
                wanted[i] = max(wanted[i], j)
                lags.append((size * (j - last[i]), j, i))

    delayed = [[] for _ in musical]
    wide = max(_live_widths(wanted, pitch_sets), default=0) > layer_limit
    if wide:
        # Keep half the state budget available for the resource witnesses.
        # The width estimate only budgets optional memory, never determines
        # whether a musical transition is legal.
        capacity = min(layer_limit, PROCEDURAL_GRAPH_STATES // (2 * n))
        widths = _live_widths(last, pitch_sets)
        for _, j, i in sorted(lags):
            cuts = range(last[i], j)
            size = len(pitch_sets[i])
            if any(widths[k] * size > capacity for k in cuts):
                delayed[j].append(i)
            else:
                for k in cuts:
                    widths[k] *= size
                last[i] = max(last[i], j)
    if wide or (guitar_proposal_scale(n) and any(law != 'free' for law in laws)):
        return _ShapeHistory(seed, musical, tuple(tuple(sorted(row)) for row in delayed), work, laws)


# Exact one-layer accelerators. Entries hold references to already materialized
# resources and immutable history, not their Cartesian product or new graph
# states. Exhausting this space affects reuse only.
_EDGE_MEMO_LIMIT = 1024
_SPELLING_LIMIT = 4096


def _sample_event_graph(seed, mode, infos, domains, baseline, voices, work, *, state_limit, bass_voices=()):
    """Sample music once, regardless of how many string witnesses realize it.

    A state retains the complete set of possible held-string states for its
    musical prefix. This determinization is existential for resources, not
    a cheapest-prefix approximation. A second, pitch-locked graph chooses
    one legal physical witness after the complete musical path is selected.
    Free sampling forgets soft history only: resource legality reads held
    strings/pitches/frets/owners, never preference history. Its selected-path
    preference cost is replayed exactly afterward, without an optimum claim.
    """
    from .path_sampling import sample_paths, result_mapping
    from .selection_law import REVISION, laws_for
    from .musical_variety import GRAPH_LIMITS
    musical = tuple(tuple(sorted({tuple(sorted(p for p, _, _ in d)) for d in domain}))
        for domain in domains)
    # A third overlapping event can supply a missing centre fret of a barre,
    # so pairwise fingering compatibility is necessary only when at most two
    # actual attacks sound together. Same-voice overlap is checked by time.
    prior_end = {}
    joint_support = len(voices) == 2
    for row in infos:
        v = row['event']['voice_id']
        if v in prior_end and prior_end[v] > row['at']:
            joint_support = False
        prior_end[v] = row['end']
    supported = _future_string_support(infos, domains, bass_voices, work) if joint_support else domains
    by_music = tuple({pitches: tuple(d for d in domain if tuple(sorted(p for p, _, _ in d)) == pitches)
        for pitches in layer} for layer, domain in zip(musical, supported, strict=True))
    # A spelling/cost may still be needed for an original baseline event.
    # by_music is used for actual transitioned/eligible candidates only.
    # Count retained resource states as well as musical states against the
    # existing guitar graph bound; exactness never permits an unbounded set.
    _require(type(state_limit) is int and state_limit >= 2, 'FINITE_SAMPLING_RESOURCE_BUDGET_EXHAUSTED')
    retained_resources = 1
    retained_music = 1
    seen_layer = -1
    seen_states = set()
    # Different motion histories often have exactly the same set of held
    # strings. Intern that immutable witness set for this layer; the musical
    # prefixes still have distinct counts, histories and probability masses.
    resource_sets = {}
    # Counts are implied by musical pitch tuples, never separate sampling
    # tickets. Keep a voice's per-bar choice only until its last unlocked
    # event; locked/prepared/tied events retain their original cardinality.
    count_groups = tuple(info.get('count_group') for info in infos)
    last_count_use = {group: index for index, group in enumerate(count_groups) if group is not None}
    episodes = [(row['goal']['voice_id'], row['goal']['phrase_start'], row['goal']['phrase_end']) for row in infos]
    laws = laws_for(mode, seed, 'guitar_event_music', episodes)
    # An old shape can only add a repetition surcharge to the next four fresh
    # attacks in its voice. Store the *future edge costs* it affects, not its
    # identity/age. When two prefixes yield the same sums and last spelling,
    # every legal suffix has the same weight. String witnesses stay separate.
    future_attacks = {voice: () for voice in voices}
    following_attacks = [()] * len(infos)
    for index in reversed(range(len(infos))):
        info = infos[index]
        voice = info['event']['voice_id']
        following_attacks[index] = future_attacks[voice]
        if info.get('reset'):
            future_attacks[voice] = ()
        elif not info.get('continuation'):
            future_attacks[voice] = (index, *future_attacks[voice][:3])
    pitch_sets = tuple(frozenset(pitches for pitches in layer if by_music[i][pitches])
                       for i, layer in enumerate(musical))
    correction = _delayed_history(seed, musical, pitch_sets, following_attacks, laws, work, infos, GRAPH_LIMITS[1])

    # The bounded spelling lookup has its own logical work contract.
    # Once it fills, a repeated uncached adjustment still costs one check.
    motion = {}

    def advance_history(index, pitches, history, count):
        info = infos[index]
        if info.get('reset'):
            history = ((), None)
        if info.get('continuation'):
            return 0, history, 0
        surcharges, previous = history
        local, current = _cost(info, by_music[index][pitches][0], previous)
        future = {}
        for layer, candidate, amount in surcharges:
            if layer == index:
                if candidate == pitches:
                    local += amount
            else:
                future[layer, candidate] = amount
        following = following_attacks[index]
        for distance, layer in enumerate(following, 1):
            if laws[layer] == 'free' or pitches not in pitch_sets[layer]:
                continue
            if correction is not None and index in correction.delayed[layer]:
                continue
            # +12 for each of the four preceding matches, +6 at lags 2..4.
            key = layer, pitches
            future[key] = future.get(key, 0) + (12 if distance == 1 else 18)
        if count:
            # Once a per-bar cardinality is locked, impossible future leaf
            # counts can neither be selected nor contribute to a later weight.
            voice_bar = info['key'][:2]
            future = {key: amount for key, amount in future.items()
                      if count_groups[key[0]] != voice_bar or len(key[1]) == count}
        if not joint_support:
            sums = tuple(sorted((layer, candidate, amount) for (layer, candidate), amount in future.items()))
            next_spelling = current if following and laws[following[0]] != 'free' else None
            return (0 if laws[index] == 'free' else local), (sums, next_spelling), 0
        unretained = 0
        if following and laws[following[0]] != 'free':
            first = following[0]
            allowed = pitch_sets[first]
            if count and count_groups[first] == info['key'][:2]:
                allowed = (candidate for candidate in allowed if len(candidate) == count)
            for candidate in allowed:
                adjustment_key = first, candidate, current
                delta = motion.get(adjustment_key)
                if delta is None:
                    work()
                    shape = by_music[first][candidate][0]
                    delta = _cost(infos[first], shape, current)[0] - _cost(infos[first], shape, None)[0]
                    if len(motion) < _SPELLING_LIMIT:
                        motion[adjustment_key] = delta
                    else:
                        unretained += 1
                if delta:
                    key = first, candidate
                    future[key] = future.get(key, 0) + delta
        sums = tuple(sorted((layer, candidate, amount) for (layer, candidate), amount in future.items() if amount))
        return (0 if laws[index] == 'free' else local), (sums, None), unretained

    def musical_cost(info, positions, history):
        if info.get('reset'):
            history = ()
        if info.get('continuation'):
            return 0, history
        pitches = tuple(sorted(p for p, _, _ in positions))
        previous = None if not history else history[-1][1]
        local, current = _cost(info, positions, previous)
        shapes = tuple(row[0] for row in history)
        local += 12 * sum(shape == pitches for shape in shapes)
        for period in (2, 3, 4):
            if len(shapes) >= period and shapes[-period] == pitches:
                local += 6
        return local, (*history, (pitches, current))[-4:]
    memo_budget = min(_EDGE_MEMO_LIMIT, state_limit)
    fingering, transitions = {}, {}

    def position_edges(resources, pitches, index, voice):
        info = infos[index]
        at, end = info['at'], info['end']; following = set()
        next_at = infos[index+1]['at'] if index+1 < len(infos) else None
        for held in resources:
            active = tuple(row for row in held if row[0] > at)
            occupied = {row[2] for row in active}
            for positions in by_music[index][pitches]:
                work()
                if any(string in occupied for _, string, _ in positions): continue
                together = tuple((p, s, f) for _, p, s, f, _ in active) + positions
                lows = [p for _, p, _, _, owner in active if voices[owner] in bass_voices]
                highs = [p for _, p, _, _, owner in active if voices[owner] not in bass_voices]
                (lows if voices[voice] in bass_voices else highs).extend(pitches)
                if lows and highs and max(lows) > min(highs): continue
                if not _finger_compatible(together): continue
                # Current feasibility has already been checked. Release at or
                # before the next actual event cannot affect any suffix;
                # witnesses differing only in those releases are equivalent.
                resource = tuple(sorted(row for row in
                    (*active, *((end, p, s, f, voice) for p, s, f in positions))
                    if next_at is not None and row[0] > next_at))
                if resource not in following:
                    _require(len(following) < state_limit, 'FINITE_SAMPLING_RESOURCE_BUDGET_EXHAUSTED')
                    following.add(resource)
        return frozenset(following)

    def advance(state, pitches, index):
        nonlocal retained_resources, retained_music, seen_layer
        if seen_layer != index:
            seen_layer = index
            seen_states.clear()
            resource_sets.clear()
            fingering.clear()
            transitions.clear()
        resources, histories, counts = state
        info = infos[index]; voice = voices.index(info['event']['voice_id'])
        group = count_groups[index]
        updated_counts = list(counts)
        if group is not None:
            if counts[voice] and counts[voice] != len(pitches): return None
            updated_counts[voice] = len(pitches) if last_count_use[group] > index else 0
        # Check the held fretboard once across every equivalent history.
        # Charge the exact cold traversal on hits too. Search and accounting
        # limits are properties of the problem, never of cache residency.
        key = resources, pitches
        if key in fingering:
            following = fingering[key]
            remaining = len(resources) * len(by_music[index][pitches])
            while remaining > 0:
                step = min(256, remaining)
                work(step)
                remaining -= step
        else:
            following = position_edges(resources, pitches, index, voice)
            if len(fingering) < memo_budget:
                fingering[key] = following
        if not following: return None
        # Prior spelling may belong to a different harmony; retain its actual
        # spelling with the history instead of deriving it from the new chord.
        if mode == 'free':
            # Unit edge mass has no cost-history dependency. Retaining it here
            # would distinguish prefixes with identical resource completions.
            local, updated = 0, histories
        else:
            # Only the moving voice affects this recurrence. Neither a
            # held string number nor the other line's articulation can
            # affect the future spelling or the local motion cost here.
            motion_key = pitches, histories[voice], updated_counts[voice]
            if motion_key in transitions:
                local, history, unretained = transitions[motion_key]
                if unretained:
                    work(unretained)
            else:
                local, history, unretained = advance_history(index, *motion_key)
                if len(transitions) < memo_budget:
                    transitions[motion_key] = local, history, unretained
            updated = list(histories)
            updated[voice] = history
        key = following
        held_set = resource_sets.get(key)
        new_resources = 0 if held_set is not None else len(key)
        next_state = (key if held_set is None else held_set), tuple(updated), tuple(updated_counts)
        if next_state not in seen_states:
            _require(retained_resources + retained_music + new_resources + 1 <= state_limit,
                'FINITE_SAMPLING_RESOURCE_BUDGET_EXHAUSTED')
            if held_set is None:
                resource_sets[key] = key
            seen_states.add(next_state)
            retained_resources += new_resources
            retained_music += 1
        return next_state, local
    from .graph_profiles import current_observer
    observer = current_observer()
    def observe(event):
        layer = event.get('layer')
        if type(layer) is not int or event.get('phase') != 'graph':
            observer(dict(event, graph_owner='guitar_event_music'))
            return
        info = infos[layer]
        fields = dict(voice_id=info['event']['voice_id'], measure_index=info['key'][1],
                      onset_whole=str(info['at']), domain_pitches=len(musical[layer]),
                      domain_positions=len(domains[layer]), layer_law=laws[layer])
        if event['event'] == 'limit' and seen_layer == layer:
            # Only the terminal diagnostic builds these small, bounded sets.
            # The candidate which crosses a layer limit is included here.
            fields.update(observed_successors=len(seen_states),
                          resource_width=len({state[0] for state in seen_states}),
                          history_width=len({state[1] for state in seen_states}),
                          count_width=len({state[2] for state in seen_states}),
                          per_voice_history_width=[len({state[1][v] for state in seen_states}) for v in range(len(voices))])
        observer(dict(event, graph_owner='guitar_event_music', **fields))
    initial_histories = (((), None),) * len(voices)
    sampled = sample_paths(musical, (frozenset(((),)), initial_histories, (0,) * len(voices)), advance,
        law=laws[0], layer_laws=laws, limits=GRAPH_LIMITS, observer=observe if observer is not None else None,
        address=[REVISION, seed, 'guitar_event_music'], correction=correction)
    restricted = tuple(by_music[i][musical[i][choice]] for i, choice in enumerate(sampled.path))
    _require(retained_music == sampled.total_states + 1, 'SAMPLING_STATE_ACCOUNTING')
    remaining = state_limit - retained_music - retained_resources
    _require(remaining >= 2, 'FINITE_SAMPLING_RESOURCE_BUDGET_EXHAUSTED')
    chosen, _, _, witness_states = _event_graph(seed, infos, restricted, baseline, voices, work,
        state_limit=remaining,
        bass_voices=bass_voices, baseline_bound=False)
    histories = [()] * len(voices); baseline_cost = 0
    selected_histories = [()] * len(voices); selected_cost = 0
    target = Fraction(1)
    for info,positions,law in zip(infos,chosen,laws,strict=True):
        work(2)
        voice = voices.index(info['event']['voice_id'])
        local, histories[voice] = musical_cost(info, tuple(baseline[info['key']]['positions']), histories[voice])
        baseline_cost += local
        local, selected_histories[voice] = musical_cost(info, positions, selected_histories[voice])
        selected_cost += local
        if correction is not None and law != 'free':
            target *= Fraction(12, 12 + local)**2
    from dataclasses import replace
    sampled = replace(sampled, sampling_unit='semantic-sounding-pitch-tuple-path',
        total_cost=selected_cost)
    record = result_mapping(sampled)
    if correction is not None:
        # Do not present a proposal normalizer as the target partition sum.
        record['algorithm'] = 'complete-proposal-with-shape-rejection'
        from .path_sampling import MAX_MASS_BITS
        _require(max(target.numerator.bit_length(), target.denominator.bit_length()) <= MAX_MASS_BITS,
                 'SAMPLING_TARGET_MASS_LIMIT')
        record['correction'] = dict(delayed=[list(row) for row in correction.delayed],
            attempts=correction.attempts, draws=correction.draws,
            target_path_mass=dict(numerator=target.numerator, denominator=target.denominator))
    return chosen, sampled.total_cost, baseline_cost, retained_music + retained_resources + witness_states, record
