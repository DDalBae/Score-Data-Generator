"""Portable predecessor and actual music joins for shared, wordless full-kit bands."""
from fractions import Fraction

from score_data_generator.notation.rhythm_section import validate_band_document
from .contract import require
from .harmony_source_authority import _controls, requested_control_matches
from .instrumentation import validate_declaration, validate_instrumentation
from .rhythm_section import validate_requested_band, validate_rhythm_section


def request_frame(plan, request, family):
    fonts = request['fonts']
    require(family == 'ensemble_score_bounded' and plan.get('families') == [family]
            and isinstance(fonts, dict) and set(fonts) == {'ids', 'mode', 'paired_count'}
            and fonts['mode'] in {'one', 'balanced_qualified'} and plan.get('font_mode') == fonts['mode']
            and fonts['paired_count'] == 0 and isinstance(fonts['ids'], list) and fonts['ids']
            and len(set(fonts['ids'])) == len(fonts['ids'])
            and (fonts['mode'] != 'one' or len(fonts['ids']) == 1)
            and set(fonts['ids']) <= plan['resource_binding']['font_candidates'].keys(),
            'DOCUMENT_BAND_FONT_FRAME')
    # One generated parent has rank zero in the balanced qualified-font rotation.
    return fonts['ids'][0]


def request_axes(music, seed):
    require(all(type(music.get(k)) is list and len(music[k]) == 1 for k in
                ('concert_fifths', 'measure_counts', 'meters', 'densities'))
            and type(music['concert_fifths'][0]) is int and -2 <= music['concert_fifths'][0] <= 2
            and type(music['measure_counts'][0]) is int and 8 <= music['measure_counts'][0] <= 32
            and music['meters'][0] in ([4, 4], [6, 8]) and music['densities'][0] in {'sparse', 'medium', 'dense'}
            and music['rhythm_section'].get('form_seed') == seed, 'DOCUMENT_BAND_SOURCE_AXES')
    return {k: music[k] for k in ('concert_fifths', 'measure_counts', 'meters', 'densities')}


