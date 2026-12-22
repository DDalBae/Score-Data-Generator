"""Bounded band roles and exact beat cells shared with portable consumers.

Cells describe musical time, never native display pitch. The legacy standalone
kit and declarative ensemble policies retain their own unchanged contracts.
"""
from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache

POLICY = "band-rhythm-section-v1"
PHRASE_POLICY = "band-rhythm-section-v2"
INSTRUMENT_POLICY = "declarative-instruments-v2"


@dataclass(frozen=True, slots=True)
class RhythmSectionPolicy:
    policy_id: str
    groove: str
    fill_every_measures: int
    bass_connecting_notes: bool
    form: str | None = field(default=None, metadata={'omit_none': True})
    form_seed: int | None = field(default=None, metadata={'omit_none': True})
    form_measures: int | None = field(default=None, metadata={'omit_none': True})
    melody_strategy: str | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class RhythmSectionPlan:
    policy: RhythmSectionPolicy
    density: str
    guitar_part_id: str
    bass_part_id: str
    drum_part_id: str
    fill_measures: tuple[int, ...]


def normalize_rhythm_section(value, *, instrumentation=None, meter=None):
    fields = {"policy_id", "groove", "fill_every_measures", "bass_connecting_notes"}
    form_fields = {"form", "form_seed", "form_measures"}
    if type(value) is dict and set(value) & form_fields:
        from .composition_strategy import FORMS
        if (not form_fields <= set(value) or value.get('policy_id') != PHRASE_POLICY
                or value['form'] not in FORMS or type(value['form_seed']) is not int
                or not 0 <= value['form_seed'] < 2 ** 63 or type(value['form_measures']) is not int
                or not 8 <= value['form_measures'] <= 32):
            raise ValueError('RHYTHM_SECTION_FORM')
        fields |= form_fields
        if 'melody_strategy' in value:
            if value['melody_strategy'] != 'line_first':
                raise ValueError('BAND_MELODY_STRATEGY')
            fields.add('melody_strategy')
    if type(value) is not dict or set(value) - fields or value.get("policy_id") not in {POLICY, PHRASE_POLICY}:
        raise ValueError("RHYTHM_SECTION_POLICY_FIELDS")
    row = {"groove": "straight_backbeat", "fill_every_measures": 4,
           "bass_connecting_notes": True, **value}
    expected_meter = {"straight_backbeat": (4, 4), "compound_backbeat": (6, 8)}
    if (row["groove"] not in expected_meter or type(row["fill_every_measures"]) is not int
            or row["fill_every_measures"] not in {2, 4, 8}
            or type(row["bass_connecting_notes"]) is not bool
            or meter is not None and tuple(meter) != expected_meter[row["groove"]]):
        raise ValueError("RHYTHM_SECTION_GROOVE_OR_METER")
    if instrumentation is not None and (instrumentation["policy_id"] != INSTRUMENT_POLICY
            or instrumentation["preset"] != "rock_pop_fullkit"):
        raise ValueError("RHYTHM_SECTION_REQUIRES_FULL_KIT_BAND")
    return row


def rhythm_section_plan(value, density, parts, measure_count):
    policy = RhythmSectionPolicy(**normalize_rhythm_section(value))
    if policy.form is not None and policy.form_measures != measure_count:
        raise ValueError('RHYTHM_SECTION_FORM_MEASURES')
    if density not in {"sparse", "medium", "dense"}:
        raise ValueError("RHYTHM_SECTION_DENSITY")
    lookup = {p.instrument_id: p.part_id for p in parts}
    return RhythmSectionPlan(policy, density, lookup["guitar"], lookup["electric_bass"],
        lookup["drumset"], fill_measures(policy, measure_count))


def validate_band_document(intent, family):
    value = normalize_rhythm_section(intent['rhythm_section'], instrumentation=intent['instrumentation'],
                                    meter=(intent['meter_count'], intent['meter_unit']))
    if (family != 'ensemble_score_bounded' or value.get('form_measures') != intent['measure_count']
        or not value.get('form') or intent['instrumentation'].get('preset') != 'rock_pop_fullkit'):
        raise ValueError('BAND_DOCUMENT_SOURCE_LENGTH')


