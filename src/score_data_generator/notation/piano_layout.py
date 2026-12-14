"""Bounded piano hand policy and exact-time feasibility, with no producer imports."""
from fractions import Fraction
from itertools import combinations
from dataclasses import dataclass

POLICY = "piano-left-hand-accompaniment-v1"
ALGORITHM = "bounded-piano-hand-allocation-v1"
EXTENSION_ALGORITHM = "extension-constrained-piano-hand-allocation-v1"
WINDOW_POLICY = "phrase-feasible-register-v1"
WINDOW_ALGORITHM = "phrase-feasible-piano-hand-allocation-v1"
REGISTERS = {"bass": (43, 55, 48), "accompaniment": (48, 67, 55)}
MAX_CANDIDATES = 12
MAX_SEARCH = 32768


@dataclass(frozen=True, slots=True)
class HandCandidateSpec:
    """Immutable input to the new conjunction's conditional candidate step."""
    pool: tuple
    size: int
    target: int
    required: tuple = ()

    def __post_init__(self):
        if (type(self.pool) is not tuple or type(self.size) is not int or self.size not in {1, 3}
                or type(self.target) is not int or type(self.required) is not tuple
                or any(type(p) is not tuple or len(p) != 3
                    or any(type(value) is not int for value in p) for p in self.pool)):
            raise ValueError("PIANO_LAYOUT_CANDIDATE_SPEC_FIELDS")


def normalize_policy(value):
    if type(value) is not dict or set(value) not in ({"policy_id"}, {"policy_id", "register_window"}):
        raise ValueError("PIANO_LAYOUT_POLICY_FIELDS")
    if type(value["policy_id"]) is not str or value["policy_id"] != POLICY:
        raise ValueError("PIANO_LAYOUT_POLICY_VALUE")
    result = dict(value)
    if "register_window" in value:
        window = value["register_window"]
        if (type(window) is not dict or set(window) != {"policy_id", "max_center_shift_semitones"}
                or window["policy_id"] != WINDOW_POLICY or type(window["policy_id"]) is not str
                or type(window["max_center_shift_semitones"]) is not int
                or not 0 <= window["max_center_shift_semitones"] <= 4):
            raise ValueError("PIANO_LAYOUT_REGISTER_WINDOW_FIELDS")
        result["register_window"] = dict(window)
    return result


def check_context(*, family, measures, pages, meter, grammar, polyphony,
                  register, rest_plan, navigation, extras, music_context=None):
    from .accompaniment_patterns import POLICY as A1, METERED_POLICY, GROUPED_POLICY
    from .meter_timeline import GROUPED_METERS
    if type(grammar) is dict and grammar.get("mode") == "minor" and music_context is not None:
        from .composable_minor import check_context as check_minor_context
        check_minor_context(family, music_context, grammar=grammar)
        if (type(measures) is not int or type(pages) is not int
                or (music_context['measure_count'], music_context['page_count']) != (measures, pages)
                or (music_context['meter_count'], music_context['meter_unit']) != tuple(meter)
                or music_context['polyphony'] != polyphony or music_context['register_profile'] != register
                or music_context['rest_plan'] != rest_plan or music_context['navigation'] != navigation):
            raise ValueError("COMPOSABLE_MINOR_CONTEXT_SCOPE")
    if (family != "piano_grand_staff" or type(measures) is not int or not 4 <= measures <= 8
            or pages != 1 or register != "normal" or rest_plan != "none" or navigation != "none"
            or any(x is not None for x in extras) or type(polyphony) is not dict
            or polyphony.get("policy_id") not in {A1, METERED_POLICY, GROUPED_POLICY}
            or polyphony.get("piano_voice_count") != 3 or type(grammar) is not dict
            or grammar.get("mode") != "major" and (grammar.get("mode") != "minor" or music_context is None)
            or not grammar.get("continuity")
            or grammar.get("rhythm_targets") or grammar.get("key_changes")
            or grammar.get("pickup_duration") is not None or grammar.get("midbar_clef")
            or any(k in grammar for k in ("mixed_tuplet", "nested_tuplet", "tuplet_presentation"))
            or tuple(meter) not in (GROUPED_METERS if polyphony["policy_id"] == GROUPED_POLICY else
                {(4, 4), (3, 4)} if polyphony["policy_id"] == METERED_POLICY else {(4, 4)})):
        raise ValueError("PIANO_LAYOUT_COMBINATION_NOT_IMPLEMENTED")


