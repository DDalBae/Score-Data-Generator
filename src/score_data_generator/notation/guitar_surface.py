"""Explicit prepared suspension on a structural guitar chord chart.

The harmony and diagram remain structural. Only a reserved three-attack window
uses a preparation, a delayed third, and its stepwise resolution. All choices
are finite before Event creation; this is not the monophonic T1 optimum.
"""
from dataclasses import asdict
from fractions import Fraction

POLICY = 'prepared-suspension-surface-v1'
LEAF_POLICY = 'prepared-suspension-leaf-v1'
JOINT_POLICY = 'prepared-window-joint-v1'
JOINT_OBJECTIVE = 'fixed-exterior-structural-movement-plus-prepared-excursions-v1'


def selected(chart):
    return (chart or {}).get('surface_realization') == POLICY


def joint_selected(chart):
    return (chart or {}).get('joint_selection') == JOINT_POLICY


def q(value):
    return value if isinstance(value, Fraction) else Fraction(value['numerator'], value['denominator'])


def key(row):
    return row['voice_id'], row['measure_index'], q(row['onset'])


def _spelling(midi, harmony):
    from .tonal_grammar import tone_map
    from .voicing import pitch
    rows = [pitch('cdefgab'[step], octave, alter)
        for step, alter in tone_map(harmony) for octave in range(1, 9)
        if pitch('cdefgab'[step], octave, alter)[0] == midi]
    if len(rows) != 1:
        raise ValueError('GUITAR_SURFACE_EXACT_CHORD_SPELLING')
    return rows[0]


def delayed_shapes(resolution, setup, held, arrival, string_number, harmony, limits):
    """Delay one unique third; every other leaf keeps exact recipe membership.

    This reuses the complete structural shape and common finite finger model.
    No synthetic Harmony is created and no recipe is changed to a sus chord.
    """
    from .guitar_voicing import Voicing, _fingerings, _pc, validate_setup
    from .tonal_grammar import tone_map
    validate_setup(setup)
    i = string_number - 1
    if (resolution.sounding_midi[i] != arrival[0] or held[1] - arrival[1] != 1
            or not 1 <= held[0] - arrival[0] <= 2):
        return ()
    tones = tone_map(harmony)
    if tones.get((arrival[1] % 7, arrival[2])) != 3 or (held[1] % 7, held[2]) in tones:
        return ()
    third_pc = arrival[0] % 12
    if sum(p is not None and p % 12 == third_pc for p in resolution.sounding_midi) != 1:
        return ()
    frets = list(resolution.string_frets)
    frets[i] = held[0] - setup['open_midi'][i] - setup['capo_fret']
    if not 0 <= frets[i] <= setup['max_fret']:
        return ()
    pitches = tuple(None if f is None else setup['open_midi'][j] + setup['capo_fret'] + f
        for j, f in enumerate(frets))
    sounding = [p for p in pitches if p is not None]
    positive = [f for f in frets if f]
    bass = _pc(harmony.get('bass_step') or harmony['root_step'],
        harmony.get('bass_alter', 0) if harmony.get('bass_step') else harmony['root_alter'])
    if (min(sounding) % 12 != bass or any(not limits[0] <= p <= limits[1] for p in sounding)
            or positive and max(positive) - min(positive) > 4):
        return ()
    # All unmodified leaves were fully checked by the structural candidate owner.
    # The new leaf is exactly the reserved suspension, never a general nonmember.
    return tuple(Voicing(tuple(frets), pitches, fingers, barres,
        max(1, min(positive, default=1)), resolution.prototype, resolution.shift)
        for fingers, barres in _fingerings(tuple(frets)))


def _triplet_options(rows, domains, setup, checked):
    """Yield the invariant geometric candidates in the original finite order."""
    from .tonal_grammar import nonchord_domain, melody_edge
    a, b, c = rows
    held_domain = nonchord_domain(b, 'suspension', c)
    # A held pitch occurs on exactly one course in the preparation.
    # Index only that course's possible resolutions. Keep the order of
    # preparation, resolution, spelling and fingering (including duplicates).
    eligible = []
    incoming = {}
    for preparation in domains[0]:
        checked()
        keys = []
        for held in held_domain:
            if preparation.sounding_midi.count(held[0]) != 1:
                continue
            number = preparation.sounding_midi.index(held[0]) + 1
            if _spelling(held[0], a['harmony']) != held or melody_edge(held, held, a, b) is None:
                continue
            key = (held, number)
            keys.append(key)
            if key not in incoming:
                incoming[key] = []
        eligible.append((preparation, keys))

    # Spelling and fingering do not depend on the other preparation notes.
    # Do not coalesce distinct structural bindings or their reserved bass.
    if not incoming:
        return
    for index, resolution in enumerate(domains[1]):
        checked()
        for (held, number), matches in incoming.items():
            resolved_midi = resolution.sounding_midi[number - 1]
            if resolved_midi is None or held[0] - resolved_midi not in (1, 2):
                continue
            checked()
            arrival = _spelling(resolved_midi, c['harmony'])
            if melody_edge(held, arrival, b, c, held) is None:
                continue
            for delayed in delayed_shapes(resolution, setup, held, arrival, number,
                    b['harmony'], (b['low'], b['high'])):
                checked()
                matches.append((index, delayed, resolution, held, arrival, number))
    for preparation, keys in eligible:
        ordered = (match for key in keys for match in incoming[key])
        for _, delayed, resolution, held, arrival, number in sorted(ordered, key=lambda item: item[0]):
            checked()
            if delayed.string_frets[number - 1] == preparation.string_frets[number - 1]:
                yield preparation, delayed, resolution, held, arrival, number