def band_document_source(source):
    policy = (source.get('rhythm_section') or {}).get('policy', {})
    return (source.get('family') == 'ensemble_score_bounded'
        and (source.get('instrumentation') or {}).get('preset') == 'rock_pop_fullkit'
        and policy.get('policy_id') == PHRASE_POLICY and policy.get('form_measures') == len(source['measures'])
        and policy.get('form') is not None)


def _band_sections(policy):
    # The accompaniment and the two speakers must use exactly the same graph.
    # Only the automatic line request owns the choice of an earlier idea.
    from .strategy_materials import _sections
    mode = 'mixed' if policy.form == 'auto' and policy.melody_strategy == 'line_first' else None
    return _sections(policy.form_seed, policy.form_measures, policy.form, mode=mode)


@lru_cache(maxsize=64)
def _form_bars(policy):
    from .rule_sampling import choose
    seed = policy.form_seed
    sections = _band_sections(policy)
    result = []
    for section in sections:
        role = {'statement': 'verse', 'return': 'return'}.get(section.function, 'contrast')
        count = section.end_measure - section.start_measure + 1
        for offset in range(count):
            options = [role]
            if offset == count - 1 and count > 1:
                options.append('fill')
            if 0 < offset < count - 1 and role == 'contrast':
                options.append('break')
            result.append(choose(['band_section', seed, section.section_id, offset], tuple(options)))
    return tuple(result)


@lru_cache(maxsize=64)
def band_line_materials(policy, density):
    """One section graph supplies the sung statement and the keyboard answer."""
    from .strategy_materials import _fresh_material, transform_atoms
    from .rule_sampling import choose
    from score_data_generator.contracts.composition_strategy import StrategyMaterialOperation
    if policy.melody_strategy != 'line_first':
        raise ValueError('BAND_MELODY_STRATEGY_REQUIRED')
    length = Fraction(3, 4) if policy.groove == 'compound_backbeat' else Fraction(1)
    unit, max_atoms = {'sparse': (4, 3), 'medium': (8, 5), 'dense': (16, 8)}[density]
    materials = []
    bars = []
    for section in _band_sections(policy):
        if section.reference is None:
            atoms = _fresh_material(policy.form_seed, section, length, unit, 'spare',
                                    max_atoms=max_atoms).atoms
        else:
            parent = materials[section.reference]
            argument = 1 if section.transformation == 'rotate' else 0
            atoms = transform_atoms(parent, (StrategyMaterialOperation(section.transformation, argument),))
        materials.append(atoms)
        # Share a section clock with the bass, kit and guitar. Draw the
        # opening player and the handoff time before resolving any pitches.
        players = ('voice_soprano', 'piano')
        key = ['band_exchange', policy.form_seed, section.section_id]
        first = choose([*key, 'statement'], players)
        other = players[1-players.index(first)]
        duration = section.end_measure-section.start_measure+1
        change = choose([*key,'answer'], range(1,duration)) if duration>1 else 1
        for bar in range(section.start_measure, section.end_measure + 1):
            offset = bar - section.start_measure
            speaker = first if offset < change else other
            if offset > change:
                speaker = choose([*key,'extension',bar],players)
            if bar == policy.form_measures and all(name == bars[0][0] for name,_ in bars):
                speaker = players[1-players.index(bars[0][0])]
            answer = atoms
            if offset:
                operation = choose([*key,'development',bar,speaker],
                    ('retrograde','inversion','rotate','identity'),
                    weights=(2,3,2,1) if speaker!=first else (1,1,2,3))
                argument = choose([*key,'phase',bar],range(1,len(atoms))) if operation=='rotate' else 0
                answer = transform_atoms(atoms,(StrategyMaterialOperation(operation,argument),))
            bars.append((speaker, answer))
    return tuple(bars)


