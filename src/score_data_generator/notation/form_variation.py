"""Form graphs and component schedules for controlled variation v2.

This compiler selects existing form, metric, register and expression owners.
It never constructs an Event, renders a page, or depends on task files.
"""
from copy import deepcopy
from .score_variation import stream, V2_POLICY, TEXTURE_POLICY

FORMS = ('binary', 'ternary', 'rondo', 'theme_variations', 'through_composed')
FUNCTIONS = {
    'binary': ('statement', 'contrast'),
    'ternary': ('statement', 'contrast', 'return'),
    'rondo': ('statement', 'contrast', 'return', 'development', 'return'),
    'theme_variations': ('statement', 'development', 'development', 'development', 'coda'),
    'through_composed': ('introduction', 'statement', 'development', 'transition', 'coda'),
}


def normalize_form(value):
    if (type(value) is not dict or set(value) != {'kind', 'body_lengths'}
            or type(value['kind']) is not str or value['kind'] not in FORMS):
        raise ValueError('SCORE_VARIATION_FORM')
    lengths = value['body_lengths']
    if lengths is not None and (type(lengths) is not list
            or len(lengths) != len(FUNCTIONS[value['kind']])
            or any(type(n) is not int or not 2 <= n <= 32 for n in lengths)):
        raise ValueError('SCORE_VARIATION_FORM_LENGTHS')
    return deepcopy(value)


def sections(selection, kind, count):
    form = normalize_form(selection['form'])
    if kind not in ('grouped', 'wind') or type(count) is not int or not 8 <= count <= 64:
        raise ValueError('SCORE_VARIATION_V2_SCOPE')
    functions = FUNCTIONS[form['kind']]
    lengths = form['body_lengths']
    if lengths is None:
        if count < 2 * len(functions):
            raise ValueError('SCORE_VARIATION_FORM_CAPACITY')
        lengths = [2] * len(functions)
        # A finite, addressed distribution; no rejection/seed shopping loop.
        for ordinal in range(count - sum(lengths)):
            available = [i for i, n in enumerate(lengths) if n < 32]
            rank = stream(selection, kind, count, 'structure', form['kind'], ordinal)
            lengths[available[rank % len(available)]] += 1
    if sum(lengths) != count:
        raise ValueError('SCORE_VARIATION_FORM_PARTITION')
    rows = []; start = 1
    for i, (n, function) in enumerate(zip(lengths, functions, strict=True)):
        rows.append({'section_id': 's'+str(i+1), 'start_measure': start,
            'measure_count': n, 'function': function})
        start += n
    return rows


def reference(form, index):
    if (form == 'ternary' and index == 2 or form == 'rondo' and index in (2, 4)
            or form == 'theme_variations' and index > 0):
        return 0
    if form == 'through_composed' and index == 2:
        return 1
    return None


