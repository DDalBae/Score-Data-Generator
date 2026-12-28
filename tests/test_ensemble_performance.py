"""The merged score keeps MIDI instruments and percussion locators separate."""
from copy import deepcopy

import pytest

from score_data_generator.composition.musical import build_musical_intent, compose_musical
from score_data_generator.dataset.source_performance import validate_bytes
from score_data_generator.notation.source_performance import ENSEMBLE_PROFILE, preview


@pytest.mark.parametrize("family", ("ensemble_score_bounded", "piano_vocal", "choir_satb_open", "lead_sheet"))
def test_instrumental_global_points_use_the_actual_meter_and_an_independent_clock(family):
    from fractions import Fraction
    from score_data_generator.notation.source_performance import point_clock, _clock
    from score_data_generator.dataset.source_performance import _boundary_clock
    from score_data_generator.notation.tempo_timeline import BAR_POLICY

    stage = dict(stage_id='tempo_timeline', algorithm=BAR_POLICY, owner='notation.tempo_timeline',
                 produces=['tempo_intervals'])
    composition = dict(policy_id='composable-music-v1', resolved_music=dict(stages=[stage]))
    def point(bar, bpm, dots):
        anchor = dict(part_id='p', staff_id='s', kind='musical_time', measure_index=bar,
                      onset=dict(numerator=0, denominator=1))
        return dict(control_id=f't{bar}', kind='tempo', scope='global', placement='above',
                    anchor=anchor, metronome_bpm=bpm, beat_unit=4, beat_dots=dots)
    source = dict(family=family, composition=composition,
                  composition_strategy=dict(selection=dict(policy_id='instrumental-section-strategy-v1')),
                  tempo_timeline=dict(policy_id=BAR_POLICY),
                  staves=[dict(staff_id='s', part_id='p', number=1)],
                  measures=[dict(number=n, duration=dict(numerator=7, denominator=8)) for n in range(1, 9)],
                  time_controls=[point(1, 108, 0), point(5, 72, 0), point(7, 60, 1)])
    projection = point_clock(source, profile=ENSEMBLE_PROFILE)
    assert _boundary_clock(source) == projection
    assert _clock(projection, Fraction(7, 2)) == Fraction(70, 9)
    assert _clock(projection, Fraction(7)) == Fraction(70, 9) + Fraction(35, 6) + Fraction(14, 3)
    with pytest.raises(ValueError, match='EXPLICIT_TEMPO'):
        point_clock(source)
    for other in (dict(source, family='piano_grand_staff'), dict(source, composition_strategy={})):
        with pytest.raises(ValueError, match='EXPLICIT_TEMPO'):
            point_clock(other, profile=ENSEMBLE_PROFILE)
        with pytest.raises(ValueError, match='PERFORMANCE_BAR_CONTEXT'):
            _boundary_clock(other)
    source['time_controls'][1]['anchor']['staff_id'] = 'other'
    with pytest.raises(ValueError, match='OWNER'):
        point_clock(source, profile=ENSEMBLE_PROFILE)
    with pytest.raises(ValueError, match='OWNER'):
        _boundary_clock(source)


def test_band_midi_matches_all_actual_programs_and_hits():
    intent = build_musical_intent(
        "ensemble_score_bounded", meter=(4, 4),
        instrumentation={"policy_id": "declarative-instruments-v2", "preset": "rock_pop_fullkit"},
        rhythm_section={"policy_id": "band-rhythm-section-v1", "groove": "straight_backbeat"},
        time_controls=[{"kind": "tempo", "measure_index": 1, "text": "Andante", "bpm": 96}],
    )
    score, _ = compose_musical({"intent": intent, "score_id": "unit_mixed_midi",
        "input_plan_id": "unit", "family": "ensemble_score_bounded", "seed": 42,
        "engraving_seed": 17, "complexity": "medium", "split": "train", "page_count": 1})
    source = score.as_mapping()
    midi, timing = preview(source, profile=ENSEMBLE_PROFILE)
    assert validate_bytes(source, midi, timing)["status"] == "SOURCE_TIMED_ENSEMBLE_MIDI_VERIFIED_SCOPED"
    hits = [n for n in timing["notes"] if n["channel"] == 9]
    assert hits and all("playback_midi_key" in n and "sounding_midi" not in n for n in hits)
    assert len({n["voice_id"] for n in hits}) == 2
    altered = deepcopy(timing)
    next(n for n in altered["notes"] if n["channel"] == 9)["playback_midi_key"] += 1
    with pytest.raises(ValueError):
        validate_bytes(source, midi, altered)


