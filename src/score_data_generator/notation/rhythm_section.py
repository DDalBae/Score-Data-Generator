"""Bounded band roles and exact beat cells shared with portable consumers.

Cells describe musical time, never native display pitch. The legacy standalone
kit and declarative ensemble policies retain their own unchanged contracts.
"""
from dataclasses import dataclass, field, replace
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
    phrase_activity: str | None = field(default=None, metadata={'omit_none': True})
    selection_mode: str | None = field(default=None, metadata={'omit_none': True})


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
            if 'selection_mode' in value:
                from .selection_law import normalize_mode
                normalize_mode(value['selection_mode'])
                fields.add('selection_mode')
            if 'phrase_activity' in value:
                if value['phrase_activity'] != 'reduced':
                    raise ValueError('BAND_PHRASE_ACTIVITY')
                fields.add('phrase_activity')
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


def timed_band(value):
    """Only the sectional rhythm owner declares its full notation horizon."""
    return type(value) is dict and value.get('policy_id') == PHRASE_POLICY and 'form_measures' in value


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
    return _sections(policy.form_seed, policy.form_measures, policy.form,
                     mode=policy.selection_mode or mode, independent=bool(policy.selection_mode))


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


def _band_answer_entry(seed, section, atoms, minimum, *, bar, mode='mixed'):
    """Keep every sounding atom, its rank, and the end of the opening gesture."""
    from .strategy_materials import ORDINARY, response_entry
    head = atoms[0]
    if head.rank_offset is None:
        return atoms
    entries = {Fraction(): atoms}
    for delay in ORDINARY:
        if delay > Fraction(1, 4) or (delay / minimum).denominator != 1:
            continue
        # Keep the first release where possible. A short pickup may instead
        # move intact into the next long attack. Never consume a written rest.
        for index, atom in enumerate(atoms[:2]):
            if atom.rank_offset is None:
                break
            remaining = atom.duration - delay
            if remaining >= minimum and remaining in ORDINARY:
                rest = replace(head, duration=delay, rank_offset=None, emphasis=False)
                entries[delay] = (rest, *atoms[:index], replace(atom, duration=remaining),
                                  *atoms[index+1:])
                break
    delay = response_entry(seed, mode, section, entries, ('band_attack', bar))
    return entries[delay]


@lru_cache(maxsize=64)
def band_line_materials(policy, density):
    """One section graph supplies the sung statement and the keyboard answer."""
    from .strategy_materials import _fresh_material, response_entry, transform_atoms
    from .rule_sampling import choose
    from .selection_law import draw, laws_for
    from score_data_generator.contracts.composition_strategy import StrategyMaterialOperation
    if policy.melody_strategy != 'line_first':
        raise ValueError('BAND_MELODY_STRATEGY_REQUIRED')
    length = Fraction(3, 4) if policy.groove == 'compound_backbeat' else Fraction(1)
    unit, max_atoms = {'sparse': (4, 3), 'medium': (8, 5), 'dense': (16, 8)}[density]
    # The pulse grid stays unchanged. A less active line uses fewer
    # material atoms on that grid, before any derivations or expressions.
    if policy.phrase_activity == 'reduced':
        max_atoms = min(max_atoms, 4 if density == 'medium' else 6)
    materials = []
    bars = []
    from .development_arc import pacing
    from .strategy_materials import _completion_problem
    palette = {
        'sparse': ('spare', 'spare', 'punctuated'),
        'medium': ('spare', 'punctuated', 'punctuated', 'flow'),
        'dense': ('spare', 'punctuated', 'flow', 'flow'),
    }[density]
    def feasible(activity):
        _, _, possible = _completion_problem(length, unit, activity, None)
        return any(possible(length, count) for count in range(2, max_atoms+1))
    available = tuple(a for a in palette if feasible(a))
    rate = 'spare'
    for section in _band_sections(policy):
        if section.reference is None:
            if policy.selection_mode:
                law, = laws_for(policy.selection_mode, policy.form_seed, 'band_material',
                                 (section.section_id,))
                rate = pacing(law, ['band', policy.form_seed, 'activity', section.section_id],
                              section.function, available, rate if materials else None)
            atoms = _fresh_material(policy.form_seed, section, length, unit, rate,
                                    max_atoms=max_atoms, mode=policy.selection_mode,
                                    independent=bool(policy.selection_mode)).atoms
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
        change = 1
        if duration > 1:
            change = (response_entry(policy.form_seed, policy.selection_mode or 'mixed', section, range(1, duration), 'band_bar')
                      if policy.form == 'auto' else choose([*key, 'answer'], range(1, duration)))
        for bar in range(section.start_measure, section.end_measure + 1):
            offset = bar - section.start_measure
            speaker = first if offset < change else other
            if offset > change:
                speaker = choose([*key,'extension',bar],players)
            if bar == policy.form_measures and all(name == bars[0][0] for name,_ in bars):
                speaker = players[1-players.index(bars[0][0])]
            answer = atoms
            if offset:
                law, = laws_for(policy.selection_mode or 'context_weighted', policy.form_seed,
                                'band_development', (bar,))
                operation = draw(law, [*key,'development',bar,speaker],
                    ('retrograde','inversion','rotate','identity'),
                    weights=(2,3,2,1) if speaker!=first else (1,1,2,3))
                argument = choose([*key,'phase',bar],range(1,len(atoms))) if operation=='rotate' else 0
                answer = transform_atoms(atoms,(StrategyMaterialOperation(operation,argument),))
                if policy.selection_mode:
                    from .band_development import redevelop
                    answer = redevelop(policy, bar, law, answer, unit)
            if (policy.form == 'auto' and
                    (bars and speaker != bars[-1][0] or not bars and policy.selection_mode)):
                answer = _band_answer_entry(policy.form_seed, section, answer, Fraction(1, unit),
                                            bar=bar, mode=policy.selection_mode or 'mixed')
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
    if policy.selection_mode and speaker == 'piano' and instrument_id == 'voice_soprano':
        from .band_development import backing_line
        return backing_line(policy, bar, atoms)
    return atoms if instrument_id == speaker else ()