def phrase_section(policy, measure_number):
    """A declared eight-bar verse, contrast, fill, break and return form."""
    if policy.policy_id != PHRASE_POLICY:
        return "groove"
    if policy.form is not None:
        if not 1 <= measure_number <= policy.form_measures:
            raise ValueError('RHYTHM_SECTION_FORM_MEASURES')
        return _form_bars(policy)[measure_number - 1]
    return ("verse", "verse", "contrast", "contrast", "fill", "break",
            "return", "return")[(measure_number - 1) % 8]


def band_line_bar(policy, density, instrument_id, voice_role, bar):
    if policy.melody_strategy is None or voice_role == 'bass':
        return ()
    speaker, atoms = band_line_materials(policy, density)[bar - 1]
    return atoms if instrument_id == speaker else ()


def line_pitch_ranks(atoms, legal_pitches, center):
    """Select a single register anchor with room for every relative interval."""
    offsets = [a.rank_offset for a in atoms if a.rank_offset is not None]
    domain = sorted(set(legal_pitches))
    feasible = range(max(0, -min(offsets)), min(len(domain), len(domain) - max(offsets)))
    if not feasible:
        raise ValueError('BAND_LINE_REGISTER_AND_CONTOUR')
    anchor = min(feasible, key=lambda i: (abs(domain[i] - center), i))
    return tuple(None if a.rank_offset is None else domain[anchor + a.rank_offset] for a in atoms)


def fill_measures(policy, measure_count):
    return tuple(n for n in range(1, measure_count + 1)
                 if phrase_section(policy, n) != "break" and
                 (n % policy.fill_every_measures == 0 or phrase_section(policy, n) == "fill"))


def role_for_part(instrument, voice_number):
    return {"guitar": "guitar", "electric_bass": "bass", "drumset":
            "kit_upper" if voice_number == 1 else "kit_lower"}.get(instrument)


def _speaker_accents(atoms):
    """Exact eighth positions, without moving sixteenths onto nearby attacks."""
    accents = set()
    pos = Fraction()
    for atom in atoms:
        if atom.rank_offset is not None:
            accents.add(pos * 8)
        pos += atom.duration
    return accents


def _phrase_attacks(policy, density, role, bar, base, ticks):
    """Choose a response to the actual speaker, on the existing eighth grid.

    Each half-bar is a quarter pair or a dotted quarter. One free vote is
    a complete attack set for that half, subject to its anchors. The bass
    retains the approach to the next harmony; gaps never exceed four ticks.
    """
    if policy.form != 'auto' or policy.melody_strategy != 'line_first':
        return base
    from itertools import combinations
    from .selection_law import draw, laws_for

    materials = band_line_materials(policy, density)
    speaker, atoms = materials[bar-1]
    line = _speaker_accents(atoms)
    # At a handoff, let bass, kick or guitar recall actual attacks of the
    # preceding player in gaps left by the new one. The pulse anchors stay
    # fixed. A free draw on this bar retains all complete half-bar choices.
    echoes = set()
    relay = None
    if bar > 1 and materials[bar-2][0] != speaker:
        echoes = _speaker_accents(materials[bar-2][1]) - line
        if echoes:
            relay = draw('free', ['band_relay', policy.form_seed, speaker, bar],
                         ('guitar', 'bass', 'kit_lower'))
    step = ticks//2
    result = set()
    law, = laws_for('mixed', policy.form_seed, 'ensemble_support', ((speaker, bar),))
    for start in range(0, ticks, step):
        grid = range(start, start+step)
        # The full-kit contract declares the first pitched entry at zero.
        opening = bar == 1 and start == 0
        locked = {start} if role != 'guitar' or opening else set()
        if role == 'bass' and ticks-1 in grid and ticks-1 in base:
            locked.add(ticks-1)
        target = len(set(grid).intersection(base))
        lower = max(1, target-1, len(locked))
        upper = min(step, target + int(density != 'sparse'))
        choices = [row for size in range(lower, upper+1)
                   for row in combinations(grid, size) if locked.issubset(row)]
        # Guitar answers the voice in the gaps. Bass and kick support
        # the melodic accents, with a preference for the groove's pulse.
        def cost(row):
            overlap = sum(t in line for t in row)
            conflict = overlap if role == 'guitar' else len(row)-overlap
            answer = sum(t in echoes for t in row)
            return (6*abs(len(row)-target) + 3*conflict + len(set(row).difference(base))
                    + (-7 if relay == role else 2) * answer)

        result.update(draw(law, ['band_support', policy.form_seed, bar, speaker, role, start],
                           choices, costs=[cost(row) for row in choices]))
    return result