def role_candidates(pool, role, size, target):
    """At most twelve distinct spelled choices, ordered by register then pitch."""
    low, high, _ = REGISTERS[role]
    pool = sorted(set(p for p in pool if low <= p[0] <= high))
    values = [tuple(c) for c in combinations(pool, size)
              if len({p[0] % 12 for p in c}) == size and c[-1][0] - c[0][0] <= 12]
    values.sort(key=lambda c: (abs(sum(p[0] for p in c) - size * target), c))
    return tuple(values[:MAX_CANDIDATES])


def _role_candidate_domain(pool, role, size, required):
    """Enumerate one bounded immutable role domain before any hand context."""
    from .planned_extensions import MAX_LEGAL_POOL, MAX_ENUMERATED_CANDIDATES
    if role not in REGISTERS or type(size) is not int or size not in {1, 3}:
        raise ValueError("PIANO_LAYOUT_CANDIDATE_CONTEXT")
    if (type(required) is not tuple or len(required) > 2
            or any(type(row) is not tuple or len(row) != 2
                or type(row[0]) is not int or row[0] not in {11, 13}
                or type(row[1]) is not frozenset for row in required)
            or tuple(row[0] for row in required) != tuple(sorted({row[0] for row in required}))):
        raise ValueError("PIANO_LAYOUT_REQUIRED_DEGREES")
    low, high, _ = REGISTERS[role]
    pool = sorted(set(p for p in pool if low <= p[0] <= high))
    if len(pool) > MAX_LEGAL_POOL:
        raise ValueError("PIANO_LAYOUT_LEGAL_POOL_BOUND")
    generated = tuple(combinations(pool, size))
    if len(generated) > MAX_ENUMERATED_CANDIDATES:
        raise ValueError("PIANO_LAYOUT_ENUMERATION_BOUND")

    def realizes(candidate):
        matches = [tuple(i for i, pitch in enumerate(candidate) if pitch in pitches)
                   for _, pitches in required]
        if not matches:
            return True
        if len(matches) == 1:
            return bool(matches[0])
        return any(first != second for first in matches[0] for second in matches[1])

    degree_legal = tuple(candidate for candidate in generated if realizes(candidate))
    local = [candidate for candidate in degree_legal
             if len({p[0] for p in candidate}) == size
             and len({p[0] % 12 for p in candidate}) == size
             and candidate[-1][0] - candidate[0][0] <= 12]
    return tuple(local), {"pool_count": len(pool), "enumerated_count": len(generated),
        "degree_legal_count": len(degree_legal), "local_capacity_count": len(local)}


def _retain_hand_candidates(local, counts, role, size, target, hand_context):
    compatible = list(local)
    if hand_context is not None:
        if type(hand_context) is not tuple or len(hand_context) != 3:
            raise ValueError("PIANO_LAYOUT_HAND_CONTEXT")
        start, end, rows = hand_context
        if (type(start) is not Fraction or type(end) is not Fraction or start >= end
                or type(rows) is not tuple):
            raise ValueError("PIANO_LAYOUT_HAND_CONTEXT")
        compatible = []
        for candidate in local:
            try:
                validate_intervals([*rows, (start, end, role, candidate)])
            except ValueError:
                continue
            compatible.append(candidate)
    compatible.sort(key=lambda c: (abs(sum(p[0] for p in c) - size * target), c))
    retained = tuple(compatible[:MAX_CANDIDATES])
    return retained, {**counts, "hand_compatible_count": len(compatible),
        "retained_count": len(retained)}


def constrained_role_candidates(pool, role, size, target, *, required=(), hand_context=None):
    """Exact degree and actual sustained-hand filtering precede rank and top12.

    The caller intersects declared written/sounding ranges and its C1 window.
    A supplied context contains only actual RH sustains and already selected
    LH rows; future unselected hand choices never become requirements.
    """
    local, counts = _role_candidate_domain(pool, role, size, required)
    return _retain_hand_candidates(local, counts, role, size, target, hand_context)


def validate_intervals(rows):
    """Rows are (start, end, role, spelled pitches); inspect all sustained intervals."""
    boundaries = sorted({t for start, end, _, _ in rows for t in (start, end)})
    for start, end, role, pitches in rows:
        if type(start) is not Fraction or type(end) is not Fraction or start >= end:
            raise ValueError("PIANO_LAYOUT_TIME")
        if role in REGISTERS:
            low, high, _ = REGISTERS[role]
            if any(not low <= p[0] <= high for p in pitches):
                raise ValueError("PIANO_LAYOUT_REGISTER")
    for start, end in zip(boundaries, boundaries[1:]):
        active = [(role, p[0]) for a, b, role, pitches in rows if a < end and start < b for p in pitches]
        left = [m for role, m in active if role in REGISTERS]
        bass = [m for role, m in active if role == "bass"]
        comp = [m for role, m in active if role == "accompaniment"]
        right = [m for role, m in active if role == "melody"]
        if len(left) != len(set(left)):
            raise ValueError("PIANO_LAYOUT_DUPLICATE_MIDI")
        if len(left) > 4 or left and max(left) - min(left) > 12:
            raise ValueError("PIANO_LAYOUT_LEFT_CAPACITY")
        if bass and comp and max(bass) >= min(comp):
            raise ValueError("PIANO_LAYOUT_BASS_ORDER")
        if left and right and max(left) >= min(right):
            raise ValueError("PIANO_LAYOUT_HAND_CROSSING")