def request_intent(music, common):
    require(set(music) - {'notation'} == set(common) | {'page_layout', 'part_counts', 'textures', 'time_controls',
            'rest_plan', 'harmony', 'instrumentation', 'rhythm_section', 'views'}
            and music['part_counts'] == [5] and music['textures'] == ['roles']
            and music['rest_plan'] == 'none', 'DOCUMENT_BAND_REQUEST')
    declaration = music['instrumentation']
    validate_declaration(declaration)
    meter = music['meters'][0]
    count = music['measure_counts'][0]
    harmony = music['harmony']
    require(type(harmony) is dict and set(harmony) == {'qualities', 'slash_bass', 'display'}
            and type(harmony['display']) is bool and type(harmony['slash_bass']) is bool
            and type(harmony['qualities']) is list and harmony['qualities']
            and len(set(harmony['qualities'])) == len(harmony['qualities'])
            and set(harmony['qualities']) <= {'major', 'minor', 'dominant7', 'major7', 'minor7', 'diminished', 'sus4'},
            'DOCUMENT_BAND_HARMONY')
    _controls(music['time_controls'], count, 5)
    targets = {'music:phrase_plan', 'topology:staff_groups'}
    targets.update('time:' + c['kind'] for c in music['time_controls'])
    if any(c['bpm'] for c in music['time_controls']):
        targets.add('time:metronome_glyph')
    if harmony['display']:
        targets.add('harmony:timed_symbols')
    if 'notation' in music:
        from score_data_generator.notation.occurrences import check_selection
        notation = music['notation']
        require(type(notation) is dict and set(notation) == {'policy','targets','joints',
            'fingering','attachments','spans','occurrence_plan'}
            and notation.get('policy') == 'common-pitched-notation-v1'
            and notation['spans'] == [] and notation['joints'] == []
            and notation['fingering'] is None and notation['attachments'] == {}
            and type(notation['targets']) is list
            and notation['targets'] == sorted(set(notation['targets'])), 'DOCUMENT_BAND_MARK_AUTHORITY')
        canonical = check_selection(notation, measure_count=count)
        require(canonical == notation['occurrence_plan'], 'DOCUMENT_BAND_MARK_PLAN')
        targets.update(notation['targets'])
    intent = dict(schema_version='sdg_musical_intent', measure_count=count, page_count=1,
        meter_count=meter[0], meter_unit=meter[1], part_count=5, texture='roles',
        concert_fifths=music['concert_fifths'][0], register_profile='normal', navigation='none',
        rest_plan='none', targets=sorted(targets),
        **{k: music[k] for k in ('harmony', 'instrumentation', 'time_controls', 'page_layout', 'rhythm_section')})
    if 'notation' in music:
        intent['notation'] = music['notation']
    validate_band_document(intent, 'ensemble_score_bounded')
    choice = music['views']
    view_policy = {}
    if 'notation' in music:
        require(type(choice) is dict and choice.get('harmony_policy') in ('written', 'concert', 'none'),
                'DOCUMENT_BAND_VIEW_HARMONY')
        view_policy['harmony_policy'] = choice['harmony_policy']
    require(type(choice) is dict and choice.get('part_indices') in ([], [1, 2, 3, 4, 5])
            and all(type(n) is int for n in choice['part_indices'])
            and type(choice.get('page_count')) is int and choice.get('compress_rests') is False
            and choice == dict(part_indices=choice['part_indices'], page_count=1, compress_rests=False,
                               written_policy='written', parent_count=None, **view_policy), 'DOCUMENT_BAND_ORIGINAL_PARTS')
    views = [dict(view_id=f'part_{index:03d}', part_index=index, page_count=1,
                  compress_rests=False, written_policy='written', **view_policy) for index in choice['part_indices']]
    return intent, views


def validate_source(intent, source, density):
    require(source.get('view_projection') is None and source.get('instrumentation') == intent['instrumentation'],
            'DOCUMENT_BAND_SOURCE_ROSTER')
    validate_instrumentation(source)
    validate_requested_band(source, source, {'policy': intent['rhythm_section'], 'density': density})
    validate_rhythm_section(source)
    pitched = {s['staff_id'] for s in source['staves'] if s['sound_kind'] == 'pitched'}
    meter = (intent['meter_count'], intent['meter_unit'])
    require(all(Fraction(**m['duration']) == Fraction(*meter) for m in source['measures'])
            and all((s['meter_count'], s['meter_unit']) == meter and
                    s['concert_key_fifths'] == (intent['concert_fifths'] if s['staff_id'] in pitched else 0)
                    for s in source['state_timeline']), 'DOCUMENT_BAND_SOURCE_METER_KEY')
    controls = intent['time_controls']
    if 'notation' in intent:
        from score_data_generator.notation.occurrences import validate_source as replay
        declaration = source.get('musical_notation') or {}
        expected = intent['notation']
        require(declaration.get('occurrence_plan') == expected['occurrence_plan']
                and declaration.get('targets') == expected['targets']
                and replay(source) == source['notation_controls'], 'DOCUMENT_BAND_MARK_OWNER')
    else:
        require(not source.get('musical_notation') and not source.get('notation_controls'),
                'DOCUMENT_BAND_UNDECLARED_MARKS')
    require(len(source['time_controls']) == len(controls) and all(
            requested_control_matches(actual, requested)
            for actual, requested in zip(source['time_controls'], controls)), 'DOCUMENT_BAND_SOURCE_CONTROLS')
    harmony = intent['harmony']
    require(source['harmonies'] and all(h['quality'] in harmony['qualities'] and
            h['display'] == harmony['display'] and (harmony['slash_bass'] or h['bass_step'] is None)
            for h in source['harmonies']), 'DOCUMENT_BAND_SOURCE_HARMONY')
