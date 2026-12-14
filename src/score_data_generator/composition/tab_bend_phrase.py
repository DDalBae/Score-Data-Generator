"""Choose a fretted lead cell before creating the guitar event."""
from score_data_generator.core.music_types import WrittenPitch
from score_data_generator.core.notation import signature_alter


def requested_position(intent, setup, measure):
    request = intent["tablature"]["bends"]
    number = request["strings"][(measure-1) % len(request["strings"])]
    fret = request["frets"][((measure-1)//len(request["strings"])) % len(request["frets"])]
    if fret > setup.max_fret:
        raise ValueError("TAB_BEND_FRET_SETUP_BUDGET")
    return number, fret


def bend_pitch(intent, part, state, setup, measure):
    number, fret = requested_position(intent, setup, measure)
    sounding = setup.open_midi[number-1]+setup.capo_fret+fret
    written = sounding-part.transposition_semitones
    if not (part.declared_range.written_min <= written <= part.declared_range.written_max
            and part.declared_range.sounding_min <= sounding
            and sounding+max(intent["tablature"]["bends"]["amounts"]) <= part.declared_range.sounding_max):
        raise ValueError("TAB_BEND_SOUNDING_RANGE")
    choices = [WrittenPitch(step, octave, alter) for octave in range(1, 8) for step in "cdefgab"
        for alter in (-1, 0, 1) if WrittenPitch(step, octave, alter).midi == written]
    return min(choices, key=lambda p: (p.alter != signature_alter(p.step, state.key_fifths), abs(p.alter), p.step))