_PREPARED_BINDINGS = 64
_LOCAL_ROWS = 4096


def _inner_paths(options, rows, _memo):
    """Exact bass feasibility and internal motion, before either outside edge."""
    from .guitar_realization import _finger_compatible, _memoized
    from .guitar_voicing import movement
    use_bass = any('reserved_positions' in r for r in rows)
    for preparation,delayed,resolution,held,arrival,number in options:
        if use_bass:
            compatible=True
            for r,v in zip(rows,(preparation,delayed,resolution),strict=True):
                reserved=r.get('reserved_positions',())
                occupied={position[1] for position in reserved}
                upper=tuple((m,i+1,v.string_frets[i]) for i,m in enumerate(v.sounding_midi)
                    if m is not None and i+1 not in occupied)
                # A triplet must clear the sounding bass as well as its course.
                # Otherwise the later held-string graph loses its locked edge.
                if number in occupied or not upper or any(
                        pitch > min(n[0] for n in upper) for pitch, _, _ in reserved):
                    compatible = False
                    break
                if not all(_memoized(_memo,
                        ('finger',held+upper),lambda p=held+upper:_finger_compatible(p))
                        for held in (tuple((p,) for p in reserved) or ((),))):
                    compatible=False;break
            if not compatible:continue
        inner = movement(preparation, delayed) + movement(delayed, resolution)
        shapes = preparation, delayed, resolution
        identity = repr(tuple((v.string_frets, v.finger_numbers, v.barres) for v in shapes))
        yield (inner, identity, held, arrival, number), shapes


def _bound_inner_paths(retained, rows, memo):
    # The immutable retained enumeration owns the setup, spelling and
    # strings. Only the exact bass reservations affect feasibility here.
    # A solve never stores a final answer for another exterior or request.
    options, _ = retained
    bindings = memo.setdefault('prepared_bindings', {})
    key = id(retained), tuple(row.get('reserved_positions') for row in rows)
    known = bindings.get(key)
    if known is not None and known[0] is retained:
        _, table, count = known
        if count:
            hits = memo.setdefault('hits', {})
            hits['finger'] = hits.get('finger', 0) + count
        return table
    paths = _inner_paths(options, rows, memo)
    room = _LOCAL_ROWS - memo.get('prepared_rows', 0)
    if len(bindings) >= _PREPARED_BINDINGS or len(options) > room:
        return paths
    prior = len(memo.get('values', ()))
    computed = memo.get('computes', {}).get('finger', 0)
    hits_before = memo.get('hits', {}).get('finger', 0)
    # Movement sees only exterior frets. Among rows with identical
    # preparation and arrival frets, the minimum of the complete inner
    # comparison key wins for every exterior. This is a local minimum
    # objective, never the weighted event sampler.
    reduced = {}
    for rank, shapes in paths:
        edge = shapes[0].string_frets, shapes[2].string_frets
        if edge not in reduced or rank < reduced[edge][0]:
            reduced[edge] = rank, shapes
    table = tuple(reduced.values())
    # Fold a group only if every finger result would be a cache hit on
    # replay. The bounded lookup may otherwise owe fresh computation.
    misses = memo.get('computes', {}).get('finger', 0) - computed
    if len(memo.get('values', ())) - prior == misses:
        queries = memo.get('hits', {}).get('finger', 0) - hits_before + misses
        bindings[key] = retained, table, queries
        memo['prepared_rows'] = memo.get('prepared_rows', 0) + len(table)
    return table


def choose_triplet(rows, domains, setup, ordinary, *, optional_fifth=False, edge_limit=None,
        _work=None, _options=None, _memo=None):
    """Exact finite local oracle target; no truncation, top-K, or fallback.

    A joint solve may retain invariant candidates. Logical checks still charge
    their complete enumeration on reuse; physical computations are separate.
    """
    from .guitar_voicing import movement, PROCEDURAL_GRAPH_EDGES
    best = None; checks = 0
    limit = PROCEDURAL_GRAPH_EDGES if edge_limit is None else edge_limit
    def checked():
        nonlocal checks
        checks+=1
        if _work is not None:_work(1)
        if checks>limit:raise ValueError('GUITAR_SURFACE_FINITE_EDGE_BUDGET_EXHAUSTED')
    if _options is None:
        options=_triplet_options(rows,domains,setup,checked)
    else:
        options,checks=_options
        if _work is not None:_work(checks)
        if checks>limit:raise ValueError('GUITAR_SURFACE_FINITE_EDGE_BUDGET_EXHAUSTED')
    if _options is None or _memo is None:
        paths = _inner_paths(options, rows, _memo)
    else:
        paths = _bound_inner_paths(_options, rows, _memo)
    # Encounter order breaks exact ties. Never apply the minimum for one
    # incoming/outgoing chord to a different pair.
    left, right = {}, {}
    for (inner, identity, held, arrival, number), shapes in paths:
        preparation, _, resolution = shapes
        a, b = preparation.string_frets, resolution.string_frets
        if len(left) >= 256:
            left.clear()
        if len(right) >= 256:
            right.clear()
        if a not in left:
            left[a] = movement(ordinary[0], preparation)
        if b not in right:
            right[b] = movement(resolution, ordinary[1])
        choice = inner + left[a] + right[b], identity, held, arrival, number
        if best is None or choice < best[0]:
            best = choice, shapes
    if best is None:
        raise ValueError('GUITAR_SURFACE_NO_LEGAL_PREPARED_SHAPE_PATH')
    return best[1], best[0][2], best[0][3], best[0][4], best[0][0], checks


