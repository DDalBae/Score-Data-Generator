"""Pure, explicit pre-event pitch-motion choices shared by allocator and reader.

These finite targets are distribution choices, not a ban on repeated notes or a
claim of musical quality. Candidate spelling, time and ownership stay with the
existing composers and independent readers.
"""
from hashlib import sha256

from .phrase_continuity import selection_key

POLICY = "role-aware-pitch-motion-v1"
BEHAVIORS = {"motivic_melody", "phrase_voicing", "chordal_bass"}
MOTIVES = ((-3, -1, 2, 0), (0, 3, 1, -2), (-2, 1, 4, 0), (2, -1, -3, 1))
OPERATIONS = ("repeat", "partial_substitution", "sequence", "inversion", "response")


def normalize_policy(value):
    if (type(value) is not dict or set(value) != {"policy_id", "variation_seed", "voices"}
            or value.get("policy_id") != POLICY or type(value.get("variation_seed")) is not int
            or not 0 <= value["variation_seed"] <= 15 or type(value.get("voices")) is not list
            or not 1 <= len(value["voices"]) <= 8):
        raise ValueError("PITCH_MOTION_POLICY_FIELDS_OR_VALUE")
    rows = []
    for row in value["voices"]:
        if (type(row) is not dict or set(row) != {"part_id", "voice_id", "behavior"}
                or any(type(row.get(k)) is not str or not row[k] for k in ("part_id", "voice_id"))
                or type(row.get("behavior")) is not str or row["behavior"] not in BEHAVIORS):
            raise ValueError("PITCH_MOTION_VOICE_FIELDS_OR_VALUE")
        rows.append(dict(row))
    if len({(r["part_id"], r["voice_id"]) for r in rows}) != len(rows):
        raise ValueError("PITCH_MOTION_DUPLICATE_VOICE")
    return {"policy_id": POLICY, "variation_seed": value["variation_seed"],
        "voices": sorted(rows, key=lambda r: (r["part_id"], r["voice_id"]))}


def behavior_for(policy, part_id, voice_id):
    if policy is None:
        return None
    return next((r["behavior"] for r in policy["voices"]
        if (r["part_id"], r["voice_id"]) == (part_id, voice_id)), None)


def check_context(family, intent):
    if 'pitch_motion' not in intent:
        return
    policy = normalize_policy(intent['pitch_motion'])
    if type(intent.get('composition')) is not dict or intent['composition'].get('policy_id') != 'composable-music-v1':
        raise ValueError('PITCH_MOTION_COMPOSABLE_REQUIRED')
    selected = {r['behavior'] for r in policy['voices']}
    grammar = intent.get('grammar', {})
    if type(grammar) is not dict:
        raise ValueError('PITCH_MOTION_PLANNED_GRAMMAR_REQUIRED')
    if family == 'piano_grand_staff':
        if selected - {'motivic_melody', 'phrase_voicing'} or type(intent.get('voicing')) is not dict or intent['voicing'].get('policy_id') != 'spelled-four-note-voicing-v1' or (type(intent.get('polyphony')) is not dict) or (intent['polyphony'].get('policy_id') != 'grouped-piano-accompaniment-v2') or (type(grammar.get('continuity')) is not dict) or (grammar.get('continuity', {}).get('policy_id') != 'role-aware-phrase-continuity-v3') or (grammar.get('continuity', {}).get('register_radius') != 12) or ('piano_layout' in intent):
            raise ValueError('PITCH_MOTION_GROUPED_VOICING_CONTEXT')
    elif family == 'ensemble_score_bounded':
        if selected != {'chordal_bass'} or 'part_rhythm_plan' not in grammar or 'instrumentation' not in intent or ('polyphony' in intent) or ('continuity' in grammar):
            raise ValueError('PITCH_MOTION_INSTRUMENTAL_BASS_CONTEXT')
        if 'harmony_bass' in intent or intent.get('harmony', {}).get('slash_bass') or 'rhythm_section' in intent:
            raise ValueError('PITCH_MOTION_FIXED_BASS_CONFLICT')
    else:
        raise ValueError('PITCH_MOTION_FAMILY_NOT_IMPLEMENTED')
    if set(intent) & {'tablature', 'ensemble_interaction'} or 'relation:tie' in grammar.get('rhythm_targets', ()):
        raise ValueError('PITCH_MOTION_COMPONENT_NOT_IMPLEMENTED')


