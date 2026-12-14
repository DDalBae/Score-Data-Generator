"""Independent mapping checks for an explicit instrument/role route."""
from score_data_generator.notation.instrument_registry import INSTRUMENTS


def validate(source, route):
    from dataclasses import asdict
    from score_data_generator.contracts import canonical_json_bytes
    from score_data_generator.notation.capability_routing import resolve, POLICY, MIXED_POLICY
    canonical = resolve({'policy_id': route['policy_id'], 'logical_family': route['logical_family'],
        'parts': [{k: p[k] for k in ('part_id', 'instrument_id', 'role')} for p in route['parts']]})
    if canonical_json_bytes(asdict(canonical)) != canonical_json_bytes(route):
        raise ValueError('CAPABILITY_READER_DECLARATION')
    if route['policy_id'] not in (POLICY, MIXED_POLICY) or source['family'] != route['wire_family']:
        raise ValueError('CAPABILITY_READER_FAMILY')
    expected = {p['part_id']: p for p in route['parts']}
    actual = {p['part_id']: p for p in source['parts']}
    if set(actual) != set(expected):
        raise ValueError('CAPABILITY_READER_PART_MEMBERSHIP')
    voices = source['voices']
    staff_parts = {s['staff_id']: s['part_id'] for s in source['staves']}
    for key, part in actual.items():
        selected = expected[key]
        if part['instrument_id'] != selected['instrument_id']:
            raise ValueError('CAPABILITY_READER_INSTRUMENT')
        data = INSTRUMENTS[part['instrument_id']]
        if (part['transposition_semitones'] != data[4] + 12 * data[6]
                or part['transposition_diatonic'] != data[5] + 7 * data[6]):
            raise ValueError('CAPABILITY_READER_TRANSPOSITION')
        owned_voices = [v for v in voices if staff_parts[v['semantic_staff_id']] == key]
        if any(v.get('part_id', key) != key for v in owned_voices):
            raise ValueError('CAPABILITY_READER_VOICE_OWNERS')
        owners = {v['voice_id'] for v in owned_voices}
        if not owners:
            raise ValueError('CAPABILITY_READER_VOICE_OWNERS')
        if selected['pitch_kind'] == 'unpitched':
            mixed = route['policy_id'] == MIXED_POLICY
            if {v['role'] for v in owned_voices} != ({'rhythm'} if mixed else {'cymbal_snare', 'kick_rhythm'}):
                raise ValueError('CAPABILITY_READER_KIT_VOICES')
            if mixed and (len(owned_voices) != 1 or any(s['line_count'] != 1 or s['sound_kind'] != 'unpitched'
                    for s in source['staves'] if s['part_id'] == key)):
                raise ValueError('CAPABILITY_READER_SNARE_TOPOLOGY')
            if any('sounding_midi' in n or n.get('sound_kind') != 'unpitched'
                   for e in source['events'] if e['voice_id'] in owners for n in e['notes']):
                raise ValueError('CAPABILITY_READER_FAKE_DRUM_PITCH')
        else:
            if route['wire_family'] == 'ensemble_score_bounded' and part['role'] != selected['role']:
                raise ValueError('CAPABILITY_READER_ROLE')
            for event in source['events']:
                if event['voice_id'] not in owners:
                    continue
                for note in event['notes']:
                    if not selected['sounding_range'][0] <= note['sounding_midi'] <= selected['sounding_range'][1]:
                        raise ValueError('CAPABILITY_READER_SOUNDING_RANGE')
                    pitch = note['written_pitch']
                    midi = (pitch['octave'] + 1) * 12 + dict(c=0,d=2,e=4,f=5,g=7,a=9,b=11)[pitch['step']] + pitch['alter']
                    if (midi + selected['chromatic_transposition'] != note['sounding_midi']
                            or not selected['written_range'][0] <= midi <= selected['written_range'][1]):
                        raise ValueError('CAPABILITY_READER_WRITTEN_SOUNDING')
    return {'parts': len(actual), 'status': 'SOURCE_ROUTE_VERIFIED', 'native': 'NOT_RUN'}
