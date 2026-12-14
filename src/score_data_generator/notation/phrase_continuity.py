"""Public bounded phrase-continuity policy and integer selection objective.

This is a notation distribution policy, not a playability or music-quality proof.
Producer candidates and independent reader candidates are reconstructed separately.
"""
from hashlib import sha256

POLICY = "role-aware-phrase-continuity-v1"
METERED_POLICY = "role-aware-phrase-continuity-v2"
GROUPED_POLICY = "role-aware-phrase-continuity-v3"
MAX_CANDIDATES = 12
GESTURES = ("arch", "rise", "fall", "level")


def normalize_continuity(value):
    defaults = {"policy_id": POLICY, "phrase_measures": 4, "register_radius": 12}
    if type(value) is not dict or set(value) - set(defaults):
        raise ValueError("CONTINUITY_POLICY_FIELDS")
    row = {**defaults, **value}
    phrase_lengths = {2, 4} if row["policy_id"] in (METERED_POLICY, GROUPED_POLICY) else {2, 4, 8}
    radii = {12} if row["policy_id"] == GROUPED_POLICY else {12, 18}
    if (row["policy_id"] not in (POLICY, METERED_POLICY, GROUPED_POLICY) or type(row["phrase_measures"]) is not int
            or row["phrase_measures"] not in phrase_lengths
            or type(row["register_radius"]) is not int or row["register_radius"] not in radii):
        raise ValueError("CONTINUITY_POLICY_VALUE")
    return row


def phrase_variant(seed, voice_ordinal, start_measure):
    # V2 changes the exact time supplied to the same objective. Keep the C1
    # descriptor stream, so a meter change does not invent another gesture.
    payload = f"{seed}:{POLICY}:{voice_ordinal}:{start_measure}".encode("ascii")
    number = int.from_bytes(sha256(payload).digest()[:8], "big")
    return GESTURES[number % len(GESTURES)], ((number // 4) % 3 - 1) * 2


def register_center(role, instrument, lower, upper):
    center = ({"melody": 79, "bass": 40, "support": 53, "block_chord": 67,
               "broken_chord": 67}.get(role, (lower + upper) // 2)
              if instrument == "piano" else (lower + upper) // 2)
    return max(lower, min(upper, center))


def phrase_target(gesture, center, phase, motive):
    """Integer semitone target; phase is an exact Fraction in [0,1)."""
    if gesture == "arch":
        lift = 1 - abs(2 * phase - 1)
    elif gesture == "rise":
        lift = 2 * phase - 1
    elif gesture == "fall":
        lift = 1 - 2 * phase
    else:
        lift = 0
    return center + round(5 * lift) + 2 * motive


def selection_key(midis, target, previous, previous_motion, role, chord_pcs, strong):
    """Versioned integer cost and canonical tie-break; no platform floats/RNG."""
    vector = tuple(midis)
    center = sum(vector) // len(vector)
    motion = center - (sum(previous) // len(previous)) if previous else 0
    distance = sum(min(abs(n - p) for p in previous) for n in vector) if previous else 0
    cost = (12 if role == "broken_chord" else 4) * abs(center - target) + 5 * distance
    if previous:
        cost += 9 * max(0, abs(motion) - (7 if role == "bass" else 5)) ** 2
        if abs(previous_motion) >= 7 and motion * previous_motion > 0:
            cost += 18
        if role in {"melody", "broken_chord"} and vector == tuple(previous):
            cost += 10
        if len(vector) > 1:
            cost -= 5 * len(set(vector) & set(previous))
    if role == "melody" and strong:
        cost += 6 * sum(n % 12 not in chord_pcs for n in vector)
    cost += max(0, vector[-1] - vector[0] - 12) * 2
    return cost, vector


def arpeggio_target(midis, center, ordinal):
    """Traverse a compact harmonic voicing rather than repeating a cheap note."""
    pitches = sorted(set(midis))
    groups = [tuple(pitches[i:i + 3]) for i in range(len(pitches) - 2)]
    groups = [g for g in groups if len({p % 12 for p in g}) == 3 and g[-1] - g[0] <= 12]
    if not groups:
        raise ValueError("CONTINUITY_ARPEGGIO_VOICING_CAPACITY")
    selected = min(groups, key=lambda g: (abs(sum(g) // 3 - center), g[-1] - g[0], g))
    return selected[(0, 1, 2, 1)[ordinal % 4]]
