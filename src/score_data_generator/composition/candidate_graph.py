"""Exact finite candidate-graph optimization, without beam or top-K pruning.

The caller owns candidates, edge legality and the complete immutable state.
In particular, sounding/tied lanes and the last pitches of resting lanes must
be in that state whenever they affect a later transition. Equal states may be
merged because ``advance`` is a pure function of state, candidate and layer.
This module has no music, renderer, runtime or dataset dependencies.
"""
from dataclasses import dataclass


MAX_LAYERS = 1024
MAX_LAYER_STATES = 64
MAX_TOTAL_STATES = 65536
MAX_TRANSITION_CHECKS = 8388608


@dataclass(frozen=True, slots=True)
class CandidateGraphResult:
    path: tuple[int, ...]
    total_cost: int
    layer_state_counts: tuple[int, ...]
    total_states: int
    checked_transitions: int
    legal_transitions: int


@dataclass(frozen=True, slots=True)
class _Path:
    cost: int
    previous: "_Path | None"
    candidate_index: int
    rank: int


def _validate_state(state, state_hash=hash):
    if isinstance(state, bool):
        raise ValueError("CANDIDATE_GRAPH_STATE_INVALID")
    try:
        return state_hash(state)
    except TypeError as exc:
        raise ValueError("CANDIDATE_GRAPH_STATE_NOT_HASHABLE") from exc


