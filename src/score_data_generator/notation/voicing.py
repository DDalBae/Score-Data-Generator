"""Explicit spelled four-note realization, independent of producers and ink.

Harmony recipes remain complete. This owner selects a four-degree subset and
retains the exact close precursor when one leaf is dropped by an octave.
"""
from dataclasses import dataclass
from fractions import Fraction

POLICY = "spelled-four-note-voicing-v1"
PROFILE = "upper-staff-voicing-v1"
REGISTERS = {"bass": (28, 55), "accompaniment": (48, 79)}
MAX_SPAN = 19
MAX_CANDIDATES = 12
NATURAL = dict(zip("cdefgab", (0, 2, 4, 5, 7, 9, 11)))


def normalize_policy(value, harmony=None):
    from .constrained_voicing import selected as constrained, normalize
    if constrained(value):
        return normalize(value, harmony)
    fields = {"policy_id", "placement", "degree_sets", "register_profile"}
    if (type(value) is not dict or set(value) != fields
            or value["policy_id"] != POLICY or type(value["policy_id"]) is not str
            or type(value["placement"]) is not str or value["placement"] not in {"close", "drop2"}
            or value["register_profile"] != PROFILE or type(value["register_profile"]) is not str
            or type(value["degree_sets"]) is not list or not 1 <= len(value["degree_sets"]) <= 8):
        raise ValueError("VOICING_POLICY_FIELDS_OR_VALUE")
    degree_sets = []
    for degrees in value["degree_sets"]:
        if degrees is None:
            degree_sets.append(None)
            continue
        if (type(degrees) is not list or len(degrees) != 4
                or any(type(d) is not int or not 1 <= d <= 13 for d in degrees)
                or len(set(degrees)) != 4):
            raise ValueError("VOICING_FOUR_DISTINCT_DEGREES")
        degree_sets.append(sorted(degrees))
    row = {"policy_id": POLICY, "placement": value["placement"],
        "degree_sets": degree_sets, "register_profile": PROFILE}
    if harmony is not None:
        from .structured_harmony import normalize_policy as normalize_harmony, recipe_tones
        harmony = normalize_harmony(harmony)
        if len(harmony["symbols"]) != len(degree_sets):
            raise ValueError("VOICING_RECIPE_SEQUENCE_LENGTH")
        for recipe, degrees in zip(harmony["symbols"], degree_sets, strict=True):
            if recipe["kind"] == "no_chord":
                if degrees is not None:
                    raise ValueError("VOICING_NC_REQUIRES_NULL")
            else:
                tones = dict(recipe_tones(recipe, policy_id=harmony["policy_id"]))
                if degrees is None or any(d not in tones for d in degrees):
                    raise ValueError("VOICING_DEGREE_NOT_SURVIVING")
                if len({tones[d] % 12 for d in degrees}) != 4:
                    raise ValueError("VOICING_DEGREE_PITCH_CLASS_COLLISION")
    return row


def selected(mapping):
    if "voicing" not in mapping:
        return False
    normalize_policy(mapping["voicing"], mapping.get("harmony"))
    return True


def pitch(step, octave, alter):
    """The neutral exact spelling tuple is (MIDI, diatonic index, alter)."""
    if (type(step) is not str or step not in NATURAL or type(octave) is not int
            or not 0 <= octave <= 9 or type(alter) is not int or not -2 <= alter <= 2):
        raise ValueError("VOICING_PITCH_SPELLING")
    return 12 * (octave + 1) + NATURAL[step] + alter, octave * 7 + "cdefgab".index(step), alter


