"""Finite event subsets of a separately selected structural guitar shape.

The rhythm owner supplies exact attacks, rests and releases. This owner chooses
only which already legal shape strings sound at those attacks. It never creates
a hold by extending a duration, and never converts a chart into rhythmic audio.
"""
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import json
from .path_sampling import PathSamplingResult

EVENT_ADDRESS = 'phrase-guitar-realization-v1'
GOAL_POLICY = 'phrase-guitar-realization-v2'
GOAL_ALGORITHM = 'tonal-phrase-guitar-goals-cadence-edges'
CHART_POLICY = 'guitar-harmony-chart-v4'
KIND = 'guitar_phrase_realization'
MAX_EVENTS = 16384
# Render dependency selected by this explicit chart contract. Keep its wire
# identifier portable so source authority never imports the typed/native core.
REALIZED_GUITAR_SLUR_ALGORITHM = 'source-owned-realized-guitar-smooth-slur'


@dataclass(frozen=True, slots=True)
class ChartAttack:
    event_id: str
    voice_id: str
    harmony_id: str
    phrase_start: int
    phrase_end: int
    pattern: str
    string_numbers: tuple[int, ...]
    frets: tuple[int, ...]
    sounding_midi: tuple[int, ...]
    goal_id: str | None = field(default=None, metadata={'omit_none': True})
    tonal_target: int | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class GuitarBarGoal:
    measure_index: int
    activity: str
    phrase_role: str
    section_id: str
    reference_section: str
    center_midi: int
    sounding_min: int
    sounding_max: int
    target_leaf_count: int
    selected_leaf_count: int | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class GuitarPhraseGoal:
    goal_id: str
    voice_id: str
    phrase_start: int
    phrase_end: int
    role: str
    motive_degrees: tuple[int, ...]
    motive_source: str
    transform: str
    cadence: str
    bars: tuple[GuitarBarGoal, ...]


@dataclass(frozen=True, slots=True)
class GuitarGoalLock:
    voice_id: str
    measure_index: int
    onset: Fraction
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class HistoryCorrection:
    delayed: tuple[tuple[int, ...], ...]
    attempts: tuple[int, ...]
    draws: tuple[int, ...]
    target_path_mass: Fraction


@dataclass(frozen=True, slots=True)
class GuitarGoalAllocation:
    algorithm: str
    objective: str
    structural_authority: str
    graph_scope: str
    objective_cost: int
    baseline_objective_cost: int
    checked_transitions: int
    retained_states: int
    work_semantics: str
    locks: tuple[GuitarGoalLock, ...]
    sampling: PathSamplingResult | None = field(default=None, metadata={'omit_none': True})
    correction: HistoryCorrection | None = field(default=None, metadata={'omit_none': True})


def selected(value):
    return ((value or {}).get('policy_id') == CHART_POLICY
        and (value or {}).get('kind') == KIND
        and (value or {}).get('event_realization') == GOAL_POLICY)


def selected_goal(value):
    return selected(value) and value['event_realization'] == GOAL_POLICY


def q(value):
    return value if isinstance(value, Fraction) else Fraction(value['numerator'], value['denominator'])


def key(event):
    return event['voice_id'], event['measure_index'], q(event['onset'])


def _address(seed, *parts):
    # Source IDs and display requests deliberately do not occur in this address.
    wire = json.dumps([EVENT_ADDRESS, seed, *parts], separators=(',', ':'), ensure_ascii=True)
    return int.from_bytes(sha256(wire.encode('ascii')).digest()[:8], 'big')


def _shape(row):
    return row if isinstance(row, dict) else asdict(row)


def _positions(row):
    # Structural rows are frozen Voicings. Reading their two fields avoids
    # recursively copying every unrelated receipt field on each graph edge.
    if not isinstance(row, dict):
        return tuple(sorted((p, i + 1, row.string_frets[i])
            for i, p in enumerate(row.sounding_midi) if p is not None))
    return tuple(sorted((p, i + 1, row['string_frets'][i])
        for i, p in enumerate(row['sounding_midi']) if p is not None))


def _phrase(source, event):
    phrases = (source.get('grammar_plan') or {}).get('phrases', ())
    matches = [r for r in phrases if r['voice_id'] == event['voice_id']
        and r['start_measure'] <= event['measure_index'] <= r['end_measure']]
    if len(matches) != 1:
        raise ValueError('GUITAR_REALIZATION_PHRASE_OWNER')
    return matches[0]['start_measure'], matches[0]['end_measure']