def bars(s, kind, count, meter, voices, spans):
    if tuple(meter) not in ((4, 4), (6, 8)):
        raise ValueError('SCORE_VARIATION_METRIC_SCOPE')
    if kind == 'grouped' and voices != [('voice_1_melody', 'melody'),
            ('voice_1_arpeggio', 'broken_chord'), ('voice_1_bass', 'bass')]:
        raise ValueError('SCORE_VARIATION_V2_PIANO_TOPOLOGY')
    if kind == 'wind' and voices != [('voice_1_1', 'melody'), ('voice_2_1', 'support'), ('voice_3_1', 'bass')]:
        raise ValueError('SCORE_VARIATION_V2_WIND_TOPOLOGY')
    result = []; form = s['form']['kind']
    textures = ('offbeat_chords', 'voiced_arpeggio', 'sustained_chords')
    for voice, role in voices:
        texture_start = stream(s, kind, count, 'texture', voice) % 3
        for index, sec in enumerate(spans):
            ref = reference(form, index)
            root = spans[ref]['section_id'] if ref is not None else sec['section_id']
            # Register has its own seed; changing it cannot change cells.
            rank = stream(s, kind, count, 'register', voice)
            bands = ('lower', 'upper') if s['register_style'] == 'wide_contrast' else ('middle', 'lower', 'middle', 'upper')
            band = bands[(rank + index) % len(bands)]
            for local in range(sec['measure_count']):
                bar = sec['start_measure'] + local
                activity = ('dense', 'response', 'sparse', 'release')[(local + index) % 4]
                if s['level'] == 'balanced' and activity == 'dense': activity = 'response'
                if role == 'melody' and local % 6 == 2: activity = 'silence'
                if role == 'support' and local % 6 == 3: activity = 'silence'
                if local == 0 or bar == count: activity = 'response'
                result.append({'voice_id': voice, 'measure_index': bar, 'section_id': sec['section_id'],
                    'reference_section': root, 'activity': activity,
                    'rhythm_variant': stream(s, kind, count, 'rhythm', voice, root, local) % 12,
                    # Bounded eight-bar runs, independent of section lengths.
                    'texture': textures[(texture_start+index+local//4) % 3]
                        if role == 'broken_chord' else 'NOT_APPLICABLE',
                    'register_band': band,
                    'bass_pattern': ('held', 'pulsed', 'chord_member')[(local+index) % 3]
                        if role == 'bass' and s['bass_style'] == 'developed' else 'preserve'})
    return result


def form_plan(r, voices):
    s, kind, n = r['policy'], r['kind'], r['measure_count']
    pickup = r['sections'][0]['section_id'] == 'pickup_intro'
    body_sections = r['sections'][1:] if pickup else r['sections']
    # Two to four distinct local materials, with a bounded diatonic envelope.
    bank_size = max(3 if s['form']['kind'] == 'rondo' else 2,
        2 + stream(s, kind, n, 'motive', 'bank_size') % 3)
    motives = {}
    for i in range(bank_size):
        length = 4 + stream(s, kind, n, 'motive', i, 'length') % 9
        values = [0]
        for j in range(1, length):
            values.append((stream(s, kind, n, 'motive', i, j) % 5) - 1)
        values[1] = i % 3 + 1
        # Distinct materials remain explicit even when a random suffix matches.
        motives['m'+str(i+1)] = values
    sections_ = []
    for index, sec in enumerate(body_sections):
        ref = reference(s['form']['kind'], index)
        voices_ = []
        for voice, role in voices:
            melodic = role == 'melody'
            ops = [{'kind': 'identity'}]
            if ref is not None and (sec['function'] != 'return' or index == len(body_sections)-1):
                ops = ([{'kind': 'retrograde'}], [{'kind': 'rotate', 'index': 1}],
                    [{'kind': 'retrograde'}, {'kind': 'diatonic_shift', 'steps': 1}])[index % 3]
            voices_.append({'voice_id': voice,
                'motive_ref': ({'kind': 'section', 'ref': body_sections[ref]['section_id']} if ref is not None
                    else {'kind': 'motive', 'ref': 'm'+str((2 if s['form']['kind'] == 'rondo'
                        and index == 3 else index % bank_size) + 1)}) if melodic else None,
                'operations': ops if melodic else [], 'repeat_policy': 'repeat-and-cut' if melodic else None,
                'silent_measures': [b['measure_index'] for b in r['bars'] if b['voice_id'] == voice
                    and b['section_id'] == sec['section_id'] and b['activity'] == 'silence']})
        sections_.append({**sec, 'voices': voices_, 'cadence': {'kind': 'open', 'harmony_refs': []}})
    if pickup:
        intro_voices = deepcopy(sections_[0]['voices'])
        for row in intro_voices:
            row['silent_measures'] = [1] if next(b['activity'] for b in r['bars']
                if b['voice_id'] == row['voice_id'] and b['measure_index'] == 1) == 'silence' else []
        sections_.insert(0, {**r['sections'][0], 'voices': intro_voices,
            'cadence': {'kind': 'open', 'harmony_refs': []}})
    return {'policy_id': 'sectional-form-plan-v2', 'variation_seed': s['variation_seed'] % 16,
        'motives': motives, 'sections': sections_}


def components(music, family, r):
    from .score_variation import voice_rows
    from .expression_plan import normalize_plan
    voices = voice_rows(family, music); s, kind, n = r['policy'], r['kind'], r['measure_count']
    pickup = r['sections'][0]['section_id'] == 'pickup_intro'
    body_sections = r['sections'][1:] if pickup else r['sections']
    if (kind == 'wind' and [p.get('instrument_id') for p in music.get('instrumentation', {}).get('parts', [])]
            != ['flute', 'clarinet_bb', 'cello']):
        raise ValueError('SCORE_VARIATION_V2_INSTRUMENTS')
    form = form_plan(r, voices)
    if music.get('harmony', {}).get('policy_id') == 'structured-harmony-timeline-v1':
        endings = [e['event_id'] for e in music['harmony']['events'] if e['measure_index'] in (n-1, n)]
        if len(endings) == 2:
            form['sections'][-1]['cadence'] = {'kind': 'authentic', 'harmony_refs': endings}
    result = {'grammar.section_form': form}
    windows = []
    for voice, role in voices:
        if role != 'melody': continue
        for sec in body_sections[:-1]:
            bar = sec['start_measure'] + 1
            windows.append({'voice_id': voice, 'measure_index': bar, 'onset': [0, 1],
                'kind': 'flat', 'ratio': [3, 2], 'span': [1, 4], 'pattern': 'notes'})
    result['grammar.metric_rhythm'] = {'policy_id': 'composable-metric-rhythm-v2' if pickup else 'composable-metric-rhythm-v1',
        'context': 'controlled-form-v2',
        'variation_seed': s['variation_seed'] % 16, 'windows': windows,
        'slurs': [{'voice_id': voices[0][0], 'measure_index': n}]}
    if kind == 'grouped':
        result['polyphony'] = {'policy_id': 'planned-piano-textures-v2', 'piano_voice_count': 3, 'chord_size': 4,
            'patterns': [b['texture'] for b in r['bars'] if b['voice_id'] == 'voice_1_arpeggio']}
    def anchor(number, position):
        return {**({'part_id': 'part_1'} if kind == 'wind' else {}),
            'voice_role': 'melody', 'measure_index': number, 'event_selector': position}
    bar = body_sections[1]['start_measure']
    end = bar + min(3, body_sections[1]['measure_count'] - 1)
    # Resolve a musical response span, independent of print/page boundaries.
    melodic_rows = [b for b in r['bars'] if b['voice_id'] == voices[0][0]]
    while next(b['activity'] for b in melodic_rows if b['measure_index'] == end) == 'silence':
        end -= 1
    result['notation'] = {'policy': 'common-pitched-notation-v1',
        'targets': ['articulation:tenuto', 'dynamic:f', 'dynamic:p', 'hairpin:cres'], 'joints': [],
        'expression_plan': normalize_plan({'policy_id': 'anchored-expression-plan-v2' if kind == 'wind' else 'anchored-expression-plan-v1',
            'points': [{'id': 'opening_p', 'target': 'dynamic:p', 'anchor': anchor(1, 'first_pitched')},
                {'id': 'answer_f', 'target': 'dynamic:f', 'anchor': anchor(end, 'last_pitched')},
                {'id': 'ending_tenuto', 'target': 'articulation:tenuto', 'anchor': anchor(n, 'last_pitched')}],
            'hairpins': [{'id': 'answer_cres', 'target': 'hairpin:cres', 'start': anchor(bar, 'first_pitched'),
                'end': anchor(end, 'last_pitched')}]}, measure_count=n),
        'spans': [], 'fingering': None, 'attachments': {}}
    if 'notation' in music:
        from .planned_ottava import selected, annotation, merge
        if selected(music['notation']) and kind != 'grouped':
            raise ValueError('SCORE_VARIATION_DUPLICATE_NOTATION_AUTHORITY')
        # Canonical normalization contains the compiled points. The original
        # explicit annotation remains separate from automatic expression ownership.
        if selected(music['notation']):
            declaration = annotation(music['notation'])
            result['notation'] = merge(result['notation'], declaration)
    ranges = ({'melody': [72,108], 'broken_chord': [53,77], 'bass': [28,60]} if kind == 'grouped'
        else {'melody': [60,96], 'support': [52,96], 'bass': [36,69]})
    if kind == 'grouped' and s['register_style'] == 'balanced':
        # Ordinary treble phrase domains inside the unchanged instrument profile.
        # The wide option retains its independently selected high-register path.
        ranges['melody'] = [66,96]
    selected = []
    for i, (voice, role) in enumerate(voices):
        # A narrow bass region makes real center choices possible; hard input
        # locks still reject incompatible windows in the pitch owner.
        width = 18 if role == 'bass' or kind == 'grouped' and role == 'melody' and s['register_style'] == 'balanced' else 24
        regions = [{'start_measure': sec['start_measure'],
            'end_measure': sec['start_measure']+sec['measure_count']-1, 'width': width,
            'band': next(b['register_band'] for b in r['bars'] if b['voice_id'] == voice
                and b['measure_index'] == sec['start_measure'])} for sec in body_sections]
        if pickup:
            # The pickup and the first body phrase share their legal domain;
            # an incoming tie may not be repaired by moving either pitch.
            regions[0]['start_measure'] = 1
        selected.append({'part_id': 'part_1' if kind == 'grouped' else 'part_'+str(i+1),
            'voice_id': voice, 'written_range': ranges[role], 'regions': regions})
    result['register_plan'] = {'policy_id': 'role-aware-register-plan-v1',
        'range_profile': 'existing-core-bounded-v1', 'register_seed': s['register_seed'], 'voices': selected}
    return result