def _valid_pitch(value):
    if (type(value) is not tuple or len(value) != 3 or any(type(v) is not int for v in value)
            or not 0 <= value[1] <= 69 or not -2 <= value[2] <= 2
            or value != pitch("cdefgab"[value[1] % 7], value[1] // 7, value[2])):
        raise ValueError("VOICING_PITCH_TUPLE")


@dataclass(frozen=True, slots=True)
class VoicingCandidate:
    close_precursor: tuple[tuple[int, tuple[int, int, int]], ...]
    final_leaves: tuple[tuple[int, tuple[int, int, int]], ...]
    moved_degree: int | None

    @property
    def pitches(self):
        return tuple(p for _, p in self.final_leaves)


def realize(close_precursor, placement):
    """Drop only the second highest leaf; degree and spelling stay attached."""
    if (type(placement) is not str or placement not in {"close", "drop2"} or type(close_precursor) is not tuple
            or len(close_precursor) != 4 or any(type(row) is not tuple or len(row) != 2
                or type(row[0]) is not int for row in close_precursor)):
        raise ValueError("VOICING_CLOSE_PRECURSOR")
    for _, value in close_precursor:
        _valid_pitch(value)
    midis = tuple(p[0] for _, p in close_precursor)
    if (len({d for d, _ in close_precursor}) != 4 or len({m % 12 for m in midis}) != 4
            or tuple(sorted(midis)) != midis or len(set(midis)) != 4
            or midis[-1] - midis[0] >= 12):
        raise ValueError("VOICING_CLOSE_PRECURSOR")
    final, moved = close_precursor, None
    if placement == "drop2":
        moved = close_precursor[2][0]
        degree, (midi, diatonic, alter) = close_precursor[2]
        replacement = (degree, (midi - 12, diatonic - 7, alter))
        _valid_pitch(replacement[1])
        final = tuple(sorted((*close_precursor[:2], replacement, close_precursor[3]),
            key=lambda row: (row[1], row[0])))
    return VoicingCandidate(close_precursor, final, moved)


def candidates(root_step, root_alter, recipe, harmony_policy, degrees, placement, lower, upper):
    """Enumerate finite close inversions and octave choices before any prefix.

    Every candidate has one exact leaf of every selected surviving degree.
    Lower/upper are the caller's profile, declared-range and C1 intersection.
    """
    from .structured_harmony import recipe_tones
    if (type(lower) is not int or type(upper) is not int or lower > upper
            or not REGISTERS["accompaniment"][0] <= lower <= upper <= REGISTERS["accompaniment"][1]
            or type(degrees) is not tuple or len(degrees) != 4
            or any(type(d) is not int for d in degrees) or degrees != tuple(sorted(set(degrees)))
            or type(placement) is not str or placement not in {"close", "drop2"}):
        raise ValueError("VOICING_CANDIDATE_CONTEXT")
    tones = dict(recipe_tones(recipe, policy_id=harmony_policy))
    if any(d not in tones for d in degrees) or len({tones[d] % 12 for d in degrees}) != 4:
        raise ValueError("VOICING_DEGREE_NOT_SURVIVING")
    root = pitch(root_step, 4, root_alter)
    spelled = {}
    for degree in degrees:
        diatonic = root[1] + degree - 1
        step, octave = "cdefgab"[diatonic % 7], diatonic // 7
        natural = pitch(step, octave, 0)
        alter = root[0] + tones[degree] - natural[0]
        if not -2 <= alter <= 2:
            raise ValueError("VOICING_DEGREE_SPELLING_UNSUPPORTED")
        values = tuple(pitch(step, o, alter) for o in range(10)
            if lower <= pitch(step, o, alter)[0] <= upper)
        if not values:
            return ()
        spelled[degree] = values
    result = []
    for low_degree in degrees:
        for low in spelled[low_degree]:
            leaves = [(low_degree, low)]
            for degree in degrees:
                if degree == low_degree:
                    continue
                above = tuple(p for p in spelled[degree] if low[0] < p[0] < low[0] + 12)
                if len(above) != 1:
                    break
                leaves.append((degree, above[0]))
            if len(leaves) != 4:
                continue
            close = tuple(sorted(leaves, key=lambda row: (row[1], row[0])))
            candidate = realize(close, placement)
            final = candidate.pitches
            if (all(lower <= p[0] <= upper for p in final)
                    and final[-1][0] - final[0][0] <= MAX_SPAN):
                result.append(candidate)
    result.sort(key=lambda c: (c.pitches, c.close_precursor))
    if len({c.pitches for c in result}) != len(result):
        raise ValueError("VOICING_AMBIGUOUS_CLOSE_PRECURSOR")
    return tuple(result)


def bass_candidates(step, alter, lower, upper):
    """Explicit bass spelling has its own pool, including nonmember targets."""
    if (type(lower) is not int or type(upper) is not int or lower > upper
            or not REGISTERS["bass"][0] <= lower <= upper <= REGISTERS["bass"][1]
            or type(alter) is not int or alter not in {-1, 0, 1}):
        raise ValueError("VOICING_BASS_CANDIDATE_CONTEXT")
    return tuple((p,) for octave in range(10) if lower <= (p := pitch(step, octave, alter))[0] <= upper)


def validate_intervals(rows):
    """The explicit upper-staff profile, applied to actual complete sustains.

    This has no left-hand crossing, active-note or span-12 claim. Frozen melody
    is unchanged; the required intervoice relation is bass below comping.
    """
    for start, end, role, pitches in rows:
        if (type(start) is not Fraction or type(end) is not Fraction or start >= end
                or role not in {"melody", "bass", "accompaniment"} or type(pitches) is not tuple
                or len(pitches) != (4 if role == "accompaniment" else 1)):
            raise ValueError("VOICING_INTERVAL_CONTEXT")
        for value in pitches:
            _valid_pitch(value)
        if tuple(sorted(pitches)) != pitches or len({p[0] % 12 for p in pitches}) != len(pitches):
            raise ValueError("VOICING_DISTINCT_SORTED_PITCHES")
        if role in REGISTERS:
            low, high = REGISTERS[role]
            if any(not low <= p[0] <= high for p in pitches):
                raise ValueError("VOICING_PROFILE_REGISTER")
        if role == "accompaniment" and pitches[-1][0] - pitches[0][0] > MAX_SPAN:
            raise ValueError("VOICING_PROFILE_SPAN")
    boundaries = sorted({t for start, end, _, _ in rows for t in (start, end)})
    for start, end in zip(boundaries, boundaries[1:]):
        active = [(role, p[0]) for a, b, role, pitches in rows if a < end and start < b for p in pitches]
        bass = [m for role, m in active if role == "bass"]
        comp = [m for role, m in active if role == "accompaniment"]
        if bass and comp and max(bass) >= min(comp):
            raise ValueError("VOICING_SUSTAINED_BASS_ORDER")