def solve(layers, initial_state, advance, *, limits=None, dominance=None, search_profile=None, observer=None):
    """Return the globally cheapest legal path, with lexicographic tie-breaking.

    ``layers`` is a nonempty list/tuple of nonempty candidate tuples in declared
    order. Candidates are opaque to this solver, except a bare bool is rejected
    rather than accepted as an integer candidate. ``initial_state`` and every
    returned state must be immutable/hashable; tuples containing boolean flags
    are valid, but bare boolean states are rejected. The caller must not mutate
    states or candidates while this function runs.

    ``advance(state, candidate, layer_index)`` returns ``None`` for an illegal
    edge or ``(new_state, cost)`` for a legal edge. Cost is an exact nonnegative
    Python integer, not bool. Callback errors propagate; they are not relabeled
    as infeasible music. There are no initial or terminal costs.

    By default all reachable distinct states are retained at each layer. An
    explicit caller may supply (key, no_greater_future_cost) with a separately
    proved monotone relation. Only states dominated in accumulated cost, future
    cost and applicable lexicographic priority are removed in that mode.
    Historical callers omit it and retain their exact graph/count semantics.
    A cap violation
    rejects the graph instead of reducing its candidate domain. ``total_states``
    sums the retained counts of the candidate layers, excluding the initial
    sentinel. Transition statistics count actual callback invocations and legal
    edges, including dominated edges that reach an already retained state.
    """
    from score_data_generator.notation.graph_profiles import (
        CandidateProduct, profile_limits, current_observer, layer_candidates, cached_state, raw_state, LayerStateHash,
    )
    observer = current_observer() if observer is None else observer
    if observer is not None and not callable(observer):
        raise ValueError('CANDIDATE_GRAPH_OBSERVER_INVALID')
    bounds = (MAX_LAYERS, MAX_LAYER_STATES, MAX_TOTAL_STATES, MAX_TRANSITION_CHECKS)
    if search_profile is not None:
        if limits is not None:
            raise ValueError('CANDIDATE_GRAPH_LIMIT_AUTHORITY')
        bounds = profile_limits(search_profile)
    if limits is not None:
        from score_data_generator.notation.musical_variety import GRAPH_LIMITS
        if limits != GRAPH_LIMITS:
            raise ValueError('CANDIDATE_GRAPH_UNKNOWN_LIMIT_PROFILE')
        bounds = limits
    max_layers, max_layer_states, max_total_states, max_checks = bounds
    if type(layers) not in (list, tuple):
        raise ValueError("CANDIDATE_GRAPH_LAYERS_INVALID")
    if not layers:
        raise ValueError("CANDIDATE_GRAPH_EMPTY_LAYERS")
    if len(layers) > max_layers:
        raise ValueError("CANDIDATE_GRAPH_LAYERS_LIMIT")
    layers = tuple(layers)
    for candidates in layers:
        if type(candidates) is not tuple and not (search_profile is not None and type(candidates) is CandidateProduct):
            raise ValueError("CANDIDATE_GRAPH_LAYER_INVALID")
        if not candidates:
            raise ValueError("CANDIDATE_GRAPH_EMPTY_LAYER")
    if not callable(advance):
        raise ValueError("CANDIDATE_GRAPH_ADVANCE_INVALID")
    if dominance is not None and (type(dominance) is not tuple or len(dominance)!=2
            or not all(callable(f) for f in dominance)):
        raise ValueError('CANDIDATE_GRAPH_DOMINANCE_INVALID')
    initial_hash = _validate_state(initial_state)
    initial_key = cached_state(initial_state, initial_hash) if search_profile is not None else initial_state

    frontier = {initial_key: _Path(0, None, -1, 0)}
    counts = []
    total_states = checked_transitions = legal_transitions = 0
    def emit(event, **fields):
        if observer is not None:
            observer({'owner': 'producer', 'event': event, 'search_profile': search_profile,
                'bounds': bounds, 'checked_transitions': checked_transitions,
                'legal_transitions': legal_transitions, 'total_states': total_states, **fields})
    emit('start', layers=len(layers))
    for layer_index, candidates in enumerate(layers):
        state_hash_for_layer = LayerStateHash() if search_profile is not None else hash
        if search_profile is not None:
            candidates = layer_candidates(candidates)
        retained = {}
        buckets = {}
        exact_merges = dominance_rejected = dominance_removed = dominance_checks = 0
        retained_peak = bucket_peak = 0
        def progress(event, **extra):
            emit(event, layer=layer_index, candidates=len(candidates), frontier=len(frontier),
                retained=len(retained), retained_peak=retained_peak, bucket_peak=bucket_peak,
                exact_merges=exact_merges, dominance_rejected=dominance_rejected,
                dominance_removed=dominance_removed, dominance_checks=dominance_checks, **extra)
        progress('layer_start')
        for previous_state, previous_path in frontier.items():
            previous_value = raw_state(previous_state) if search_profile is not None else previous_state
            for candidate_index, candidate in enumerate(candidates):
                if isinstance(candidate, bool):
                    raise ValueError("CANDIDATE_GRAPH_CANDIDATE_INVALID")
                if checked_transitions >= max_checks:
                    progress("limit", reason="CANDIDATE_GRAPH_TRANSITION_CHECKS_LIMIT")
                    raise ValueError("CANDIDATE_GRAPH_TRANSITION_CHECKS_LIMIT")
                checked_transitions += 1
                transition = advance(previous_value, candidate, layer_index)
                if observer is not None and checked_transitions % 4096 == 0:
                    progress("progress")
                if transition is None:
                    continue
                if type(transition) is not tuple or len(transition) != 2:
                    raise ValueError("CANDIDATE_GRAPH_TRANSITION_INVALID")
                state, cost = transition
                state_hash = _validate_state(state, state_hash_for_layer)
                if type(cost) is not int:
                    raise ValueError("CANDIDATE_GRAPH_COST_INVALID")
                if cost < 0:
                    raise ValueError("CANDIDATE_GRAPH_NEGATIVE_COST")
                legal_transitions += 1
                total_cost = previous_path.cost + cost
                state_key = cached_state(state, state_hash) if search_profile is not None else state
                existing = retained.get(state_key)
                priority = (total_cost, previous_path.rank, candidate_index)
                if existing is not None:
                    exact_merges += 1
                if existing is not None and priority >= (existing[0], existing[1].rank, existing[2]):
                    continue
                if dominance is not None:
                    key, leq = dominance
                    bucket = buckets.setdefault(key(state), set())
                    rejected = False
                    for old in bucket:
                        dominance_checks += 1
                        if ((retained[old][0],retained[old][1].rank,retained[old][2]) <= priority
                                and leq(raw_state(old) if search_profile is not None else old,state)):
                            rejected = True
                            break
                    if rejected:
                        dominance_rejected += 1
                        continue
                    for old in tuple(bucket):
                        dominance_checks += 1
                        if priority <= (retained[old][0],retained[old][1].rank,retained[old][2]) and leq(
                                state,raw_state(old) if search_profile is not None else old):
                            bucket.remove(old);del retained[old]
                            dominance_removed += 1
                    existing=retained.get(state_key)
                if existing is None:
                    if len(retained) >= max_layer_states:
                        progress("limit", reason="CANDIDATE_GRAPH_LAYER_STATES_LIMIT")
                        raise ValueError("CANDIDATE_GRAPH_LAYER_STATES_LIMIT")
                    if total_states + len(retained) >= max_total_states:
                        progress("limit", reason="CANDIDATE_GRAPH_TOTAL_STATES_LIMIT")
                        raise ValueError("CANDIDATE_GRAPH_TOTAL_STATES_LIMIT")
                elif (total_cost, previous_path.rank, candidate_index) >= (
                        existing[0], existing[1].rank, existing[2]):
                    continue
                retained[state_key] = (total_cost, previous_path, candidate_index)
                if dominance is not None:
                    bucket.add(state_key)
                    bucket_peak = max(bucket_peak, len(bucket))
                retained_peak = max(retained_peak, len(retained))

        if not retained:
            progress("infeasible")
            raise ValueError("CANDIDATE_GRAPH_NO_PATH")
        counts.append(len(retained))
        total_states += len(retained)
        progress("layer_end")

        # All prefixes have the same length. Their lexicographic ranks, then
        # the new candidate index, order complete paths without copying a
        # length-1024 tuple on every transition or comparing opaque states.
        ordered = sorted(retained.items(), key=lambda item: (item[1][1].rank, item[1][2]))
        frontier = {state: _Path(cost, previous, candidate_index, rank)
            for rank, (state, (cost, previous, candidate_index)) in enumerate(ordered)}

    selected = min(frontier.values(), key=lambda path: (path.cost, path.rank))
    indices = []
    cursor = selected
    while cursor.previous is not None:
        indices.append(cursor.candidate_index)
        cursor = cursor.previous
    emit("complete", total_cost=selected.cost, layer_state_counts=tuple(counts))
    return CandidateGraphResult(tuple(reversed(indices)), selected.cost, tuple(counts),
        total_states, checked_transitions, legal_transitions)