def validate_targets(policy, voices, parts):
    policy = normalize_policy(policy)
    by_voice = {(v.part_id, v.voice_id): v for v in voices}
    by_part = {p.part_id: p for p in parts}
    if len(by_voice) != len(voices) or len(by_part) != len(parts):
        raise ValueError("PITCH_MOTION_TOPOLOGY_MEMBERSHIP")
    roles = {"motivic_melody": "melody", "phrase_voicing": "broken_chord", "chordal_bass": "bass"}
    for row in policy["voices"]:
        voice = by_voice.get((row["part_id"], row["voice_id"]))
        part = by_part.get(row["part_id"])
        if (voice is None or part is None or part.sound_kind != "pitched"
                or part.declared_range is None or voice.role != roles[row["behavior"]]):
            raise ValueError("PITCH_MOTION_TARGET_ROLE_OR_MEMBERSHIP")
        if row["behavior"] == "chordal_bass":
            if (part.instrument_id == "piano" or len([v for v in voices if v.part_id == part.part_id]) != 1):
                raise ValueError("PITCH_MOTION_MONOPHONIC_BASS_REQUIRED")
        elif part.instrument_id != "piano":
            raise ValueError("PITCH_MOTION_PIANO_TARGET_REQUIRED")


def _number(seed, policy, voice_id, domain, *context):
    if type(seed) is not int or seed < 0:
        raise ValueError("PITCH_MOTION_SOURCE_SEED")
    # No full selector, renderer, view, source identity or another voice enters
    # this stream. Adding companion voicing therefore leaves melody identical.
    raw = ":".join(map(str, (seed, POLICY, policy["variation_seed"], voice_id, domain, *context)))
    return int.from_bytes(sha256(raw.encode("utf-8")).digest()[:8], "big")


def melody_descriptor(seed, policy, voice_id, phrase_start, ordinal, center_midi):
    theme = MOTIVES[_number(seed, policy, voice_id, "motive") % len(MOTIVES)]
    number = _number(seed, policy, voice_id, "phrase", phrase_start)
    operation = OPERATIONS[number % len(OPERATIONS)]
    values = theme
    if operation == "partial_substitution":
        values = (*theme[:3], theme[1])
    elif operation == "sequence":
        shift = 1 if number // len(OPERATIONS) % 2 else -1
        values = tuple(d + shift for d in theme)
    elif operation == "inversion":
        values = tuple(-d for d in theme)
    elif operation == "response":
        values = tuple(-d for d in reversed(theme))
    degree = values[ordinal % len(values)]
    return {"operation": operation, "motive": theme, "degree_offset": degree,
        "target_midi": center_midi + 2 * degree}


def melody_selection_key(midis, target, previous, previous_motion, chord_pcs, strong, history):
    vector = tuple(midis)
    cost, _ = selection_key(vector, target, previous, previous_motion, "melody", chord_pcs, strong)
    cost += 12 * abs(sum(vector) // len(vector) - target)
    recent = tuple(tuple(r) for r in history)[-4:]
    run = 0
    for old in reversed(recent):
        if old != vector:
            break
        run += 1
    cost += 12 * run
    # Penalize an immediately copied short contour finitely. A singleton legal
    # domain still succeeds; cadence/forced-pitch constraints remain stronger.
    centers = tuple(sum(r) // len(r) for r in (*recent, vector))
    intervals = tuple(b - a for a, b in zip(centers, centers[1:]))
    if len(intervals) >= 4 and intervals[-4:-2] == intervals[-2:]:
        cost += 12
    return cost, vector


def voicing_descriptor(seed, policy, voice_id, phrase_start, harmony_index, degrees):
    choices = tuple(sorted(degrees))
    if len(choices) != 4 or len(set(choices)) != 4:
        raise ValueError("PITCH_MOTION_VOICING_DEGREES")
    number = _number(seed, policy, voice_id, "voicing", phrase_start, harmony_index)
    return {"operation": "phrase_inversion", "preferred_degree": choices[number % 4]}


def voicing_selection_key(choice, close_bottom_degree, preferred_degree, stable_choice):
    return (int(stable_choice is not None and tuple(choice) != tuple(stable_choice)),
        int(close_bottom_degree != preferred_degree))


def bass_descriptor(seed, policy, voice_id, phrase_start, harmony_index, attack_index, member_count):
    if type(member_count) is not int or member_count < 1 or attack_index < 0:
        raise ValueError("PITCH_MOTION_BASS_MEMBER_CAPACITY")
    patterns = ((1, 2, 1, 0), (2, 1, 2, 0), (1, 2, 0, 2))
    pattern = patterns[_number(seed, policy, voice_id, "bass", phrase_start, harmony_index) % len(patterns)]
    return {"operation": "chord_member_response", "member_index": pattern[max(0, attack_index - 1) % 4] % member_count}


def bass_selection_key(pitch, target_pc, previous_midi, center):
    midi, diatonic, alter = pitch
    distance = abs(midi - previous_midi) if previous_midi is not None else abs(midi - center)
    cost = 5 * distance + 7 * max(0, distance - 7) ** 2 + abs(midi - center)
    return int(midi % 12 != target_pc), cost, midi, diatonic, alter
