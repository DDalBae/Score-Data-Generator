"""Existing bounded project profiles; portable numeric authority, no execution imports."""
from types import MappingProxyType

INSTRUMENT_RANGES = MappingProxyType({
    "voice_soprano": (60, 81, 60, 81),  # Bounded synthetic C4-A5, not every singer's compass.
    "piano": (21, 108, 21, 108),  # written min/max, sounding min/max
    "oboe": (58, 91, 58, 91),
    "flute": (60, 96, 60, 96),
    "clarinet_bb": (52, 96, 50, 94),
    "cello": (36, 81, 36, 81),
})
INSTRUMENT_TRANSPOSITIONS = MappingProxyType({
    "voice_soprano": (0, 0),
    "piano": (0, 0), "oboe": (0, 0), "flute": (0, 0),
    "clarinet_bb": (-2, -1), "cello": (0, 0),
})
RANGE_SOURCES = MappingProxyType({
    "voice_soprano": "declared_synthetic_vocal_profile_C4_A5_not_performer_capability",
    "piano": "https://es.yamaha.com/es/musical-instruments/pianos/explore/musical-instrument-guide/piano/trivia/trivia007.html",
    "oboe": "https://www.vsl.co.at/academy/woodwinds/oboe",
    "flute": "https://www.vsl.co.at/academy/woodwinds/concert-flute",
    "clarinet_bb": "https://www.vsl.co.at/academy/woodwinds/clarinet",
    "cello": "https://www.vsl.co.at/academy/strings/cello",
})

# A selected project resource profile, never a claim about every performer.
RESOURCE_PROFILE = 'project-instrument-resources-v1'
PROTECTED_REGISTER_INSTRUMENTS = frozenset(('piano', 'guitar', 'electric_bass'))


def resource_bounds(instrument, *, instrumental=False):
    """One numeric lookup for capabilities and an explicitly selected ensemble.

    Keyboard/fretted ensemble declarations retain their current bounded ranges.
    Explicit narrower declarations are intersected by their existing owners.
    """
    from .instrument_registry import INSTRUMENTS
    if instrument not in INSTRUMENTS:
        raise ValueError('INSTRUMENT_RESOURCE_ID')
    if instrument in INSTRUMENT_RANGES and not (
            instrumental and instrument in PROTECTED_REGISTER_INSTRUMENTS):
        return INSTRUMENT_RANGES[instrument]
    row = INSTRUMENTS[instrument]
    if row[3] is None:
        return None
    low, high = row[3]
    offset = row[4] + 12 * row[6]
    return low, high, low + offset, high + offset


def selected_resource_profile(value):
    """Closed optional declaration field; omission retains its existing profile."""
    if 'range_profile' not in value:
        return False
    if (value.get('policy_id') != 'declarative-instruments-v1'
            or value['range_profile'] != RESOURCE_PROFILE):
        raise ValueError('INSTRUMENT_RESOURCE_PROFILE')
    return True