def _harmony(source, event):
    at = q(event['onset'])
    rows = [h for h in source['harmonies'] if h['anchor']['measure_index'] == event['measure_index']
        and q(h['anchor']['onset']) <= at < q(h['anchor']['onset']) + q(h['duration'])]
    if len(rows) != 1 or at + q(event['duration']) > q(rows[0]['anchor']['onset']) + q(rows[0]['duration']):
        raise ValueError('GUITAR_REALIZATION_HARMONY_TIME')
    return rows[0]


def _finger_compatible(positions):
    frets = [None] * 6
    for _, string, fret in positions:
        if not 1 <= string <= 6 or frets[string - 1] is not None:
            return False
        frets[string - 1] = fret
    pressed = [f for f in frets if f]
    if pressed and max(pressed) - min(pressed) > 4:
        return False
    # The no-barre case in _fingerings always supplies one finger per
    # pressed course for up to four courses. Only larger sets require
    # materializing the barre alternatives to answer this existence query.
    if len(pressed) <= 4:
        return True
    from .guitar_voicing import _fingerings
    return bool(_fingerings(tuple(frets)))


def _counted(values, work):
    for value in values:
        if work is not None:work(1)
        yield value


def _memoized(memo, key, compute):
    """Private one-solve exact reuse, with a bounded number of small entries."""
    if memo is None:return compute()
    values=memo.setdefault('values',{})
    category=key[0]
    if key in values:
        counts=memo.setdefault('hits',{});counts[category]=counts.get(category,0)+1
        return values[key]
    result=compute()
    counts=memo.setdefault('computes',{});counts[category]=counts.get(category,0)+1
    if len(values)<1024:values[key]=result
    return result


_SUPPORT_LIMIT = 1024


def _sounding_subsets(domain, held, work, memo):
    """Exact support for an ordered chord domain under active string holds.

    A held string matters until release even when the next preferred shape
    would otherwise move it. Do not cache unresolved ties or any preference.
    """
    if memo is not None:
        support = memo.setdefault('held_support', {})
        key = held, domain
        if key in support:
            result, queries = support[key]
            if work is not None:
                work(len(domain))
            if queries:
                hits = memo.setdefault('hits', {})
                hits['finger'] = hits.get('finger', 0) + queries
            return result
        prior = len(memo.get('values', ()))
        misses = memo.get('computes', {}).get('finger', 0)
    occupied = {p[1] for p in held}
    result = []
    queries = 0
    for choice in _counted(domain, work):
        if occupied and any(string in occupied for _, string, _ in choice):
            continue
        queries += 1
        grip = held + choice
        if _memoized(memo, ('finger', grip), lambda: _finger_compatible(grip)):
            result.append(choice)
    result = tuple(result)
    if memo is not None and len(support) < _SUPPORT_LIMIT:
        # All skipped finger queries must really hit the immutable table.
        if len(memo.get('values', ())) - prior == memo.get('computes', {}).get('finger', 0) - misses:
            support[key] = result, queries
    return result


def _domain(positions, *, bass=False, reserved=False, leaf_count=None, _work=None, _memo=None):
    if leaf_count is not None and (type(leaf_count) is not int or not 1 <= leaf_count <= 6):
        raise ValueError('GUITAR_REALIZATION_FINITE_DOMAIN_CARDINALITY')
    if leaf_count is not None and not bass:
        from math import comb
        from .guitar_voicing import PROCEDURAL_TUPLE_LIMIT
        if comb(len(positions), leaf_count) > PROCEDURAL_TUPLE_LIMIT:
            raise ValueError('GUITAR_REALIZATION_FINITE_DOMAIN_WORK_BUDGET_EXHAUSTED')
    if _memo is not None:
        def compute():
            count=0
            def checked(amount):
                nonlocal count
                count+=amount
            value=_domain(positions,bass=bass,reserved=reserved,leaf_count=leaf_count,_work=checked)
            return value,count
        result,count=_memoized(_memo,('domain',positions,bass,reserved,leaf_count),compute)
        if _work is not None:_work(count)
        return result
    if bass:
        if _work is not None:_work(1)
        return ((min(positions),),) if leaf_count in (None, 1) else ()
    # A structural shape may double the same pitch on different strings. The
    # one chord carrier has one leaf per written pitch, so reserve every pitch
    # while selecting its legal string occurrence before materialization.
    pitches = {p for p, _, _ in positions}
    counts = range(1, len(positions) + 1) if leaf_count is None else (leaf_count,)
    candidates = (c for count in counts
        for c in _counted(combinations(positions, count),_work)
        if len({p for p, _, _ in c}) == len(c) and _finger_compatible(c)
            and (not reserved or {p for p, _, _ in c} == pitches))
    if leaf_count is None:
        return tuple(candidates)
    # Exact-count event domains may span several positions per string. Keep
    # the existing finite domain storage bound and reject, never truncate.
    from .guitar_voicing import PROCEDURAL_DOMAIN_LIMIT
    result = []
    for candidate in candidates:
        if len(result) >= PROCEDURAL_DOMAIN_LIMIT:
            raise ValueError('GUITAR_REALIZATION_FINITE_DOMAIN_BUDGET_EXHAUSTED')
        result.append(candidate)
    return tuple(result)