def test_printed_expression_keeps_the_only_global_tempo_as_clock():
    intent = build_musical_intent('piano_vocal', texture='broken_chord_bass',
        time_controls=[{'kind':'tempo', 'measure_index':1, 'text':'Andante', 'bpm':96},
                       {'kind':'expression', 'measure_index':2, 'text':'dolce'}])
    score, _ = compose_musical({'intent':intent, 'score_id':'unit_untimed_expression',
        'input_plan_id':'unit', 'family':'piano_vocal', 'seed':42, 'engraving_seed':17,
        'complexity':'medium', 'split':'train', 'page_count':1})
    semantic = score.as_mapping()
    midi, timing = preview(semantic, profile=ENSEMBLE_PROFILE)
    assert validate_bytes(semantic, midi, timing)['status'] == 'SOURCE_TIMED_ENSEMBLE_MIDI_VERIFIED_SCOPED'
    expression = next(c for c in semantic['time_controls'] if c['kind'] == 'expression')
    assert timing['performance_scope']['printed_directions'] == [
        {k:expression[k] for k in ('control_id','kind','text','anchor')}]
    assert [s['control_id'] for s in timing['timing']['segments']] == [
        next(c['control_id'] for c in semantic['time_controls'] if c['kind'] == 'tempo')]
    changed = deepcopy(timing)
    changed['performance_scope']['printed_directions'][0]['anchor']['measure_index'] += 1
    with pytest.raises(ValueError, match='SCOPE_BINDING'):
        validate_bytes(semantic, midi, changed)


@pytest.mark.parametrize('form', ['straight', 'wavy'])
def test_ensemble_glissando_preserves_owned_endpoints_and_excludes_continuous_pitch(form):
    from fractions import Fraction
    from hashlib import sha256
    from score_data_generator.dataset.source_performance import parse_midi

    span = dict(target='glissando:' + form, measure_span=4, start_measure=4,
                direction='down', label='gliss.')
    intent = build_musical_intent('lead_sheet', measure_count=8, page_count=2,
        notation=dict(policy='common-pitched-notation-v1', targets=[span['target']], spans=[span]),
        time_controls=[dict(kind='tempo', measure_index=1, text='Andante', bpm=96)])
    score, _ = compose_musical(dict(score_id='span_case', input_plan_id='test', seed=713,
        engraving_seed=31, family='lead_sheet', split='train', page_count=2,
        intent=intent, complexity='low'))
    source = score.as_mapping()
    saved = deepcopy(source)
    midi, timing = preview(source, profile=ENSEMBLE_PROFILE)
    receipt = validate_bytes(source, midi, timing)
    assert source == saved
    assert receipt['unperformed_glissandi'] == 1
    assert receipt['continuous_pitch_motion'] == 'NOT_COMPUTED_PERFORMANCE'
    gliss, = [c for c in source['notation_controls'] if c['kind'] == 'glissando']
    row, = [r for r in timing['performance_scope']['unperformed_notation'] if r['kind'] == 'glissando']
    assert (row['value'], row['span'], row['event_ids'], row['note_ids']) == (
        form, gliss['span'], gliss['event_ids'], gliss['note_ids'])
    assert row['voice_id'] == gliss['voice_id'] and row['staff_id'] == gliss['staff_id']
    as_fraction = lambda q: Fraction(q['numerator'], q['denominator'])
    bars = {m['number']: as_fraction(m['duration']) for m in source['measures']}
    events = {e['event_id']: e for e in source['events']}
    for eid, nid in zip(row['event_ids'], row['note_ids'], strict=True):
        event = events[eid]
        leaf, = [n for n in event['notes'] if n['note_id'] == nid]
        played, = [r for r in timing['notes'] if nid in r['note_ids']]
        assert played['sounding_midi'] == leaf['sounding_midi']
        assert played['voice_id'] == event['voice_id']
        assert as_fraction(played['onset_whole']) == sum(
            value for number, value in bars.items() if number < event['measure_index']) + as_fraction(event['onset'])
    parsed = parse_midi(midi)
    assert sum(e[0] == 'on' for track in parsed for e in track) == len(timing['notes'])

    altered_timing = deepcopy(timing)
    altered_timing['performance_scope']['unperformed_notation'][-1]['continuous_pitch_motion'] = 'PERFORMED'
    with pytest.raises(ValueError, match='SCOPE_BINDING'):
        validate_bytes(source, midi, altered_timing)
    wrong = deepcopy(source)
    altered = next(c for c in wrong['notation_controls'] if c['kind'] == 'glissando')
    altered['note_ids'].reverse()
    with pytest.raises(ValueError, match='SPAN_LEAF_OWNER'):
        validate_bytes(wrong, midi, timing)

    # A rehashed pitch wheel must still be rejected by the actual-file parser.
    first_voice = 22 + int.from_bytes(midi[18:22], 'big')
    assert midi[first_voice:first_voice + 4] == b'MTrk'
    end_header = first_voice + 8
    wheel = bytes((0, 0xE0, 0, 64))
    old_size = int.from_bytes(midi[first_voice+4:end_header], 'big')
    changed = (midi[:first_voice+4] + (old_size + len(wheel)).to_bytes(4, 'big') +
               wheel + midi[end_header:])
    with pytest.raises(ValueError, match='PERFORMANCE_MIDI_EVENT_KIND'):
        validate_bytes(source, changed, {**timing, 'midi_sha256':sha256(changed).hexdigest()})