def _prepared_context(source, selection, structural):
    """Portable pure allocation from a timed skeleton or actual source events.

    Composer passes its already prepared cells, never a second rhythm draw.
    Reader passes actual events; the same exact authorities are reconstructed.
    """
    from .guitar_chart import normalize
    from .register_plan import window_for
    from .tonal_grammar import harmonic_context, reserve_prepared_nonchords
    normalize(selection, parts=source['parts'], measure_count=len(source['measures']))
    if not selected(selection):
        raise ValueError('GUITAR_SURFACE_EXPLICIT_SELECTION_REQUIRED')
    from .guitar_realization import selected as event_selected
    bass_rows=[]
    if event_selected(selection) and len(source['voices']) == 2:
        melody = [v for v in source['voices'] if v['role'] == 'melody']
        bass = [v for v in source['voices'] if v['role'] == 'bass']
        if len(melody) != 1 or len(bass) != 1:
            raise ValueError('GUITAR_SURFACE_REALIZATION_VOICE_OWNERS')
        bass_rows=[e for e in source['events'] if e['voice_id']==bass[0]['voice_id']
            and e['kind'] not in ('rest','mrest')]
        # Exact existing prepared owner on its primary lane. The event owner
        # subsequently validates the union with every real bass sustain.
        source = {**source, 'voices': melody,
            'events': [e for e in source['events'] if e['voice_id'] == melody[0]['voice_id']]}
    if event_selected(selection):
        source={**source,'events':[e for e in source['events'] if e['kind']!='mrest']}
    variation = source.get('score_variation') or {}
    theory = variation.get('theory') or {}
    voices = source['voices']; part = source['parts'][0]
    if (len(voices) != 1 or voices[0]['role'] != 'melody'
            or not (0 if event_selected(selection) else 1) <= len(theory.get('suspensions', ())) <= 4
            or theory.get('pedals') or any(r.get('kind', 'suspension') != 'suspension'
                for r in theory['suspensions'])
            or (variation.get('policy', {}).get('sampling', {}).get('advanced_harmony') or {}).get('nonchords')):
        raise ValueError('GUITAR_SURFACE_PREPARED_SUSPENSION_SCOPE')
    if not source.get('register_plan') or not source.get('structured_harmony'):
        raise ValueError('GUITAR_SURFACE_REGISTER_HARMONY_CONTEXT_REQUIRED')
    voice = voices[0]
    context = harmonic_context(theory, source['harmonies'], source['structured_harmony']['policy'], selection=variation)
    setups = source.get('tablature', {}).get('setups', ())
    if len(setups) != 1 or setups[0].get('part_id') != part['part_id'] or voice['part_id'] != part['part_id']:
        raise ValueError('GUITAR_SURFACE_SINGLE_SIX_STRING_OWNER')
    from .guitar_voicing import validate_setup
    setup = setups[0]
    validate_setup(setup)
    starts = {}; cursor = Fraction(0)
    for measure in source['measures']:
        starts[measure['number']] = cursor; cursor += q(measure['duration'])
    bass_holds=[]
    for event in bass_rows:
        at=q(event['onset']);bar=event['measure_index']
        h=next(h for h in source['harmonies'] if h['anchor']['measure_index']==bar
            and q(h['anchor']['onset'])<=at<q(h['anchor']['onset'])+q(h['duration']))
        v=structural[h['harmony_id']]
        position=min((p,i+1,v.string_frets[i]) for i,p in enumerate(v.sounding_midi) if p is not None)
        start=starts[bar]+at
        bass_holds.append((start,start+q(event['duration']),position))
    rows = []
    for event in sorted(source['events'], key=lambda e: (e['measure_index'], q(e['onset']))):
        if event['kind'] == 'rest':
            continue
        if event['voice_id'] != voice['voice_id']:
            raise ValueError('GUITAR_SURFACE_ATTACK_OWNER')
        at = q(event['onset']); bar = event['measure_index']
        h = next((h for h in source['harmonies'] if h['anchor']['measure_index'] == bar
            and q(h['anchor']['onset']) <= at < q(h['anchor']['onset']) + q(h['duration'])), None)
        if h is None or at + q(event['duration']) > q(h['anchor']['onset']) + q(h['duration']):
            raise ValueError('GUITAR_SURFACE_HARMONY_TIME')
        window = window_for(source['register_plan'], voice['voice_id'], bar)
        state = max((s for s in source['state_timeline'] if s['staff_id'] == voice['semantic_staff_id']
            and (s['measure_index'], q(s['onset'])) <= (bar, at)),
            key=lambda s: (s['measure_index'], q(s['onset'])))
        rows.append(dict(key=key(event), onset=at, duration=q(event['duration']),
            time=starts[bar]+at, state=state, harmony=context[h['harmony_id']],
            low=window['sounding_min'], high=window['sounding_max'],
            center=window['center_midi']+part['transposition_semitones'], target=0,
            **({'reserved_positions':tuple(sorted({p for a,b,p in bass_holds
                if a<starts[bar]+at+q(event['duration']) and starts[bar]+at<b}))} if bass_holds else {})))
    reserve_prepared_nonchords(rows, variation, voice['voice_id'])
    context_ties = source['grammar_plan']['policy']['state_context']['ties']
    required_ties = {(d['voice_id'], d['from_measure']) for d in theory['suspensions']}
    if ({(r['voice_id'], r['from_measure']) for r in context_ties} != required_ties
            or any(r.get('leaf_selection') != LEAF_POLICY or 'leaf_index' in r for r in context_ties)):
        raise ValueError('GUITAR_SURFACE_EXPLICIT_TIE_AUTHORITY_CONFLICT')
    return source,voice,setup,rows