def _preferred(pattern, positions, index):
    if pattern == 'block':
        return positions
    if pattern == 'arpeggio':
        return (positions[index % len(positions)],)
    if pattern == 'alternating_bass':
        return (positions[0],) if index % 2 == 0 else positions[1: min(4, len(positions))] or positions
    count = min(2 + index % 2, len(positions))
    shift = index % (len(positions) - count + 1)
    return positions[shift:shift + count]


def plan(source, selection, structural, *, surface=None, _work=None, _memo=None):
    if not selected(selection):
        raise ValueError('INVALID_GUITAR_REALIZATION')
    from .guitar_goals import goal_plan
    return goal_plan(source, selection, structural, surface=surface)[0]


def _cadence_edges(rows, harmony_for, contexts, theory):
    """Keep each voice's first and last sounded event in each destination.

    Both callers provide the same chronological, rest-free allocation. A
    cadence inside a bar must not consume the whole bar or its other harmony.
    """
    destinations = {c['to_harmony'] for c in theory.get('cadences', ())}
    ids = {h['harmony_id'] for h in contexts.values() if h.get('harmony_ref') in destinations}
    if not ids:
        return set()
    ends = {}
    for event in rows:
        harmony_id = harmony_for(event)['harmony_id']
        if harmony_id in ids:
            k = key(event)
            ends.setdefault((k[0], harmony_id), [k, k])[1] = k
    return {k for pair in ends.values() for k in pair}


