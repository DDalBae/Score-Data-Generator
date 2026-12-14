"""Original event-time phrase construction for the opt-in same-string subset."""
from score_data_generator.core.music_types import WrittenPitch
from score_data_generator.core.notation import signature_alter


def technique_pitch(intent, part, state, setup, phrase, measure_number, ordinal, seed):
    # A four-note cell ascends/departs and returns. It is selected before Note
    # and Event construction; source IDs, durations, and rest planning are not
    # replaced by a later display packet.
    if phrase.register_direction != "none" or phrase.entry_onset:
        raise ValueError("TAB_TECHNIQUE_REGISTER_OR_DELAY_NOT_IMPLEMENTED")
    kinds = intent["tablature"]["techniques"]["kinds"]
    active = sum(n not in phrase.rest_measures for n in range(1, measure_number))
    kind = kinds[active % len(kinds)]
    lower = 1 + (seed + measure_number // 4) % max(1, min(3, setup.max_fret - 3))
    higher = lower + (3 if kind == "slide" else 2)
    pair = (higher, lower) if kind == "pull_off" or kind == "slide" and (seed + active) % 2 else (lower, higher)
    fret = (pair[0], pair[1], pair[1], pair[0])[(ordinal - 1) % 4]
    request=intent['tablature']['techniques']
    if request.get('policy_id')=='same-string-legato-v2':
        for start,kind in zip(request['from_measures'],request['kinds']):
            lower=1+(seed+start//4)%max(1,min(3,setup.max_fret-3));higher=lower+(3 if kind=='slide' else 2)
            first,second=(higher,lower) if kind=='pull_off' else (lower,higher)
            if measure_number==start and ordinal==4:fret=first
            if measure_number==start+1 and ordinal==1:fret=second
    midi = setup.open_midi[0] + setup.capo_fret + fret - part.transposition_semitones
    choices = [WrittenPitch(step, octave, alter) for octave in range(1, 8) for step in "cdefgab"
        for alter in (-1, 0, 1) if WrittenPitch(step, octave, alter).midi == midi]
    if not choices or not part.declared_range.written_min <= midi <= part.declared_range.written_max:
        raise ValueError("TAB_TECHNIQUE_PHRASE_RANGE")
    return min(choices, key=lambda p: (p.alter != signature_alter(p.step, state.key_fifths), abs(p.alter), p.step))
