"""Portable pre-event two-voice groove plans using the common phrase streams."""
from dataclasses import dataclass, asdict
from fractions import Fraction

from .phrase_distribution import normalize_policy as phrase_policy, stream

POLICY = 'phrase-aware-drum-grooves-v1'
ALGORITHM = 'two-voice-phrase-groove-cells-v1'
EXCHANGE = 'kit-rhythm-handoff-v1'


def require(ok, reason):
    if not ok:
        raise ValueError('PERCUSSION_GROOVE_' + reason)


def selected(value):
    return type(value) is dict and value.get('policy_id') == POLICY


def normalize(value):
    require(type(value) is dict and set(value) == {'policy_id', 'phrase_distribution',
        'sticking', 'measured_roll', 'toms'} | ({'grace_plan'} if 'grace_plan' in value else set())
        | ({'technique_plan'} if 'technique_plan' in value else set())
        | ({'phrase_response'} if 'phrase_response' in value else set()), 'FIELDS')
    if 'phrase_response' in value:
        require(value['phrase_response'] == EXCHANGE, 'PHRASE_RESPONSE_POLICY')
    require(selected(value) and value['sticking'] is False and value['measured_roll'] is False
        and type(value['toms']) is bool, 'BOUNDED_TECHNIQUES')
    result = {**value, 'phrase_distribution': phrase_policy(value['phrase_distribution'])}
    if 'grace_plan' in value:
        from .percussion_grace import normalize as grace_policy
        result['grace_plan'] = grace_policy(value['grace_plan'])
    if 'technique_plan' in value:
        from .percussion_techniques import normalize as technique_policy
        result['technique_plan'] = technique_policy(value['technique_plan'])
    return result


def context(spec, family, count, meter, repeats=None):
    spec = normalize(spec)
    require(family == 'drumset' and count == 8 and tuple(meter) in {(4, 4), (6, 8)}, 'CONTEXT')
    if repeats is not None:
        from .measure_repeats import normalize_policy, selected_v3, repeat_occurrences
        repeats = normalize_policy(repeats, count)
        require(selected_v3(repeats), 'REPEAT_REQUIRES_PART_V3')
        protected = {n for row in repeat_occurrences(repeats)
            for key in ('source_measures', 'target_measures') for n in row[key]}
        require(all(r['measure_index'] not in protected
            for r in spec.get('grace_plan', {}).get('occurrences', [])), 'GRACE_REPEAT_BARRIER')
        require(all(r['measure_index'] not in protected
            for r in spec.get('technique_plan', {}).get('occurrences', [])), 'TECHNIQUE_REPEAT_BARRIER')
    return spec


@dataclass(frozen=True, slots=True)
class GrooveCell:
    base: int
    instruments: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GrooveBar:
    measure_index: int
    voice_id: str
    section: str
    copied_from_measure: int | None
    cells: tuple[GrooveCell, ...]