def _prepared_windows(rows, setup, selection):
    from .guitar_voicing import candidates, PROCEDURAL_POLICY, PROCEDURAL_GRAPH_STATES
    used=set();states=0
    for index, row in enumerate(rows):
        if row.get('nonchord') != 'suspension':
            continue
        indices = set(range(index-1, index+2))
        if used & indices:
            raise ValueError('GUITAR_SURFACE_OVERLAPPING_WINDOWS')
        used |= indices
        triple = rows[index-1:index+2]; a, b, c = triple
        if (a['key'][1]+1 != b['key'][1] or b['key'][1] != c['key'][1]
                or b['onset'] != 0):
            raise ValueError('GUITAR_SURFACE_ADJACENT_BAR_BOUNDARY')
        domains = [candidates(r['harmony'], setup, optional_fifth=selection['optional_fifth'],
            sounding_range=(r['low'], r['high']), algorithm=PROCEDURAL_POLICY) for r in (a, c)]
        from .guitar_chart import rhythm_selected
        if rhythm_selected(selection):
            from .guitar_voicing import printed_chord_domain
            domains = [printed_chord_domain(domain) for domain in domains]
        states += sum(len(d) for d in domains)
        if states > PROCEDURAL_GRAPH_STATES:
            raise ValueError('GUITAR_SURFACE_FINITE_STATE_BUDGET_EXHAUSTED')
        yield dict(index=index,triple=triple,domains=domains,
            before=rows[index-2]['harmony']['harmony_id'] if index>=2 else None,
            after=rows[index+2]['harmony']['harmony_id'] if index+2<len(rows) else None)


def allocate(source, selection, structural, *, _window_keys=None, _work=None,
        _prepared=None, _memo=None):
    """Reconstruct prepared shapes using the one selected structural authority."""
    from .guitar_voicing import PROCEDURAL_GRAPH_EDGES
    if _prepared is None:
        local,voice,setup,rows=_prepared_context(source,selection,structural)
        windows=_prepared_windows(rows,setup,selection)
    else:
        local,voice,setup,windows=_prepared
    allocated={};witnesses=[];total_checks=0
    for window in windows:
        triple=window['triple'];a,b,c=triple
        if _window_keys is not None and a['key'] not in _window_keys:
            continue
        before=structural[window['before']] if window['before'] is not None else None
        after=structural[window['after']] if window['after'] is not None else None
        domains=window['domains']
        shapes, held, arrival, number, cost, checks = choose_triplet(triple, domains, setup, (before, after),
            optional_fifth=selection['optional_fifth'], edge_limit=PROCEDURAL_GRAPH_EDGES-total_checks,
            _work=_work,_options=window.get('options'),_memo=_memo)
        total_checks += checks
        for r, shape, role in zip(triple, shapes, ('preparation', 'suspension', 'resolution'), strict=True):
            pitches = tuple(held if role == 'suspension' and midi == held[0] else _spelling(midi, r['harmony'])
                for midi in sorted(p for p in shape.sounding_midi if p is not None))
            allocated[r['key']] = dict(shape=shape, pitches=pitches, role=role,
                from_harmony_id=a['harmony']['harmony_id'], to_harmony_id=b['harmony']['harmony_id'],
                held=held, arrival=arrival, string_number=number)
        witnesses.append(dict(voice_id=voice['voice_id'], from_measure=a['key'][1],
            keys=tuple(r['key'] for r in triple), held=held, arrival=arrival, string_number=number,
            local_movement_cost=cost, candidate_checks=checks))
    expected=len(local['score_variation']['theory']['suspensions']) if _window_keys is None else len(_window_keys)
    if len(witnesses) != expected:
        raise ValueError('GUITAR_SURFACE_REQUIRED_WINDOW_COUNT')
    return allocated, witnesses


