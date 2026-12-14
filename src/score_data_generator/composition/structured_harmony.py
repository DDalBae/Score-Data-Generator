"""Degree spelling and pre-event chord candidates, not renderer relabeling."""
from dataclasses import dataclass, replace
from fractions import Fraction
from score_data_generator.core.music_types import WrittenPitch
from score_data_generator.core.structured_harmony import DegreeOperation, StructuredHarmony
from score_data_generator.notation.structured_harmony import (
    POLICY, EXTENSIONS_POLICY, extension, recipe_tones,
)


_ABSENT_BASS = object()

def from_recipe(identity, anchor, duration, step, alter, recipe, policy, *, slash,
        bass_degree=_ABSENT_BASS, bass_selection=_ABSENT_BASS):
    policy_id = policy.get("policy_id", POLICY)
    no_chord = recipe["kind"] == "no_chord"
    bass, bass_alter = None, 0
    if bass_selection is not _ABSENT_BASS:
        if slash or bass_degree is not _ABSENT_BASS:
            raise ValueError('HARMONY_BASS_RECIPE_OR_DUPLICATE_AUTHORITY')
        from score_data_generator.notation.harmony_bass import target_for_selection
        bass, bass_alter = target_for_selection(step, alter, recipe, policy_id, bass_selection)
    elif bass_degree is not _ABSENT_BASS:
        if slash:
            raise ValueError('HARMONY_BASS_RECIPE_OR_DUPLICATE_AUTHORITY')
        from score_data_generator.notation.harmony_bass import spelled_degree
        selected_step, selected_alter = spelled_degree(step, alter, recipe, policy_id, bass_degree)
        if bass_degree not in (None, 1):
            bass, bass_alter = selected_step, selected_alter
    elif slash and not no_chord:
        root = WrittenPitch(step, 4, alter)
        for degree, interval in recipe_tones(recipe, policy_id=policy_id):
            if degree == 1: continue
            target = root.diatonic + degree - 1
            natural = WrittenPitch("cdefgab"[target % 7], target // 7)
            offset = root.midi + interval - natural.midi
            if offset in {-1, 0, 1}:
                bass, bass_alter = natural.step, offset
                break
        if bass is None: raise ValueError("STRUCTURED_SLASH_SPELLING_UNAVAILABLE")
    return StructuredHarmony(identity, anchor, duration, None if no_chord else step, 0 if no_chord else alter,
        recipe["quality"], extension(recipe, policy_id=policy_id), bass, bass_alter, display=policy["display"],
        semantic_policy=policy_id, harmony_kind=recipe["kind"],
        degrees=tuple(DegreeOperation(**d) for d in recipe["degrees"]), suffix_convention=policy["suffix_convention"])


def pitch_candidates(part, state, harmony, *, degree=None):
    if harmony.harmony_kind == "no_chord":
        if degree is not None:
            raise ValueError("HARMONY_EXTENSION_NO_CHORD_ATTACK")
        # Only the declared one-voice lead scope admits N.C.; it does not silence melody.
        from .musical_grammar import _pitches
        return _pitches(part, state)
    recipe = {"kind": harmony.harmony_kind, "quality": harmony.quality,
              "degrees": [{"operation": d.operation, "degree": d.degree, "alteration": d.alteration} for d in harmony.degrees]}
    tones = recipe_tones(recipe, policy_id=harmony.semantic_policy)
    if degree is not None:
        if type(degree) is not int or degree not in dict(tones):
            raise ValueError("HARMONY_EXTENSION_ATTACK_DEGREE")
        tones = tuple(row for row in tones if row[0] == degree)
    result = {}
    for octave in range(1, 8):
        root = WrittenPitch(harmony.root_step, octave, harmony.root_alter)
        for compound_degree, interval in tones:
            target = root.diatonic + compound_degree - 1 - part.transposition_diatonic
            natural = WrittenPitch("cdefgab"[target % 7], target // 7)
            midi = root.midi + interval - part.transposition_semitones
            offset = midi - natural.midi
            if (-2 <= offset <= 2 and part.declared_range.written_min <= midi <= part.declared_range.written_max):
                result.setdefault(midi, replace(natural, alter=offset))
    if not result:
        raise ValueError("HARMONY_EXTENSION_ATTACK_REGISTER_EMPTY" if degree is not None
            else "STRUCTURED_CHORD_REGISTER_EMPTY")
    return [result[midi] for midi in sorted(result)]


@dataclass(frozen=True, slots=True)
class ExtensionAttackReservation:
    """Transient source pitch allocation, never a persisted coverage claim."""
    harmony_id: str
    degree: int
    voice_id: str
    measure_number: int
    onset: Fraction
    written_pitch: WrittenPitch
    sounding_midi: int


def extension_attack_reservations(seed, intent, parts, staves, voices, measures,
        states, harmonies, phrase_plan):
    """Reserve the first exact eighth cells before source events materialize.

    The unchanged role generator owns all remaining attacks, bass and melody.
    Compound degree spelling survives octave voicing; enharmonic pitch-class
    membership alone is not an extension-degree witness.
    """
    if intent["harmony"].get("policy_id") != EXTENSIONS_POLICY or intent["texture"] == "melody_harmony":
        return ()
    if type(seed) is not int or intent["texture"] != "broken_chord_bass":
        raise ValueError("HARMONY_EXTENSION_ATTACK_CONTEXT")
    upper = [voice for voice in voices if voice.role == "broken_chord"]
    if len(upper) != 1:
        raise ValueError("HARMONY_EXTENSION_UPPER_VOICE")
    voice = upper[0]
    part = next(part for part in parts if part.part_id == voice.part_id)
    staff = next(staff for staff in staves if staff.staff_id == voice.semantic_staff_id)
    state = next(state for state in states if state.staff_id == staff.staff_id)
    phrase = next(phrase for phrase in phrase_plan.voices if phrase.voice_id == voice.voice_id)
    if part.instrument_id != "piano" or state.clef_shape != "G" or phrase.rest_measures or phrase.entry_onset:
        raise ValueError("HARMONY_EXTENSION_SILENT_OR_UNSUPPORTED_UPPER")
    from .grouped_events import _rng
    center = 67 + _rng(seed, "musical-register-center-v1", voice.voice_id).randrange(-2, 3)
    result, keys = [], set()
    for measure in measures:
        if measure.duration != 1:
            raise ValueError("HARMONY_EXTENSION_EIGHTH_CELL_METER")
        here = [harmony for harmony in harmonies if harmony.anchor.measure_index == measure.number]
        expected_onsets = (Fraction(0), Fraction(1, 2)) if measure.number % 2 == 0 else (Fraction(0),)
        if tuple(harmony.anchor.onset for harmony in here) != expected_onsets:
            raise ValueError("HARMONY_EXTENSION_INTERVAL_CELLS")
        for harmony in here:
            if harmony.semantic_policy != EXTENSIONS_POLICY or harmony.harmony_kind != "chord" \
                    or harmony.duration != Fraction(1, len(here)):
                raise ValueError("HARMONY_EXTENSION_INTERVAL_CELLS")
            recipe = {"kind": harmony.harmony_kind, "quality": harmony.quality,
                "degrees": [{"operation": d.operation, "degree": d.degree, "alteration": d.alteration}
                    for d in harmony.degrees]}
            required = [degree for degree, _ in recipe_tones(recipe, policy_id=EXTENSIONS_POLICY) if degree >= 11]
            if len(required) > 2:
                raise ValueError("HARMONY_EXTENSION_ATTACK_CAPACITY")
            # Full bars have8 attacks; half bars have4. This is a pre-event
            # reservation against those actual role cells, not a later patch.
            attack_count = harmony.duration / Fraction(1, 8)
            if attack_count.denominator != 1 or attack_count < len(required):
                raise ValueError("HARMONY_EXTENSION_ATTACK_CAPACITY")
            for index, degree in enumerate(required):
                onset = harmony.anchor.onset + index * Fraction(1, 8)
                candidates = [pitch for pitch in pitch_candidates(part, state, harmony, degree=degree)
                    if abs(pitch.midi - center) <= 9
                    and part.declared_range.sounding_min <= pitch.midi + part.transposition_semitones
                    <= part.declared_range.sounding_max]
                if not candidates:
                    raise ValueError("HARMONY_EXTENSION_ATTACK_REGISTER_EMPTY")
                pitch = min(candidates, key=lambda p: (abs(p.midi - center), p.midi, p.diatonic, p.alter))
                key = (voice.voice_id, measure.number, onset)
                if key in keys:
                    raise ValueError("HARMONY_EXTENSION_DUPLICATE_ATTACK")
                keys.add(key)
                result.append(ExtensionAttackReservation(harmony.harmony_id, degree, voice.voice_id,
                    measure.number, onset, pitch, pitch.midi + part.transposition_semitones))
    return tuple(result)