def beat_cells(policy, density, role, measure_number):
    """(onset, duration, rest, hit instruments, connecting bass) in whole notes.

    Bass and comping use different sustain/rest patterns. Two kit voices share
    the same exact beat domain; upper backbeats are simultaneous hat/snare hits.
    """
    compound = policy.groove == "compound_backbeat"
    ticks = 6 if compound else 8
    section = phrase_section(policy, measure_number)
    if section == "break":
        return ((Fraction(0), Fraction(ticks, 8), True, (), False),)
    fill = measure_number % policy.fill_every_measures == 0 or section == "fill"
    if role == "guitar":
        attacks = ({0, 3} if compound else {0, 4}) if density == "sparse" else (
            {0, 2, 3, 5} if compound else {0, 3, 4, 7})
        if density == "dense":
            attacks = set(range(ticks)) - ({1} if compound else {2, 6})
        if section == "contrast":
            attacks = {(i + 1) % ticks for i in attacks}
        elif section == "return":
            attacks = attacks | {ticks - 1}
        attacks = _phrase_attacks(policy, density, role, measure_number, attacks, ticks)
        return tuple((Fraction(i, 8), Fraction(1, 8), i not in attacks, (), False)
                     for i in range(ticks))
    if role == "bass":
        starts = [0, 3] if compound else [0, 4]
        if density == "medium":
            starts = [0, 2, 3, 5] if compound else [0, 3, 4, 7]
        elif density == "dense":
            starts = [0, 1, 3, 4, 5] if compound else [0, 2, 4, 6, 7]
        if section == "contrast":
            starts = sorted({0, ticks // 2, ticks - 2, *starts})
        starts = sorted(_phrase_attacks(policy, density, role, measure_number, starts, ticks))
        return tuple((Fraction(i, 8), Fraction(j-i, 8), False, (),
                      policy.bass_connecting_notes and density != "sparse" and i == ticks-1)
                     for i, j in zip(starts, starts[1:] + [ticks]))
    if role == "kit_lower":
        attacks = {0, 3} if compound else {0, 4}
        if density != "sparse":
            attacks |= {5} if compound else {3, 7}
        if section == "contrast":
            attacks |= {2} if compound else {5}
        attacks = _phrase_attacks(policy, density, role, measure_number, attacks, ticks)
        return tuple((Fraction(i, 8), Fraction(1, 8), i not in attacks,
                      ("kick",) if i in attacks else (), False) for i in range(ticks))
    if role != "kit_upper":
        raise ValueError("RHYTHM_SECTION_ROLE")
    subdivision = 16 if density == "dense" else 8
    size = ticks * subdivision // 8
    backbeats = {3} if compound else {2, 6}
    result = []
    for i in range(size):
        eighth = Fraction(i * 8, subdivision)
        rest = density == "sparse" and eighth not in ({0, 3, 5} if compound else {0, 2, 4, 6})
        hits = ["closed_hi_hat"]
        if eighth == 0 and measure_number % policy.fill_every_measures == 1:
            hits = ["cymbal"]
        if section == "return" and eighth == 0:
            hits = ["cymbal"]
        if eighth in backbeats:
            hits.append("snare")
        if fill and eighth >= ticks - (3 if compound else 2):
            hits = ["snare" if i % 2 == 0 else "tom"]
            rest = False
        result.append((Fraction(i, subdivision), Fraction(1, subdivision), rest,
                       () if rest else tuple(hits), False))
    return tuple(result)