def _joint_components(windows, harmony_indices, bass_intervals):
    """Merge shared shapes and time dependencies before making any choice.

    Adjacent intervals also share a movement boundary. Treating them as separate
    optimizations would let a later choice invalidate an earlier fixed exterior.
    """
    intervals=[]
    for window in windows:
        ids={r['harmony']['harmony_id'] for r in window['triple']}
        ids.update(h for h in (window['before'],window['after']) if h is not None)
        for row in window['triple']:
            start=row['time'];end=start+row['duration']
            ids.update(h for a,b,h in bass_intervals if a<end and start<b)
        indices=[harmony_indices[h] for h in ids]
        intervals.append((min(indices),max(indices),{window['triple'][0]['key']}))
    result=[]
    for lo,hi,keys in sorted(intervals,key=lambda item:(item[0],item[1])):
        if result and lo<=result[-1][1]+1:
            old_lo,old_hi,old_keys=result[-1]
            result[-1]=(old_lo,max(old_hi,hi),old_keys|keys)
        else:
            result.append((lo,hi,keys))
    return tuple(result)


def _structural_cost(path):
    from .guitar_voicing import movement
    return (sum(f or 0 for f in path[0].string_frets) if path and path[0] else 0)+sum(
        movement(a,b) for a,b in zip(path,path[1:]))


def _component_cost(path, lo, hi, witnesses):
    """Local objective, not the old whole-score optimum.

    Count structural transitions including both fixed exterior boundaries, plus
    each prepared excursion relative to its structural neighboring attacks.
    These are two declared preference terms, not a performed-note travel metric.
    """
    from .guitar_voicing import movement
    cost=sum(movement(path[i],path[i+1])
        for i in range(max(0,lo-1),min(len(path)-1,hi+1)))
    if lo==0 and path[0] is not None:
        cost+=sum(f or 0 for f in path[0].string_frets)
    return cost+sum(w['local_movement_cost'] for w in witnesses)


def _shape_identity(shape):
    return None if shape is None else (shape.string_frets,shape.finger_numbers,shape.barres)


def _joint_prepared_windows(windows,setup,checked):
    """Reuse invariant candidates, not a claimed validation of a bass binding."""
    result=[]
    for window in windows:
        count=0;options=[];retain=True
        def visit():
            nonlocal count
            count+=1;checked()
            from .guitar_voicing import PROCEDURAL_GRAPH_EDGES
            if count>PROCEDURAL_GRAPH_EDGES:
                raise ValueError('GUITAR_SURFACE_FINITE_EDGE_BUDGET_EXHAUSTED')
        for row in _triplet_options(window['triple'],window['domains'],setup,visit):
            if len(options)<32768 and retain:options.append(row)
            else:
                # A finite cache capacity is not a truncated musical domain.
                # Fall back to the exact lazy enumeration if it will not fit.
                options=[];retain=False
        result.append({**window,**({'options':(tuple(options),count)} if retain else {})})
    return tuple(result)


def _joint_bass_owners(windows, bass_intervals):
    """Freeze time dependencies only. Pitches and strings vary by binding."""
    return {row['key']: frozenset(h for a,b,h in bass_intervals
        if a < row['time'] + row['duration'] and row['time'] < b)
        for window in windows for row in window['triple']}


def _bind_joint_windows(windows, owners, structural):
    positions = {h: min((p, i+1, v.string_frets[i]) for i,p in enumerate(v.sounding_midi)
        if p is not None) for h in set().union(*owners.values()) for v in (structural[h],)}
    return tuple({**window, 'triple': tuple({**row, 'reserved_positions':
        tuple(sorted({positions[h] for h in owners[row['key']]}))}
        for row in window['triple'])} for window in windows)


def _joint_json(value):
    """Exact portable calculation input; no typed-core or execution imports."""
    if isinstance(value,Fraction):
        return dict(numerator=value.numerator,denominator=value.denominator)
    if type(value) in (tuple,list):return [_joint_json(v) for v in value]
    if type(value) is dict:
        if any(type(k) is not str for k in value):
            raise ValueError('GUITAR_JOINT_CALCULATION_JSON_KEY')
        return {k:_joint_json(v) for k,v in value.items()}
    if value is None or type(value) in (str,bool,int,float):return value
    raise ValueError('GUITAR_JOINT_CALCULATION_JSON_TYPE')


def _joint_problem_source(source):
    """The timed skeleton read by prepared allocation and v1 feasibility.

    Finished pitches/IDs/receipts are outputs, independently checked by the
    caller. Both solvers run on this projection, not on an unbound full source.
    Keep complete harmonic/state/register/variation inputs: pruning their
    internals would require a separate dependency proof.
    """
    result = {k: source[k] for k in ('seed', 'parts', 'voices', 'measures',
        'state_timeline', 'harmonies', 'score_variation', 'register_plan') if k in source}
    if 'events' in source:
        result['events'] = [{k: ('note' if k == 'kind' and value not in ('rest', 'mrest') else value)
            for k, value in event.items() if k in ('voice_id', 'measure_index', 'onset', 'duration', 'kind')}
            for event in source['events']]
    for field, keys in (('grammar_plan', ('policy', 'phrases')),
            ('structured_harmony', ('policy',)), ('tablature', ('setups',))):
        if field in source:
            value = source[field]
            result[field] = {k: value[k] for k in keys if k in value} if isinstance(value, dict) else value
    return _joint_json(result)


