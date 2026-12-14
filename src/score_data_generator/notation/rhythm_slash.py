"""Explicit rhythmic abstraction/realization over one existing common Score.

No generator, native renderer, file access or pitch sentinel is used here.
The public selection binds the source and its unchanged musical projection.
"""
from copy import deepcopy
from dataclasses import replace
import re
from score_data_generator.contracts import canonical_sha256

POLICY = 'rhythm-slash-v1'
REALIZATION = 'explicit-rhythm-pitches-v1'
UNSPECIFIED = 'UNSPECIFIED_BY_NOTATION'
REALIZED = 'EXPLICITLY_REALIZED'


def normalize_realization(value):
    if (type(value) is not dict or set(value) != {'policy_id', 'pitches'}
            or value.get('policy_id') != REALIZATION or type(value['pitches']) is not list
            or not 1 <= len(value['pitches']) <= 2048):
        raise ValueError('RHYTHM_REALIZATION_FIELDS')
    result = deepcopy(value)
    ids = []
    for row in result['pitches']:
        if (type(row) is not dict or set(row) != {'event_id', 'notes'}
                or type(row['event_id']) is not str or not row['event_id']
                or type(row['notes']) is not list or not 1 <= len(row['notes']) <= 4):
            raise ValueError('RHYTHM_REALIZATION_EVENT_FIELDS')
        ids.append(row['event_id'])
        for pitch in row['notes']:
            if (type(pitch) is not dict or set(pitch) != {'step', 'octave', 'alter'}
                    or type(pitch['step']) is not str or pitch['step'] not in tuple('cdefgab')
                    or type(pitch['octave']) is not int or not 0 <= pitch['octave'] <= 8
                    or type(pitch['alter']) is not int or not -2 <= pitch['alter'] <= 2):
                raise ValueError('RHYTHM_REALIZATION_PITCH_FIELDS')
    if len(ids) != len(set(ids)):
        raise ValueError('RHYTHM_REALIZATION_DUPLICATE_EVENT')
    result['pitches'].sort(key=lambda r: r['event_id'])
    return result


def normalize_policy(value, measure_count=None):
    fields = {'policy_id', 'part_id', 'voice_id', 'measures', 'display_staff_step',
        'origin_music_sha256', 'origin_preserved_music_sha256'}
    if type(value) is not dict or set(value) not in (fields, fields | {'realization'}) or value.get('policy_id') != POLICY:
        raise ValueError('RHYTHM_SLASH_POLICY_FIELDS')
    if (any(type(value[k]) is not str or not value[k] for k in ('part_id', 'voice_id'))
            or type(value['measures']) is not list or not value['measures']
            or any(type(n) is not int or not 1 <= n <= (measure_count or 32) for n in value['measures'])
            or sorted(set(value['measures'])) != value['measures']
            or type(value['display_staff_step']) is not int or not 0 <= value['display_staff_step'] <= 8
            or any(type(value[k]) is not str or re.fullmatch('[0-9a-f]{64}', value[k]) is None
                for k in ('origin_music_sha256', 'origin_preserved_music_sha256'))):
        raise ValueError('RHYTHM_SLASH_POLICY_VALUE')
    result = deepcopy(value)
    if 'realization' in result:
        result['realization'] = normalize_realization(result['realization'])
    return result


def chart_selection(selection):
    return {k: v for k, v in selection.items() if k != 'realization'}


def derived_music_key(base_music_key, selection):
    selected = normalize_policy(selection)
    key = canonical_sha256({'policy_id': POLICY, 'origin_music_key': base_music_key,
        'selection': chart_selection(selected)})
    return (canonical_sha256({'policy_id': REALIZATION, 'chart_music_key': key,
        'realization': selected['realization']}) if 'realization' in selected else key)


def source_music_projection(source):
    source = source.as_mapping() if hasattr(source, 'as_mapping') else source
    return deepcopy({k: v for k, v in source.items() if k not in {
        'score_id', 'document_id', 'input_plan_id', 'composition', 'rhythm_slash'}})


def selected_ids(source, selection):
    return {e['event_id'] for e in source['events'] if e['voice_id'] == selection['voice_id']
        and e['measure_index'] in selection['measures'] and e['kind'] in {'note', 'chord', 'rhythm'}}


def preserved_projection(source, selection):
    """All non-target music plus target time/ownership/lineage, without pitch."""
    source = source.as_mapping() if hasattr(source, 'as_mapping') else source
    projection = source_music_projection(source)
    ids = selected_ids(source, selection)
    bindings = {b['event_id']: b for b in source.get('rhythm_slash', {}).get('bindings', [])}
    lineage = []
    for event in projection['events']:
        if event['event_id'] not in ids:
            continue
        prior = bindings.get(event['event_id'])
        lineage.append({'event_id': event['event_id'],
            'original_kind': prior['original_kind'] if prior else event['kind'],
            'original_note_ids': prior['original_note_ids'] if prior else [n['note_id'] for n in event['notes']]})
        event.update(kind='rhythm', notes=[], sound_kind='unspecified')
        for field in ('pitch_status', 'harmony_id', 'display_staff_step'):
            event.pop(field, None)
    projection['rhythm_lineage'] = lineage
    return projection