def allocate(slots, melody, *, observer=None, conditional=False, candidate_counts=None,
             candidate_provider=None, interval_validator=None):
    """First feasible chronological allocation; bounded feasibility, not voice-leading.

    Slots: (key, start, end, role, candidates). Bass precedes comping at a shared
    attack. Each role contributes <=12 choices (<=144 pairs at a joint attack).
    Backtracking is capped at 32768 candidate visits for the complete excerpt.
    """
    order = {"bass": 0, "accompaniment": 1}
    slots = sorted(slots, key=lambda s: (s[1], order[s[3]], s[2], s[0]))
    profile = candidate_provider is not None or interval_validator is not None
    if profile and (not callable(candidate_provider) or not callable(interval_validator)
                    or conditional or len({s[0] for s in slots}) != len(slots)):
        raise ValueError('PIANO_LAYOUT_PROFILE_CONTEXT')
    validate = interval_validator if profile else validate_intervals
    domains = None
    if conditional:
        if (type(candidate_counts) is not dict or candidate_counts
                or any(type(s[4]) is not HandCandidateSpec for s in slots)
                or len({s[0] for s in slots}) != len(slots)):
            raise ValueError("PIANO_LAYOUT_CONDITIONAL_CANDIDATE_CONTEXT")
        # The complete finite role domain is enumerated once per actual slot.
        # Only its active hand compatibility is reevaluated during backtracking.
        domains = [_role_candidate_domain(s[4].pool, s[3], s[4].size, s[4].required) for s in slots]
    elif not profile and any(not s[4] or len(s[4]) > MAX_CANDIDATES for s in slots):
        if observer is not None:
            observer({"candidate_visits": 0, "visit_counter": 0,
                "search_bound": MAX_SEARCH, "status": "REJECTED",
                "reason": "PIANO_LAYOUT_REGISTER_CAPACITY"})
        raise ValueError("PIANO_LAYOUT_REGISTER_CAPACITY")
    selected, rows, visits = {}, list(melody), 0
    selected_counts = {}
    compatibility_checks, conditional_evaluations = 0, 0

    def conditional_metrics():
        return ({"hand_compatibility_checks": compatibility_checks,
            "conditional_candidate_evaluations": conditional_evaluations} if conditional else {})

    def search(index):
        nonlocal visits, compatibility_checks, conditional_evaluations
        if index == len(slots):
            return True
        key, start, end, role, candidates = slots[index]
        # All future right-hand sustains are present; already chosen LH notes
        # remain until their actual ends, including across later attacks.
        overlaps = [r for r in rows if r[0] < end and start < r[1]]
        counts = None
        if profile:
            candidates = candidate_provider(slots[index], tuple(overlaps), dict(selected))
            if type(candidates) is not tuple or len(candidates) > MAX_CANDIDATES:
                raise ValueError('PIANO_LAYOUT_PROFILE_CANDIDATE_BOUND')
        if conditional:
            spec = candidates
            local, base_counts = domains[index]
            conditional_evaluations += 1
            compatibility_checks += len(local)
            candidates, counts = _retain_hand_candidates(local, base_counts, role,
                spec.size, spec.target, (start, end, tuple(overlaps)))
        for candidate in candidates:
            visits += 1
            if visits > MAX_SEARCH:
                raise ValueError("PIANO_LAYOUT_SEARCH_CAPACITY")
            row = (start, end, role, candidate)
            try:
                validate([*overlaps, row])
            except ValueError:
                continue
            rows.append(row)
            selected[key] = candidate
            if conditional:
                selected_counts[key] = counts
            if search(index + 1):
                return True
            rows.pop()
            del selected[key]
            if conditional:
                del selected_counts[key]
        return False

    try:
        if not search(0):
            raise ValueError("PIANO_LAYOUT_REGISTER_CAPACITY")
        validate(rows)
    except ValueError as error:
        if observer is not None:
            observer({"candidate_visits": min(visits, MAX_SEARCH),
                "visit_counter": visits, "search_bound": MAX_SEARCH,
                "bound_rejected_next_candidate": visits > MAX_SEARCH,
                "status": "REJECTED", "reason": str(error), **conditional_metrics()})
        raise
    if conditional:
        candidate_counts.update(selected_counts)
    if observer is not None:
        observer({"candidate_visits": visits, "visit_counter": visits,
            "search_bound": MAX_SEARCH, "status": "ACCEPTED", **conditional_metrics()})
    return selected


