"""Pure declarative instrument vocabulary shared by producer and portable reader."""
from types import MappingProxyType

POLICY = "declarative-instruments-v1"
POLICY_V2 = "declarative-instruments-v2"
MAX_ENSEMBLE_PARTS = 12


def initial_clef(instrument_id, *, one_line_unpitched=False):
    shape = INSTRUMENTS[instrument_id][7]
    if one_line_unpitched and instrument_id != 'snare':
        raise ValueError('INSTRUMENT_ONE_LINE_SNARE_ONLY')
    return shape, {'G': 2, 'F': 4, 'C': 3, 'perc': 1 if one_line_unpitched else 3}[shape]


def valid_role(instrument, role):
    """The existing declaration rule, shared without importing the Score codec."""
    row = INSTRUMENTS[instrument]
    section, bounds = row[2:4]
    return (role in {"melody", "support", "bass", "block_chord", "broken_chord", "vocal_melody", "rhythm"}
        and not (role in {"block_chord", "broken_chord"} and instrument not in {"guitar", "piano"})
        and not (role == "vocal_melody" and section != "vocal")
        and not (role == "rhythm" and bounds is not None)
        and not (bounds is None and role != "rhythm"))

# Zero-based General MIDI program numbers for the source-timed preview subset.
# Instrument identity/range/transposition remains governed by INSTRUMENTS.
GM_PROGRAMS = MappingProxyType({'piano':0,'flute':73,'clarinet_bb':71,'cello':42,'marimba':12})
ENSEMBLE_GM_PROGRAMS = MappingProxyType({
    **GM_PROGRAMS, 'oboe': 68, 'bassoon': 70, 'alto_sax_eb': 65,
    'trumpet_bb': 56, 'horn_f': 60, 'violin': 40, 'viola': 41, 'double_bass': 43,
    'guitar': 24, 'electric_bass': 33, 'voice_soprano': 52, 'voice_alto': 52,
    'voice_tenor': 52, 'voice_bass': 52,
})


def performance_programs(source):
    """The explicit metric-chain lead uses the existing oboe source identity."""
    from .rule_sampling import selected
    if selected(source.get('score_variation')):
        return MappingProxyType({**GM_PROGRAMS, 'violin': 40, 'viola': 41, 'guitar': 24,
            'oboe': 68, 'trumpet_bb': 56, 'horn_f': 60, 'alto_sax_eb': 65})
    if (source.get('beat_repeats', {}).get('policy', {}).get('policy_id') == 'previous-beat-repeat-v2'
            or source.get('navigation', {}).get('policy_id') == 'bounded-score-navigation-v3'):
        return MappingProxyType({**GM_PROGRAMS, 'oboe': 68})
    return GM_PROGRAMS

# label, abbreviation, section, written bounds, chromatic, diatonic, octave, clef
INSTRUMENTS = MappingProxyType({
    "flute": ("Flute", "Fl.", "woodwind", (67, 86), 0, 0, 0, "G"),
    "oboe": ("Oboe", "Ob.", "woodwind", (60, 81), 0, 0, 0, "G"),
    "bassoon": ("Bassoon", "Bsn.", "woodwind", (40, 62), 0, 0, 0, "F"),
    "clarinet_bb": ("Clarinet in B-flat", "Cl.", "woodwind", (60, 81), -2, -1, 0, "G"),
    "alto_sax_eb": ("Alto sax in E-flat", "A. Sax.", "woodwind", (60, 81), -9, -5, 0, "G"),
    "trumpet_bb": ("Trumpet in B-flat", "Tpt.", "brass", (60, 79), -2, -1, 0, "G"),
    "horn_f": ("Horn in F", "Hn.", "brass", (55, 77), -7, -4, 0, "G"),
    "violin": ("Violin", "Vln.", "strings", (60, 84), 0, 0, 0, "G"),
    "viola": ("Viola", "Vla.", "strings", (48, 72), 0, 0, 0, "C"),
    "cello": ("Violoncello", "Vc.", "strings", (40, 64), 0, 0, 0, "F"),
    # Project tessitura for ordinary orchestral double bass; written one octave above concert.
    "double_bass": ("Double bass", "Cb.", "strings", (40, 67), 0, 0, -1, "F"),
    "voice_soprano": ("Voice", "V.", "vocal", (60, 81), 0, 0, 0, "G"),
    "voice_alto": ("Alto", "A.", "vocal", (55, 74), 0, 0, 0, "G"),
    "voice_tenor": ("Tenor", "T.", "vocal", (48, 69), 0, 0, 0, "F"),
    "voice_bass": ("Bass", "B.", "vocal", (40, 64), 0, 0, 0, "F"),
    "guitar": ("Guitar", "Gtr.", "plucked_strings", (52, 88), 0, 0, -1, "G"),
    "electric_bass": ("Electric bass", "Bass", "plucked_strings", (40, 67), 0, 0, -1, "F"),
    "piano": ("Piano", "Pno.", "keyboard", (36, 84), 0, 0, 0, "G"),
    "drumset": ("Drum kit", "Dr.", "unpitched_percussion", None, 0, 0, 0, "perc"),
    "snare": ("Snare drum", "S.D.", "unpitched_percussion", None, 0, 0, 0, "perc"),
    "marimba": ("Marimba", "Mar.", "pitched_percussion", (48, 84), 0, 0, 0, "G"),
})
PRESETS = MappingProxyType({
    "woodwind_quintet": ("flute", "oboe", "clarinet_bb", "horn_f", "bassoon"),
    "mixed_chamber_eight": ("flute", "clarinet_bb", "horn_f", "violin", "violin", "viola", "cello", "snare"),
    "chamber_orchestra_twelve": ("flute", "oboe", "clarinet_bb", "bassoon", "horn_f",
        "trumpet_bb", "violin", "violin", "viola", "cello", "double_bass", "snare"),
    "chamber_orchestra": ("flute", "horn_f", "violin", "viola", "cello", "snare"),
    "concert_band": ("flute", "clarinet_bb", "alto_sax_eb", "trumpet_bb", "horn_f", "snare"),
    "rock_pop_fullkit": ("voice_soprano", "guitar", "electric_bass", "piano", "drumset"),
    "rock_pop_band": ("voice_soprano", "guitar", "electric_bass", "piano", "snare"),
    "guitar_solo": ("guitar",), "bass_solo": ("electric_bass",),
})