def _cells(seed, selection, meter, voice, number, toms):
    """Role skeleton first; a local stream chooses bounded offbeats and fills."""
    data = stream(seed, selection, 'part_1', voice, 'groove:' + str(number))
    compound = tuple(meter) == (6, 8)
    pulses = 6 if compound else 8
    upper = voice == 'voice_1_1'
    if number == 8:
        bases = (4, 8, 4, 8) if compound else (4, 4, 8, 8, 4)
        names = [('snare',) if upper else ('kick',), (),
            ('cymbal',) if upper else ('kick',), ()]
        if not compound:
            names.append(())
        return tuple(GrooveCell(b, n) for b, n in zip(bases, names, strict=True))
    if number == 7 and upper:
        # The first snare attack remains an eligible existing flam anchor.
        bases = (16,) * (6 if compound else 8) + (8,) * (3 if compound else 4)
        names = [('snare',) if i == 0 or i % 4 in {0, 3} else
            (('tom',) if toms else ('snare',)) for i in range(len(bases))]
        names[-1] = ()
        return tuple(GrooveCell(b, n) for b, n in zip(bases, names, strict=True))
    if not upper:
        # Kick has its own stream and rests, including attacks between pulses.
        off = 1 + data[0] % (pulses - 2)
        attacks = {0, 2, 3, 5} if compound else {0, 3, 4, 6}
        if number not in {1, 2}:
            attacks = {0, off, pulses // 2, pulses - 1}
        return tuple(GrooveCell(8, ('kick',) if i in attacks else ()) for i in range(pulses))
    backbeat = {3} if compound else {2, 6}
    cells = [GrooveCell(8, ('closed_hi_hat', 'snare') if i in backbeat
        else ('closed_hi_hat',)) for i in range(pulses)]
    if number % 2 == 0 or number >= 5:
        at = (data[1] % (pulses - 2)) + 1
        if selection['level'] == 'detailed':
            cells[at:at + 1] = [GrooveCell(16, ('closed_hi_hat',)), GrooveCell(16, ('snare',))]
        cells[-1] = GrooveCell(8, ('open_hi_hat',) if data[2] % 2 else ())
    return tuple(cells)


def _controlled_cells(selection,meter,voice,number,toms):
    from .rule_sampling import selected as rule_selected
    if rule_selected(selection):
        return _sampled_cells(selection, meter, voice, number, toms)
    from .score_variation import stream,sections
    section=next(s for s in sections(selection,'kit',8) if s['start_measure']<=number<s['start_measure']+s['measure_count'])
    root='s1' if section['function']=='return' else section['section_id']
    local=number-section['start_measure']
    rank=stream(selection,'kit',8,'rhythm',voice,root,local)
    activity=stream(selection,'kit',8,'activity',voice,root,local)%4
    pulses=int(Fraction(*meter)*8);upper=voice=='voice_1_1'
    from .difficulty import selected, grade
    difficulty = grade(selection) if selected(selection) else None
    from .variation_context import part_complexity
    developed = part_complexity(selection) and difficulty == 5
    if developed and number == 8:
        bases = (4,8,4,8) if tuple(meter) == (6,8) else (4,4,8,8,4)
        return tuple(GrooveCell(b, ('snare',) if upper and i == 0 else
            ('kick',) if not upper and i == 0 else ()) for i,b in enumerate(bases))
    result=[]
    for i in range(pulses):
        fill=upper and number==7
        split=fill and i<pulses//2 or selection['level']=='detailed' and activity==1 and (rank>>(2*i))%3==0
        if developed and number in (3,5):
            # Different groove windows and independent offbeat kick attacks;
            # decisions belong to the two-voice cell plan, before hit creation.
            split = (i % 3 == (0 if number == 3 else 1)) if upper else i % 3 == (1 if number == 3 else 2)
        if difficulty == 1:
            split = False
        base=16 if split else 8
        for j in range(2 if split else 1):
            if not upper:
                names=('kick',) if i==0 or (rank>>(i+2*j))%3==0 else ()
            elif fill:
                names=('snare',) if i==0 or not toms else ('tom',)
            elif number==1 and i==0:
                names=('cymbal',)
            elif number==8 and i==pulses-1:
                names=('open_hi_hat',)
            elif activity in {0,3} and i%3==1:
                names=()
            else:
                names=('closed_hi_hat','snare') if i in {2,6} and not j else ('closed_hi_hat',)
            if developed and number in (3,5):
                if not upper and split:
                    names = ('kick',) if j == 1 else ()
                elif upper and i == pulses-1:
                    names = ('open_hi_hat',) if number == 5 else ()
            result.append(GrooveCell(base,names))
    return tuple(result)


def _sampled_cells(selection, meter, voice, number, toms):
    """Independent exact binary remainder walks; hits are typed instruments."""
    from .rule_sampling import address, choose
    from .rule_music import plan as rule_plan
    roles = [('voice_1_1', 'cymbal_snare'), ('voice_1_2', 'kick_rhythm')]
    resolved = rule_plan(selection, 'kit', 8, meter, roles)
    row = next(b for b in resolved['bars'] if b['voice_id'] == voice and b['measure_index'] == number)
    grade = int(selection['difficulty'][1])
    bases = (4, 8) if grade == 1 else (4, 8, 16) if grade <= 3 else (4, 8, 16, 32)
    left, result = Fraction(*meter), []
    upper = voice == 'voice_1_1'
    while left:
        legal = [b for b in bases if Fraction(1, b) <= left
            and (left-Fraction(1,b))*max(bases) == int((left-Fraction(1,b))*max(bases))]
        index = len(result)
        base = choose(address(selection, 'rhythm', voice, row['reference_section'], number, index), legal,
            costs=[abs(b-(16 if row['activity']=='dense' else 8)) for b in legal])
        if not index:
            names = ('snare',) if upper else ('kick',)
        else:
            options = ((), ('kick',)) if not upper else ((), ('closed_hi_hat',), ('snare',),
                ('closed_hi_hat','snare'), ('open_hi_hat',), ('cymbal',), *((('tom',),) if toms else ()))
            weights = [4 if row['activity'] in ('sparse','release') else 1] + [4] * (len(options)-1)
            names = choose(address(selection, 'activity', voice, row['reference_section'], number, index), options, weights=weights)
        result.append(GrooveCell(base, names)); left -= Fraction(1, base)
    return tuple(result)


def _exchange(seed, spec, meter, repeats, controlled):
    """Schedule two kit surfaces against one common rhythmic motive before events."""
    from .binary_rhythm import split_binary
    from .functional_dialogue import motif_domain
    from .measure_repeats import repeat_occurrences
    from .rule_sampling import choose
    # Keep the opening, the written fill and the release; preserve every
    # explicit repeat source/target, grace and technique anchor.
    blocked = {1, 7, 8}
    if repeats:
        for row in repeat_occurrences(repeats):
            blocked.update(row['source_measures'])
            blocked.update(row['target_measures'])
    for key in ('grace_plan', 'technique_plan'):
        blocked.update(row['measure_index'] for row in spec.get(key, {}).get('occurrences', ()))
    eligible = [m for m in range(2,7) if m not in blocked]
    require(eligible, 'NO_FEASIBLE_EXCHANGE_WINDOW')
    level = spec['phrase_distribution']['level']
    address = [EXCHANGE, seed, spec['phrase_distribution']['variation_seed'], *meter]
    measure = choose([*address, 'measure'], eligible)
    donors = ('voice_1_1', 'voice_1_2')
    donor = choose([*address, 'donor', measure], donors)
    responder = next(v for v in donors if v != donor)
    duration = Fraction(*meter)
    pulse = Fraction(3,8) if tuple(meter) == (6,8) else Fraction(1,4)
    # The reply starts on an actual metric-group onset. The donor ends
    # earlier and the receiver rests through its entry, including the gap.
    entry = duration / 2
    span = min(pulse, entry - Fraction(1,16))
    grade = int(controlled['difficulty'][1]) if controlled and 'difficulty' in controlled else (4 if level == 'detailed' else 3)
    figures = [atoms for atoms, _ in motif_domain(span, duration, grade, False)
        if all(a.numerator == 1 for a in atoms) and atoms != atoms[::-1]]
    require(figures, 'NO_FEASIBLE_EXCHANGE_MOTIVE')
    atoms = choose([*address,'motive',measure], figures)
    accent = choose([*address,'accent',measure], range(len(atoms)))
    contrast = ('snare', 'closed_hi_hat', 'cymbal') + (('tom',) if spec['toms'] else ())
    tip = choose([*address,'tip',measure], contrast)
    def rests(length):
        return tuple(GrooveCell(b, ()) for b, _, _ in split_binary(length, max_dots=0))
    def phrase(voice, response):
        positions = tuple(reversed(range(len(atoms)))) if response else tuple(range(len(atoms)))
        start = entry if response else Fraction()
        cells = tuple(GrooveCell(atoms[i].denominator,
            ('kick',) if voice == 'voice_1_2' else ('snare',) if i == accent else (tip,)) for i in positions)
        return rests(start) + cells + rests(duration-start-span)
    row = dict(policy_id=EXCHANGE, measure_index=measure, donor_voice_id=donor,
        response_voice_id=responder, response_onset=dict(numerator=entry.numerator,denominator=entry.denominator),
        atom_bases=[a.denominator for a in atoms], accented_atom=accent, transformation='retrograde')
    return row, {donor:phrase(donor,False), responder:phrase(responder,True)}


def plan(seed, spec, meter, repeats=None, *, controlled=None):
    spec = context(spec, 'drumset', 8, meter, repeats)
    from .measure_repeats import repeat_map
    copied = repeat_map(repeats) if repeats else {}
    result, packets = [], {}
    exchange, responding = (_exchange(seed, spec, meter, repeats, controlled)
        if 'phrase_response' in spec else (None, {}))
    from .rule_sampling import selected as rule_selected
    from .rule_music import sections
    sampled_sections = sections(controlled, 'kit', 8) if rule_selected(controlled) else None
    for number in range(1, 9):
        for voice in ('voice_1_1', 'voice_1_2'):
            origin = copied.get(number)
            cells = packets[origin, voice] if origin else _controlled_cells(controlled,meter,voice,number,spec['toms']) if controlled is not None else _cells(seed,
                spec['phrase_distribution'], meter, voice, number, spec['toms'])
            if exchange and number == exchange['measure_index']:
                cells = responding[voice]
            require(sum((Fraction(1, c.base) for c in cells), Fraction()) == Fraction(*meter), 'EXACT_PARTITION')
            packets[number, voice] = cells
            result.append(GrooveBar(number, voice,
                'intentional_repeat' if origin else next(s['function'] for s in sampled_sections
                    if s['start_measure']<=number<s['start_measure']+s['measure_count']) if sampled_sections else 'fill' if number == 7 else 'release' if number == 8
                else ('statement', 'response', 'development')[(number - 1) // 2], origin, cells))
    return {'policy_id':POLICY,'phrase_distribution':spec['phrase_distribution'],'toms':spec['toms'],
        **({'exchange':exchange} if exchange else {}),
        'bars':[{**asdict(b),'cells':[{'base':c.base,'instruments':list(c.instruments)} for c in b.cells]} for b in result]}


def normalize_tempo(values, meter):
    """Reuse the common time-control parser; this profile adds one initial tempo."""
    from score_data_generator.composition.musical import normalize_time_controls
    rows = normalize_time_controls(values, measure_count=8, meter=tuple(meter), part_count=1, part_rhythm=True)
    require(len(rows) == 1 and rows[0]['kind'] == 'tempo' and rows[0]['measure_index'] == 1
        and rows[0]['onset'] == [0, 1] and rows[0]['scope'] == 'global'
        and rows[0]['bpm'] is not None, 'INITIAL_GLOBAL_TEMPO')
    return rows