def allocate_windows(slots, melody, phrase_keys, choices, *, candidate_counts, observer=None):
    """Joint canonical phrase/pitch DFS with one excerpt-wide visit account.

    Each slot's final item is an immutable delta -> HandCandidateSpec mapping.
    Centers enter before the first LH slot of that phrase (including its bass).
    Only actual selected sustains filter candidates. Failed-state memoization
    depends on the active LH context, never an assumed future pitch assignment.
    """
    order = {'bass': 0, 'accompaniment': 1}
    slots = sorted(slots, key=lambda s: (s[1], order[s[3]], s[2], s[0]))
    if (not 1 <= len(choices) <= 4 or set(phrase_keys) != {s[0] for s in slots}
            or set(phrase_keys.values()) - set(choices) or candidate_counts):
        raise ValueError('PIANO_LAYOUT_WINDOW_SEARCH_CONTEXT')
    selected, selected_counts, rows, centers = {}, {}, list(melody), {}
    domains, failed_states, complete_vectors = {}, set(), set()
    stats = dict(pitch_candidate_visits=0, center_trials=0, complete_center_vectors=0,
        domain_builds=0, compatibility_checks=0, conditional_evaluations=0,
        domain_cache_hits=0, failed_state_cache_hits=0, search_bound=MAX_SEARCH)
    first = {p: next((i for i, s in enumerate(slots) if phrase_keys[s[0]] == p), None) for p in choices}
    centers.update({p: 0 for p, i in first.items() if i is None})

    def domain(spec, role):
        key = (spec.pool, role, spec.size, spec.required)
        if key in domains:
            stats['domain_cache_hits'] += 1
        else:
            domains[key] = _role_candidate_domain(spec.pool, role, spec.size, spec.required)
            stats['domain_builds'] += 1
        return domains[key]

    def search(index):
        if index == len(slots):
            vector = tuple(centers[p] for p in choices)
            complete_vectors.add(vector)
            if len(complete_vectors) > 6561:
                raise ValueError('PIANO_LAYOUT_CENTER_VECTOR_BOUND')
            stats['complete_center_vectors'] = len(complete_vectors)
            return True
        key, start, end, role, specs = slots[index]
        phrase = phrase_keys[key]
        if phrase not in centers:
            for delta in choices[phrase]:
                stats['center_trials'] += 1
                centers[phrase] = delta
                if len(centers) == len(choices):
                    complete_vectors.add(tuple(centers[p] for p in choices))
                    if len(complete_vectors) > 6561:
                        raise ValueError('PIANO_LAYOUT_CENTER_VECTOR_BOUND')
                    stats['complete_center_vectors'] = len(complete_vectors)
                if search(index):
                    return True
                del centers[phrase]
            return False
        # Only sustained past rows can constrain remaining chronological slots.
        active_left = tuple(r for r in rows[len(melody):] if r[1] > start)
        remaining_phrases = set(phrase_keys[s[0]] for s in slots[index:])
        state = (index, tuple((p, centers[p]) for p in choices if p in centers and p in remaining_phrases), active_left)
        if state in failed_states:
            stats['failed_state_cache_hits'] += 1
            return False
        spec = specs[centers[phrase]]
        if spec is None:
            failed_states.add(state)
            return False
        local, base = domain(spec, role)
        overlaps = tuple(r for r in rows if r[0] < end and start < r[1])
        stats['conditional_evaluations'] += 1
        stats['compatibility_checks'] += len(local)
        candidates, counts = _retain_hand_candidates(local, base, role, spec.size, spec.target,
            (start, end, overlaps))
        for candidate in candidates:
            if stats['pitch_candidate_visits'] == MAX_SEARCH:
                raise ValueError('SEARCH_EXHAUSTED_NOT_PROVEN_INFEASIBLE')
            stats['pitch_candidate_visits'] += 1
            rows.append((start, end, role, candidate))
            selected[key], selected_counts[key] = candidate, counts
            if search(index + 1):
                return True
            rows.pop()
            del selected[key], selected_counts[key]
        failed_states.add(state)
        return False

    try:
        if not search(0):
            raise ValueError('PIANO_LAYOUT_REGISTER_CAPACITY')
        validate_intervals(rows)
    except ValueError as error:
        if observer is not None:
            observer({**stats, 'status': 'REJECTED', 'reason': str(error)})
        raise
    candidate_counts.update(selected_counts)
    if observer is not None:
        observer({**stats, 'status': 'ACCEPTED'})
    return selected, dict(centers), stats