def _binding(origin, key, realized=False):
    from score_data_generator.core.music_features import ResolvedMusicFeatures, MusicStage
    binding = origin.musical.composition
    stages = (*binding.resolved_music.stages, MusicStage(
        'rhythm_realization' if realized else 'rhythm_slash', REALIZATION if realized else POLICY,
        'notation.rhythm_slash', ('rhythm_instructions',) if realized else ('events',),
        ('concrete_realization',) if realized else ('rhythm_instructions',)))
    from score_data_generator.core.wire import json_value
    return replace(binding, music_content_key=key,
        principal_source_id=binding.principal_source_id or origin.score_id,
        principal_music_content_key=getattr(binding, 'principal_music_content_key', None) or binding.music_content_key,
        resolved_music=ResolvedMusicFeatures(stages, canonical_sha256(json_value(stages))))


def native_performance_not_computed():
    return {'status': 'NOT_COMPUTED', 'reason': 'UNRESOLVED_PITCH_REALIZATION',
        'scope': 'printed_pitch_unspecified_chart_not_complete_performance'}


def with_rhythmic_slashes(origin, selection, *, composition=None):
    """Derive a chart from a verified concrete source; never retain its target pitch."""
    from score_data_generator.core.event_types import RhythmOnlyEvent
    from score_data_generator.core.rhythm_slash import RhythmSlashPolicy, RhythmSlashPlan, RhythmSlashBinding
    from score_data_generator.core.wire import _wire_value
    from score_data_generator.dataset.rhythm_slash import active_harmony
    origin.validate()
    if origin.rhythm_slash is not None:
        raise ValueError('RHYTHM_SLASH_ORIGIN_ALREADY_DERIVED')
    selected = chart_selection(normalize_policy(selection, len(origin.measures)))
    source = origin.as_mapping()
    if canonical_sha256(source_music_projection(source)) != selected['origin_music_sha256']:
        raise ValueError('RHYTHM_SLASH_ORIGIN_MUSIC_BINDING')
    preserved = canonical_sha256(preserved_projection(source, selected))
    if preserved != selected['origin_preserved_music_sha256']:
        raise ValueError('RHYTHM_SLASH_ORIGIN_PRESERVED_BINDING')
    ids = selected_ids(source, selected)
    key = derived_music_key(origin.musical.composition.music_content_key, selected)
    identity = 'composition-' + key[:24]
    bindings, events = [], []
    for event in origin.events:
        if event.event_id not in ids:
            events.append(event)
            continue
        harmony = active_harmony(source, next(e for e in source['events'] if e['event_id'] == event.event_id))
        bindings.append(RhythmSlashBinding(event.event_id, event.kind,
            tuple(n.note_id for n in event.notes), harmony['harmony_id']))
        fields = {k: getattr(event, k) for k in event.__dataclass_fields__ if k != 'sound_kind'}
        events.append(RhythmOnlyEvent(**{**fields, 'kind': 'rhythm', 'notes': ()},
            harmony_id=harmony['harmony_id'], display_staff_step=selected['display_staff_step']))
    plan = RhythmSlashPlan(_wire_value(RhythmSlashPolicy, selected, 'rhythm_slash.policy'),
        UNSPECIFIED, origin.score_id, origin.musical.composition.music_content_key,
        selected['origin_music_sha256'], identity, tuple(bindings), None, preserved)
    result = replace(origin, score_id=identity, document_id=identity, events=tuple(events), rhythm_slash=plan,
        musical=replace(origin.musical, composition=composition or _binding(origin, key)))
    result.validate()
    return result


def realize_rhythmic_slashes(chart, mapping, *, composition=None):
    """Explicit pitches create a new musical realization, never a display sibling."""
    from score_data_generator.core.event_types import PitchedEvent
    from score_data_generator.core.music_types import WrittenPitch, Note
    from score_data_generator.core.rhythm_slash import RhythmRealization
    from score_data_generator.core.wire import _wire_value, json_value
    chart.validate()
    if chart.rhythm_slash is None or chart.rhythm_slash.status != UNSPECIFIED:
        raise ValueError('RHYTHM_REALIZATION_UNRESOLVED_CHART_REQUIRED')
    mapping = normalize_realization(mapping)
    bindings = {b.event_id: b for b in chart.rhythm_slash.bindings}
    assigned = {r['event_id']: r['notes'] for r in mapping['pitches']}
    if set(assigned) != set(bindings):
        raise ValueError('RHYTHM_REALIZATION_EXACT_MEMBERSHIP')
    events = []
    for event in chart.events:
        if event.event_id not in assigned:
            events.append(event)
            continue
        binding = bindings[event.event_id]
        if len(assigned[event.event_id]) != len(binding.original_note_ids):
            raise ValueError('RHYTHM_REALIZATION_ORIGINAL_LEAF_CARDINALITY')
        notes = []
        part = next(p for p in chart.parts if p.part_id == chart.rhythm_slash.policy.part_id)
        for identity, pitch in zip(binding.original_note_ids, assigned[event.event_id], strict=True):
            written = WrittenPitch(**pitch)
            notes.append(Note(identity, written, written.midi + part.transposition_semitones))
        from score_data_generator.core.music_types import Event
        fields = {k: getattr(event, k) for k in Event.__dataclass_fields__}
        events.append(PitchedEvent(**{**fields, 'kind': binding.original_kind, 'notes': tuple(notes)}))
    selection = {**json_value(chart.rhythm_slash.policy), 'realization': mapping}
    key = derived_music_key(chart.rhythm_slash.origin_music_key, selection)
    result = replace(chart, score_id='composition-' + key[:24], document_id='composition-' + key[:24],
        events=tuple(events), rhythm_slash=replace(chart.rhythm_slash, status=REALIZED,
            realization=_wire_value(RhythmRealization, mapping, 'rhythm_slash.realization')),
        musical=replace(chart.musical, composition=composition or _binding(chart, key, True)))
    result.validate()
    return result