def joint_structural_path(source, selection, base_path, base_cost):
    """Reuse a pure exact calculation only inside the caller's current operation.

    The actual timed problem, selection, proposal and bounds are bound. Stored
    claims are not inputs to this calculation or validation authority. Callers still
    compare the reconstructed chart and actual note/string/tie assignments.
    Public readers establish fresh operation scopes independently of producers.
    """
    from .guitar_voicing import (Voicing,PROCEDURAL_GRAPH_STATES,PROCEDURAL_GRAPH_EDGES,
        PROCEDURAL_DOMAIN_LIMIT,PROCEDURAL_TUPLE_LIMIT)
    from .guitar_realization import MAX_EVENTS
    from .graph_profiles import current_observer
    from score_data_generator.dataset.validation_session import operation_computation_result
    def inputs():
        return _joint_json(dict(source=_joint_problem_source(source),selection=selection,
            base_path=[asdict(v) if v is not None else None for v in base_path],
            base_cost=base_cost,limits=dict(states=PROCEDURAL_GRAPH_STATES,work=PROCEDURAL_GRAPH_EDGES,
                events=MAX_EVENTS,domain=PROCEDURAL_DOMAIN_LIMIT,tuples=PROCEDURAL_TUPLE_LIMIT)))
    problem=inputs();observer=current_observer();snapshot=_joint_json(source)
    if observer is not None:
        observer(dict(owner='guitar_prepared_joint',event='computation_lookup',algorithm=JOINT_POLICY,
            checked_transitions=0,total_states=0,physical_triplet_enumerations=0))
    def calculate():
        path,cost,receipt=_joint_structural_path(problem['source'],selection,base_path,base_cost)
        if inputs()!=problem or _joint_json(source)!=snapshot:
            raise ValueError('GUITAR_JOINT_CALCULATION_INPUT_CHANGED')
        return _joint_json(dict(path=[asdict(v) if v is not None else None for v in path],
            cost=cost,receipt=receipt))
    result,reused=operation_computation_result('portable_guitar_prepared_joint',
        'timed_skeleton_calculation_v2',problem,calculate)
    if inputs()!=problem or _joint_json(source)!=snapshot:
        raise ValueError('GUITAR_JOINT_CALCULATION_INPUT_CHANGED')
    path=tuple(None if v is None else Voicing(tuple(v['string_frets']),tuple(v['sounding_midi']),
        tuple(v['finger_numbers']),tuple(tuple(b) for b in v['barres']),
        v['first_fret'],v['prototype'],v['shift']) for v in result['path'])
    if reused and observer is not None:
        observer(dict(owner='guitar_prepared_joint',event='computation_reuse',algorithm=JOINT_POLICY,
            checked_transitions=0,total_states=0,physical_triplet_enumerations=0,
            reused_logical_work_units=result['receipt']['logical_work_units'],
            reused_candidate_bindings=result['receipt']['candidate_bindings'],
            current_physical_computations=0,
            cache_authority='operation-local-pure-calculation-not-validation'))
    return path,result['cost'],result['receipt']


def _interior_classes(harmony_ids, domains, exposed):
    """Factor a bass-only interior harmony out of the feasibility state.

    A prepared upper attack supplies its own full shape. When every other
    upper attack and both movement references are independent of this
    harmony, feasibility reads only its bottom (pitch, string, fret).
    Do not merge its structural movement scores or its tie-break keys.
    """
    from .guitar_realization import _positions
    choices = []
    for j in range(1, len(domains)-1):
        if harmony_ids[j] in exposed or not all(domains[j]):
            continue
        classes = {}
        for shape in domains[j]:
            classes.setdefault(min(_positions(shape)), []).append(shape)
        if 0 < len(classes) < len(domains[j]):
            choices.append((Fraction(len(classes), len(domains[j])), j,
                            tuple(tuple(c) for c in classes.values())))
    if not choices:
        return None
    _, index, classes = min(choices)
    return index, classes


def _structural_bindings(domains, projection):
    """Minimize an exact component objective, never a sampling distribution."""
    from itertools import product
    from .guitar_voicing import movement
    if projection is None:
        for values in product(*domains):
            yield values, 1
        return
    j, classes = projection
    for values in product(*domains[:j], classes, *domains[j+1:]):
        # The two exterior shapes are fixed for this comparison. All
        # remaining terms are identical inside the class. Stable repr order
        # on a single shape is also repr order inside the surrounding tuple.
        best = min(values[j], key=lambda v: (
            movement(values[j-1], v) + movement(v, values[j+1]),
            repr(_shape_identity(v))))
        yield (*values[:j], best, *values[j+1:]), len(values[j])