def entry_offset(policy, density, instrument_id, voice_role, number, bar):
    '''First attack by the same pre-event owners that allocate the score.'''
    role = role_for_part(instrument_id, number)
    if role is not None:
        return next(at for at, _, rest, _, _ in beat_cells(policy, density, role, bar) if not rest)
    atoms = band_line_bar(policy, density, instrument_id, voice_role, bar)
    if not atoms:
        return Fraction()
    at = Fraction()
    for atom in atoms:
        if atom.rank_offset is not None:
            return at
        at += atom.duration
    raise ValueError('BAND_NO_SOUNDING_ENTRY')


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
    law, = laws_for(policy.selection_mode or 'mixed', policy.form_seed, 'ensemble_support', ((speaker, bar),))
    for start in range(0, ticks, step):
        grid = range(start, start+step)
        # The rhythm engine still owns the bass, kick and the half-bar
        # pulse. In automatic lines a guitar can enter on an actual gap.
        opening = bar == 1 and start == 0 and not policy.selection_mode
        locked = {start} if role != 'guitar' or opening else set()
        if role == 'bass' and ticks-1 in grid and ticks-1 in base:
            locked.add(ticks-1)
        target = len(set(grid).intersection(base))
        lower = max(1, target-1, len(locked))
        extra = density != 'sparse' and policy.phrase_activity != 'reduced'
        upper = min(step, target + int(extra))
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
    from .band_development import answer_pulse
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
        cells = tuple((Fraction(i, 8), Fraction(1, 8), i not in attacks, (), False)
                      for i in range(ticks))
        return answer_pulse(policy, density, measure_number, role, cells)
    if role == "bass":
        starts = [0, 3] if compound else [0, 4]
        if density == "medium":
            starts = [0, 2, 3, 5] if compound else [0, 3, 4, 7]
        elif density == "dense":
            starts = [0, 1, 3, 4, 5] if compound else [0, 2, 4, 6, 7]
        if section == "contrast":
            starts = sorted({0, ticks // 2, ticks - 2, *starts})
        starts = sorted(_phrase_attacks(policy, density, role, measure_number, starts, ticks))
        may_connect = (not policy.selection_mode or measure_number < policy.form_measures
                       and phrase_section(policy, measure_number + 1) != 'break')
        return tuple((Fraction(i, 8), Fraction(j-i, 8), False, (),
                      may_connect and policy.bass_connecting_notes and density != "sparse" and i == ticks-1)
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
    held = set()
    if policy.selection_mode and policy.form == 'auto':
        from .band_development import hat_gaps
        held = hat_gaps(policy, measure_number, density, size, backbeats, subdivision)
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
        if i in held:
            rest = True
        if fill and eighth >= ticks - (3 if compound else 2):
            hits = ["snare" if i % 2 == 0 else "tom"]
            rest = False
        result.append((Fraction(i, subdivision), Fraction(1, subdivision), rest,
                       () if rest else tuple(hits), False))
    from .band_development import hat_trajectory
    return answer_pulse(policy, density, measure_number, role,
                        hat_trajectory(policy, density, measure_number, tuple(result)))