def _feasibility_clock(source):
    """Shape-independent attack order and overlap indices for one frozen solve."""
    from bisect import bisect_left, bisect_right
    from math import lcm
    if len(source['events']) > MAX_EVENTS:
        raise ValueError('GUITAR_REALIZATION_EVENT_BOUND')
    bass = {v['voice_id'] for v in source['voices'] if v['role'] == 'bass'}
    starts = {}; cursor = Fraction(0)
    for m in source['measures']:
        starts[m['number']] = cursor; cursor += q(m['duration'])
    rows = sorted((e for e in source['events'] if e['kind'] not in ('rest', 'mrest')),
        key=lambda e: (starts[e['measure_index']] + q(e['onset']), e['voice_id'] not in bass, e['voice_id']))
    keys = {id(e): key(e) for e in rows}
    by_key = {keys[id(e)]: e for e in rows}
    if len(by_key) != len(rows):
        raise ValueError('GUITAR_REALIZATION_DUPLICATE_ATTACK')
    # The local integer grid is exact, not rounded metrical time. In particular
    # tie/release comparisons retain the original half-open interval semantics.
    # It never becomes a source duration or an input to the musical RNG.
    intervals = {id(e): (starts[e['measure_index']] + keys[id(e)][2],
        starts[e['measure_index']] + keys[id(e)][2] + q(e['duration'])) for e in rows}
    grid = lcm(*(t.denominator for pair in intervals.values() for t in pair))
    intervals = {i: tuple(t.numerator * (grid // t.denominator) for t in pair)
        for i, pair in intervals.items()}
    low = [intervals[id(e)] for e in rows if e['voice_id'] in bass]
    begin = [a for a, _ in low]
    end = [b for _, b in low]
    overlaps = {}
    # With nondecreasing releases the intersecting bass holds are a single
    # range. For a nested input use the exact predicate in the caller.
    if low and all(a <= b for a,b in zip(end,end[1:])):
        for e in rows:
            if e['voice_id'] not in bass:
                at, until = intervals[id(e)]
                overlaps[id(e)] = range(bisect_right(end, at), bisect_left(begin, until))
    durations = {m['number']: q(m['duration']) for m in source['measures']}
    predecessors = {}
    declarations = ((source.get('grammar_plan') or {}).get('policy') or {}).get('state_context') or {}
    for tie in declarations.get('ties', ()):
        if tie.get('leaf_selection'):
            continue
        voice, bar = tie['voice_id'], tie['from_measure']
        predecessors[voice, bar] = [e for e in rows if e['voice_id'] == voice
            and e['measure_index'] == bar and keys[id(e)][2] + q(e['duration']) == durations[bar]]
    return rows, keys, by_key, intervals, overlaps, predecessors


def _choose_subset(legal, preferred, address, seed, k):
    # Position tuples are canonical sorted subsets with unique string
    # numbers. The preferred tuple is the unique distance-zero optimum.
    if len(legal) == 1:
        return legal[0]
    if preferred in legal:
        return preferred
    wanted = set(preferred)
    best = None
    nearest = []
    for candidate in legal:
        distance = len(set(candidate) ^ wanted)
        if best is None or distance < best:
            best = distance
            nearest = [candidate]
        elif distance == best:
            nearest.append(candidate)
    if len(nearest) == 1:
        return nearest[0]
    return min(nearest, key=lambda d: (address(seed, 'attack', k[0], k[1],
        k[2].numerator, k[2].denominator, d), d))


def structural_feasibility_plan(source, selection, structural, *, surface=None, _work=None,
        _memo=None, _clock=None):
    """Plan before events; readers recompute from rhythm and source authority.

    Input event rows contain time/kind/voice only; pitches and stored receipts
    are not inspected. Prepared windows reserve the full distinct pitch set.
    Ordinary ties use a finite adjacent-domain constraint before materialization.
    """
    from functools import lru_cache
    if not selected(selection):
        raise ValueError('GUITAR_REALIZATION_SELECTION')
    parts = source['parts']; voices = source['voices']
    if (len(parts) != 1 or parts[0]['instrument_id'] != 'guitar' or not 1 <= len(voices) <= 2
            or any(v['part_id'] != parts[0]['part_id'] for v in voices)):
        raise ValueError('GUITAR_REALIZATION_SINGLE_PART_ONE_OR_TWO_VOICES')
    bass = [v['voice_id'] for v in voices if v['role'] == 'bass']
    if len(voices) == 2 and len(bass) != 1:
        raise ValueError('GUITAR_REALIZATION_TWO_VOICE_BASS_OWNER')
    surface = surface or {}
    rows, keys, by_key, intervals, overlaps, predecessors = _clock or _feasibility_clock(source)
    # A joint solve shares only complete immutable address arguments. This
    # cache has its own small bound and does not alter logical graph accounting.
    if _memo is not None:
        address = _memo.get('address_cache')
        if address is None:
            address = _memo['address_cache'] = lru_cache(maxsize=2048)(_address)
    else:
        address = lru_cache(maxsize=2048)(_address)
    domains = {}; info = {}; ordinals = {}
    def harmony_for(event):
        return _memoized(_memo,('harmony',keys[id(event)]),lambda:_harmony(source,event))
    # Binding-local only. A later structural candidate can change the
    # lowest string even with the same harmony and exactly the same clock.
    bass_holds = []
    shape_positions = {}
    for event in rows:
        if event['voice_id'] not in bass:
            continue
        h = harmony_for(event); shape = structural.get(h['harmony_id'])
        if shape is None:
            raise ValueError('GUITAR_REALIZATION_NC_SOUNDING')
        at, until = intervals[id(event)]
        hid = h['harmony_id']
        if hid not in shape_positions:
            shape_positions[hid] = _positions(shape)
        bass_holds.append((at, until, min(shape_positions[hid])))
    cadence_keys = set()
    variation = source.get('score_variation') or {}
    if variation.get('theory') and source.get('structured_harmony'):
        from .tonal_grammar import harmonic_context
        contexts = _memoized(_memo,('harmonic_context',),lambda:harmonic_context(
            variation['theory'],source['harmonies'],source['structured_harmony']['policy'],selection=variation))
        # This witness already fixes every bass position to the shape's low
        # string. Only upper voices need a full-shape reservation here.
        upper = (e for e in rows if e['voice_id'] not in bass)
        cadence_keys = _cadence_edges(upper, harmony_for, contexts, variation['theory'])
    # All choices, including carry-in ties, are bounded by at most 63 subsets
    # of one six-string structural shape, never a new voicing search.
    for e in rows:
        if _work is not None:_work(1)
        k = keys[id(e)]; h = harmony_for(e); shape = structural.get(h['harmony_id'])
        reserved = surface.get(k)
        if reserved is not None:
            shape = reserved['shape']
        if shape is None:
            raise ValueError('GUITAR_REALIZATION_NC_SOUNDING')
        if reserved is not None:
            positions = _positions(shape)
        else:
            hid = h['harmony_id']
            if hid not in shape_positions:
                shape_positions[hid] = _positions(shape)
            positions = shape_positions[hid]
        if e['voice_id'] not in bass and bass_holds:
            at, until = intervals[id(e)]
            reserved_strings = ({bass_holds[j][2][1] for j in overlaps[id(e)]}
                if id(e) in overlaps else {p[1] for a, b, p in bass_holds if a < until and at < b})
            if reserved is not None and reserved['string_number'] in reserved_strings:
                raise ValueError('GUITAR_REALIZATION_PREPARED_STRING_CONFLICT')
            positions = tuple(p for p in positions if p[1] not in reserved_strings)
        if not positions:
            raise ValueError('GUITAR_REALIZATION_EMPTY_SHAPE')
        a,b = _memoized(_memo,('phrase',k),lambda:_phrase(source,e));phrase=(e['voice_id'],a,b)
        index = ordinals.get(phrase, 0); ordinals[phrase] = index + 1
        pattern = ('arpeggio', 'partial_chord', 'alternating_bass', 'block')[
            address(source['seed'], 'phrase', e['voice_id'], a, b) % 4]
        if e['voice_id'] in bass:
            pattern = 'independent_bass'
        if reserved is not None:
            pattern = 'prepared_' + reserved['role']
        domain = _domain(positions, bass=e['voice_id'] in bass,
            reserved=reserved is not None or k in cadence_keys,_work=_work,_memo=_memo)
        if reserved is not None:
            domain = tuple(d for d in domain if any(s == reserved['string_number'] for _,s,_ in d))
        # A structural slash/root remains present on the first attack of an
        # interval in a single-voice realization; later attacks may arpeggiate.
        if len(voices) == 1 and q(e['onset']) == q(h['anchor']['onset']):
            domain = tuple(d for d in domain if positions[0] in d)
        if not domain:
            raise ValueError('GUITAR_REALIZATION_FINITE_DOMAIN_EMPTY')
        domains[k] = domain; info[k] = (h, a, b, pattern, index, positions)
    context = ((source.get('grammar_plan') or {}).get('policy') or {}).get('state_context') or {}
    ties = {}
    for declaration in context.get('ties', ()):
        if declaration.get('leaf_selection'):
            # The existing prepared surface owner binds this exact held leaf.
            continue
        voice = declaration['voice_id']; bar = declaration['from_measure']
        previous = predecessors[voice, bar]
        target = by_key.get((voice, bar + 1, Fraction(0)))
        if len(previous) != 1 or target is None:
            raise ValueError('GUITAR_REALIZATION_TIE_ADJACENT_ATTACK')
        a, b = key(previous[0]), key(target); leaf = declaration['leaf_index']
        pairs = tuple((da, db) for da in domains[a] for db in _counted(domains[b],_work)
            if len(da) > leaf and da[leaf] in db)
        if not pairs:
            raise ValueError('GUITAR_REALIZATION_TIE_FINITE_DOMAIN_EMPTY:' + json.dumps(
                dict(voice_id=voice,from_measure=bar,leaf_index=leaf,
                    previous_positions=info[a][-1],target_positions=info[b][-1],
                    previous_domains=len(domains[a]),target_domains=len(domains[b])),sort_keys=True))
        domains[a] = tuple(d for d in domains[a] if any(p[0] == d for p in pairs))
        ties[a] = (b, leaf)
    selected_rows = {}; occupied = {}; pending = {}
    for e in rows:
        k = keys[id(e)]; now, end = intervals[id(e)]
        occupied = {s: row for s, row in occupied.items() if row[0] > now}
        domain = pending.get(k, domains[k])
        held = tuple(p for _, p in occupied.values())
        legal = _sounding_subsets(domain, held, _work, _memo)
        if k in ties:
            target, leaf = ties[k]
            legal = tuple(d for d in legal if any(d[leaf] in other for other in domains[target]))
        if not legal:
            raise ValueError('GUITAR_REALIZATION_SUSTAIN_STRING_DOMAIN_EMPTY')
        h, a, b, pattern, index, positions = info[k]
        preferred = _preferred(pattern, positions, index)
        chosen = _choose_subset(legal, preferred, address, source['seed'], k)
        if k in ties:
            target, leaf = ties[k]
            pending[target] = tuple(d for d in domains[target] if chosen[leaf] in d)
        for position in chosen:
            occupied[position[1]] = (end, position)
        selected_rows[k] = dict(harmony_id=h['harmony_id'], phrase_start=a, phrase_end=b,
            pattern=pattern, positions=chosen)
    return selected_rows


def rows_for_chart(source, selection, structural, *, surface=None, include_goals=False):
    """Project the exact same calculation into attacks and their goal receipt."""
    if not selected(selection):
        raise ValueError('INVALID_GUITAR_REALIZATION')
    from .guitar_goals import goal_plan
    planned, goals, allocation = goal_plan(source, selection, structural, surface=surface)
    rows = []
    for event in source['events']:
        if event['kind'] in ('rest', 'mrest'):
            continue
        attack = planned[key(event)]
        positions = attack['positions']
        rows.append(dict(event_id=event['event_id'], voice_id=event['voice_id'],
            harmony_id=attack['harmony_id'], phrase_start=attack['phrase_start'],
            phrase_end=attack['phrase_end'], pattern=attack['pattern'],
            string_numbers=[s for _, s, _ in positions], frets=[f for _, _, f in positions],
            sounding_midi=[p for p, _, _ in positions], goal_id=attack['goal_id'],
            tonal_target=attack['tonal_target']))
    return (rows, goals, allocation) if include_goals else rows


def assignments(source, chart):
    """Compare actual notes with independently reconstructed chart attacks."""
    from .harmonics import mapping_offset
    # Structural frets bind the physical base; the harmonic owner separately
    # retains the conventional sounding pitch and touch reference.
    base = lambda note: note['sounding_midi'] - mapping_offset(source, note['note_id'])
    rows = {r['event_id']: r for r in chart['event_realizations']}; result = []
    part = source['parts'][0]
    for event in source['events']:
        if event['kind'] in ('rest', 'mrest'):
            if event['notes'] or event['event_id'] in rows:
                raise ValueError('GUITAR_REALIZATION_REST_BINDING')
            continue
        row = rows.get(event['event_id'])
        notes = sorted(event['notes'], key=lambda n: (base(n), n['note_id']))
        written = [(n['written_pitch']['step'],n['written_pitch']['octave']) for n in notes if 'written_pitch' in n]
        if len(set(written)) != len(written):
            raise ValueError('GUITAR_REALIZATION_AMBIGUOUS_CHORD_UNISON:' + json.dumps(
                dict(event_id=event['event_id'],notes=notes,realization=row),sort_keys=True))
        if (row is None or row['voice_id'] != event['voice_id']
                or [base(n) for n in notes] != row['sounding_midi']
                or event['kind'] != ('chord' if len(notes) > 1 else 'note')):
            raise ValueError('GUITAR_REALIZATION_ACTUAL_EVENT_BINDING:' + json.dumps(
                dict(event_id=event['event_id'],voice_id=event['voice_id'],kind=event['kind'],
                    actual=[n['sounding_midi'] for n in notes],actual_base=[base(n) for n in notes],expected=row),sort_keys=True))
        positions = {n['note_id']: (s, f) for n, s, f in
            zip(notes, row['string_numbers'], row['frets'], strict=True)}
        for note in event['notes']:
            s, f = positions[note['note_id']]
            result.append(dict(note_id=note['note_id'], event_id=event['event_id'],
                part_id=part['part_id'], string_number=s, fret=f))
    if set(rows) != {e['event_id'] for e in source['events'] if e['kind'] not in ('rest', 'mrest')}:
        raise ValueError('GUITAR_REALIZATION_COMPLETE_ATTACK_COVERAGE')
    return result


def part_indices(music, voices):
    """Bind actual guitar voices to their one part; legacy order stays exact."""
    if selected(music.get('tablature', {}).get('harmony_chart')):
        parts = music.get('instrumentation', {}).get('parts', [])
        if len(parts)!=1 or parts[0]['instrument_id']!='guitar' or len(voices) not in (1,2):
            raise ValueError('GUITAR_REALIZATION_VOICE_PART_BINDING')
        return (0,)*len(voices)
    return tuple(range(len(voices)))