def _joint_structural_path(source, selection, base_path, base_cost):
    """Exact finite connected-component choice with a fixed ordinary exterior.

    The old structural DP is a proposal, not a bass reservation. Each local
    binding reconstructs bass holds, the complete prepared surfaces and the
    event planner's unchanged sustain/string/tie constraints before selection.
    No pitch, event, duration or accepted receipt is edited after generation.
    """
    from math import prod
    from .guitar_chart import realization_ranges
    from .guitar_voicing import candidates, PROCEDURAL_POLICY, PROCEDURAL_GRAPH_STATES, PROCEDURAL_GRAPH_EDGES
    from .guitar_realization import structural_feasibility_plan as plan, _harmony, _feasibility_clock
    if not joint_selected(selection):
        raise ValueError('GUITAR_JOINT_EXPLICIT_SELECTION_REQUIRED')
    if (len(source['voices'])!=2 or sorted(v['role'] for v in source['voices'])!=['bass','melody']):
        raise ValueError('GUITAR_JOINT_MELODY_BASS_SCOPE')
    harmonies=source['harmonies'];ids=[h['harmony_id'] for h in harmonies]
    if len(ids)!=len(base_path) or len(set(ids))!=len(ids):
        raise ValueError('GUITAR_JOINT_STRUCTURAL_BINDING')
    structural=dict(zip(ids,base_path,strict=True))
    local,voice,setup,rows=_prepared_context(source,selection,structural)
    windows=tuple(_prepared_windows(rows,setup,selection))
    starts={};now=Fraction(0)
    for m in source['measures']:
        starts[m['number']]=now;now+=q(m['duration'])
    bass={v['voice_id'] for v in source['voices'] if v['role']=='bass'}
    bass_intervals=[]
    for e in source['events']:
        if e['voice_id'] in bass and e['kind'] not in ('rest','mrest'):
            h=_harmony(source,e);at=starts[e['measure_index']]+q(e['onset'])
            bass_intervals.append((at,at+q(e['duration']),h['harmony_id']))
    components=_joint_components(windows,{h:i for i,h in enumerate(ids)},bass_intervals)
    ranges=realization_ranges(harmonies,source['parts'][0],selection,
        source.get('register_plan'),source['voices'][0]['voice_id'])
    path=list(base_path);total_states=0;total_work=0;domain_states=0;receipts=[]
    from .graph_profiles import current_observer
    observer=current_observer();last_progress=-1;physical_triplet_enumerations=0;memo={}
    def progress(event='progress'):
        nonlocal last_progress
        quantum=(total_work+physical_triplet_enumerations)//256
        if observer is not None and (event!='progress' or quantum!=last_progress):
            last_progress=quantum
            observer(dict(owner='guitar_prepared_joint',event=event,algorithm=JOINT_POLICY,
                checked_transitions=total_work,total_states=total_states,
                work_semantics='logical_enumeration_including_exact_reuse',
                physical_triplet_enumerations=physical_triplet_enumerations,
                cache_computes=dict(memo.get('computes',{})),cache_hits=dict(memo.get('hits',{}))))
    def prepared_checked():
        nonlocal physical_triplet_enumerations
        physical_triplet_enumerations+=1;progress()
        if physical_triplet_enumerations>PROCEDURAL_GRAPH_EDGES:
            raise ValueError('GUITAR_JOINT_FINITE_PHYSICAL_WORK_BUDGET_EXHAUSTED')
    def work(amount):
        nonlocal total_work
        total_work+=amount
        progress()
        if total_work>PROCEDURAL_GRAPH_EDGES:
            raise ValueError('GUITAR_JOINT_FINITE_WORK_BUDGET_EXHAUSTED')
    progress('start')
    windows=_joint_prepared_windows(windows,setup,prepared_checked)
    bass_owners = _joint_bass_owners(windows, bass_intervals)
    clock = _feasibility_clock(source)
    rejected={
        'GUITAR_SURFACE_NO_LEGAL_PREPARED_SHAPE_PATH',
        'GUITAR_REALIZATION_PREPARED_STRING_CONFLICT',
        'GUITAR_REALIZATION_EMPTY_SHAPE',
        'GUITAR_REALIZATION_FINITE_DOMAIN_EMPTY',
        'GUITAR_REALIZATION_TIE_FINITE_DOMAIN_EMPTY',
        'GUITAR_REALIZATION_SUSTAIN_STRING_DOMAIN_EMPTY',
    }
    for lo,hi,window_keys in components:
        domains=[candidates(harmonies[i],setup,optional_fifth=selection['optional_fifth'],
            sounding_range=ranges[i],algorithm=PROCEDURAL_POLICY) for i in range(lo,hi+1)]
        domain_states+=sum(len(d) for d in domains)
        count=prod(len(d) for d in domains)
        projection = None
        if domain_states + total_states + count > PROCEDURAL_GRAPH_STATES:
            covered = {r['key'] for w in windows if w['triple'][0]['key'] in window_keys
                       for r in w['triple']}
            exposed = {w[side] for w in windows for side in ('before','after')}
            exposed.update(_harmony(source, e)['harmony_id'] for e in clock[0]
                           if e['voice_id'] not in bass and clock[1][id(e)] not in covered)
            projection = _interior_classes(ids[lo:hi+1], domains, exposed)
            needed = count
            if projection is not None:
                j, classes = projection
                needed = count // len(domains[j]) * len(classes)
            if domain_states + total_states + needed > PROCEDURAL_GRAPH_STATES:
                raise ValueError('GUITAR_JOINT_FINITE_STATE_BUDGET_EXHAUSTED')
            if total_work + count > PROCEDURAL_GRAPH_EDGES:
                raise ValueError('GUITAR_JOINT_FINITE_WORK_BUDGET_EXHAUSTED')
        best=None;legal=0;start_work=total_work
        for values, multiplicity in _structural_bindings(domains, projection):
            total_states+=1;work(multiplicity)
            candidate=path[:];candidate[lo:hi+1]=values
            mapping=dict(zip(ids,candidate,strict=True))
            try:
                surface,witnesses=allocate(source,selection,mapping,
                    _window_keys=window_keys,_work=work,_memo=memo,
                    _prepared=(local,voice,setup,_bind_joint_windows(windows,bass_owners,mapping)))
                # This is still a pre-event skeleton. Finished note pitches and
                # persisted realization receipts are not used by plan().
                plan(source,selection,mapping,surface=surface,_work=work,_memo=memo,_clock=clock)
            except ValueError as error:
                if str(error).split(':',1)[0] not in rejected:
                    raise
                continue
            legal+=multiplicity
            cost=_component_cost(candidate,lo,hi,witnesses)
            identity=repr(tuple(_shape_identity(v) for v in values))
            choice=(cost,identity)
            if best is None or choice<best[0]:best=(choice,values)
        if best is None:
            error=ValueError('GUITAR_JOINT_NO_LEGAL_COMPONENT')
            error.add_note(repr(dict(harmony_ids=ids[lo:hi+1],candidate_bindings=count,
                work_units=total_work-start_work,selector=JOINT_POLICY)))
            raise error
        path[lo:hi+1]=best[1]
        receipts.append(dict(harmony_ids=ids[lo:hi+1],candidate_bindings=count,
            legal_bindings=legal,work_units=total_work-start_work,objective_cost=best[0][0]))
    # All selected components coexist. A failure here is an integrity/contract
    # failure, never another candidate retry or an omitted prepared window.
    structural=dict(zip(ids,path,strict=True))
    surface,_=allocate(source,selection,structural,_work=work,_memo=memo,
        _prepared=(local,voice,setup,_bind_joint_windows(windows,bass_owners,structural)))
    plan(source,selection,structural,surface=surface,_work=work,_memo=memo)
    cost=_structural_cost(path)
    from .guitar_chart import JointComputationCounts
    computation_counts=asdict(JointComputationCounts(
        prepared_triplet_enumerations=physical_triplet_enumerations,
        **{k+'_computes':v for k,v in memo.get('computes',{}).items()},
        **{k+'_cache_hits':v for k,v in memo.get('hits',{}).items()}))
    receipt=dict(algorithm=JOINT_POLICY,objective=JOINT_OBJECTIVE,
        base_structural_cost=base_cost,structural_cost=cost,
        candidate_bindings=sum(c['candidate_bindings'] for c in receipts),
        work_units=total_work,components=receipts,
        work_measure='logical_enumeration_units_v1',logical_work_units=total_work,
        computation_counts=computation_counts)
    progress('complete')
    return tuple(path),cost,receipt


def rows_for_chart(source, allocated):
    result = []
    for event in source['events']:
        row = allocated.get(key(event))
        if row is None:
            continue
        result.append(dict(event_id=event['event_id'], voice_id=event['voice_id'], role=row['role'],
            from_harmony_id=row['from_harmony_id'], to_harmony_id=row['to_harmony_id'],
            held_pitch=row['held'], resolution_pitch=row['arrival'], string_number=row['string_number'],
            voicing=dict(harmony_id=row['from_harmony_id'] if row['role']=='preparation' else row['to_harmony_id'],
                **asdict(row['shape']))))
    return result


def tie_leaf(source, declaration):
    """Recompute selected leaf; a stored claimed receipt is never authority."""
    from .guitar_chart import source_realization_path
    chart = (source.get('tablature') or {}).get('harmony_chart') or {}
    policy = chart.get('policy') or {}
    if not selected(policy) or declaration.get('leaf_selection') != LEAF_POLICY:
        raise ValueError('GUITAR_SURFACE_TIE_SELECTOR_CONTEXT')
    path, _, _ = source_realization_path(source,policy)
    structural = {h['harmony_id']: v for h, v in zip(source['harmonies'], path, strict=True)}
    _, witnesses = allocate(source, policy, structural)
    rows = [w for w in witnesses if (w['voice_id'], w['from_measure']) ==
        (declaration['voice_id'], declaration['from_measure'])]
    if len(rows) != 1:
        raise ValueError('GUITAR_SURFACE_TIE_SELECTOR_BINDING')
    event = next(e for e in source['events'] if key(e) == rows[0]['keys'][0])
    notes = [n for n in event['notes'] if n['sounding_midi'] == rows[0]['held'][0]]
    if len(notes) != 1:
        raise ValueError('GUITAR_SURFACE_PREPARATION_LEAF')
    return notes[0]
