"""Portable replay of explicit harmonic time and modulation relationships.

No composer, pitch allocator, native provider or execution state is imported.
"""
from score_data_generator.notation.rule_sampling import POLICIES as RULE_SAMPLING_POLICIES
from fractions import Fraction

from .contract import require
from .grouped_graph import _ratio
from .grammar_plan import _active, _signature
from score_data_generator.notation.harmony_timeline import POLICY, validate_partition
from score_data_generator.notation.structured_harmony import recipe_tones

NATURAL = (0, 2, 4, 5, 7, 9, 11)


def root_in(state, degree):
    tonic = (4 * state['concert_key_fifths'] + (5 if state['key_mode'] == 'minor' else 0)) % 7
    step = 'cdefgab'[(tonic + degree - 1) % 7]
    alter = _signature(step, state['concert_key_fifths'])
    if state['key_mode'] == 'minor' and (state['minor_policy'] == 'harmonic' and degree == 7
            or state['minor_policy'] == 'melodic' and degree in (6, 7)):
        alter += 1
    return step, alter


def spelled_tones(harmony):
    recipe = {k: harmony[k] for k in ('quality', 'degrees')}
    recipe['kind'] = harmony['harmony_kind']
    root = 'cdefgab'.index(harmony['root_step'])
    base = NATURAL[root] + harmony['root_alter']
    result = []
    for degree, interval in recipe_tones(recipe, policy_id=POLICY):
        octaves, step = divmod(root + degree - 1, 7)
        result.append(('cdefgab'[step], base + interval - (12 * octaves + NATURAL[step])))
    return tuple(result)


def roman(harmony, degree):
    recipe = {'kind': harmony['harmony_kind'], 'quality': harmony['quality'], 'degrees': harmony['degrees']}
    tones = dict(recipe_tones(recipe, policy_id=POLICY))
    letters = ('I', 'II', 'III', 'IV', 'V', 'VI', 'VII')[degree - 1]
    if tones.get(3) == 3:
        letters = letters.lower()
    suffix = 'o7' if tones.get(5) == 6 and tones.get(7) == 9 else ('maj7' if tones.get(7) == 11 else '7' if 7 in tones else '')
    return letters + suffix


def validate_scope(source, plan, harmony):
    from .tonal_context import validate_tonal_source
    from score_data_generator.notation.sectional_form import selected_v2, normalize as normalize_form
    from score_data_generator.notation.metric_rhythm import selected as metric_selected
    grammar = (source.get('grammar_plan') or {}).get('policy', {})
    long_form = selected_v2(grammar)
    if long_form:
        require(metric_selected(grammar) and grammar['section_form'] == normalize_form(grammar['section_form'], len(source.get('measures', []))), 'HARMONY_TIMELINE_SECTION_FORM_SCOPE')
    require(plan.get('schedule_policy') == POLICY and grammar.get('tonal_context', {}).get('policy_id') in ('tonal-sections-v2', 'tonal-sections-v3') and (source.get('composition', {}).get('policy_id') == 'composable-music-v1') and (source.get('family') in {'piano_grand_staff', 'ensemble_score_bounded'}) and (4 <= len(source.get('measures', [])) <= 128 if long_form else len(source.get('measures', [])) == 8), 'HARMONY_TIMELINE_COMPONENT_SCOPE')
    validate_tonal_source(source)
    from score_data_generator.notation.rule_sampling import selected as rule_selected
    rule_tab = rule_selected(source.get('score_variation')) and source['score_variation']['policy']['sampling']['logical_family'] == 'fretted_guitar'
    require(not any((source.get(k) for k in (*(() if rule_tab else ('tablature',)), 'rhythm_section', 'harmony_bass', 'piano_layout', 'ensemble_interaction'))), 'HARMONY_TIMELINE_OPTIONAL_SCOPE')
    if source['family'] == 'piano_grand_staff':
        require(source.get('polyphony', {}).get('policy', {}).get('policy_id') in {'grouped-piano-accompaniment-v2', *({'planned-piano-textures-v1', 'planned-piano-textures-v2', 'planned-piano-textures-v3', 'difficulty-planned-piano-textures-v1', 'rule-planned-piano-textures-v1'} if 'score_variation' in source else set())} and (source.get('voicing', {}).get('policy', {}).get('policy_id') in {'spelled-four-note-voicing-v1', 'constrained-spelled-voicing-v2'} or (source.get('polyphony', {}).get('policy', {}).get('policy_id') == 'rule-planned-piano-textures-v1' and source.get('score_variation', {}).get('policy', {}).get('policy_id') in RULE_SAMPLING_POLICIES)) and (grammar.get('continuity', {}).get('policy_id') == 'role-aware-phrase-continuity-v3'), 'HARMONY_TIMELINE_PIANO_COMPONENTS')
    else:
        require(('part_rhythm_plan' in grammar or (long_form and metric_selected(grammar))) and 'instrumentation' in source, 'HARMONY_TIMELINE_INSTRUMENTAL_COMPONENTS')


def validate_timeline(source, policy):
    require(policy == validate_partition(policy, {m['number']: _ratio(m['duration']) for m in source['measures']}),
        'HARMONY_TIMELINE_CANONICAL')
    actual = source['harmonies']
    from score_data_generator.notation.guitar_realization import selected as event_guitar_selected
    chart=source.get('tablature',{}).get('harmony_chart')
    guitar_event=chart is not None and event_guitar_selected(chart['policy'])
    guitar_goal = False
    goal_locks = set()
    if guitar_event:
        from score_data_generator.notation.guitar_chart import validate_source as validate_chart
        from score_data_generator.notation.harmonics import mapping_offset
        from .harmonics import validate_harmonics
        validate_harmonics(source)
        validate_chart(source)
        from score_data_generator.notation.guitar_realization import selected_goal
        guitar_goal = selected_goal(chart['policy'])
        if guitar_goal:
            # validate_chart independently rebuilt this exact finite allocation,
            # including every structural, explicit, tie, hold and cadence lock.
            goal_locks = {(r['voice_id'], r['measure_index'], _ratio(r['onset']))
                for r in chart['goal_allocation']['locks']}
        shape_bass={r['harmony_id']:min(p for p in r['sounding_midi'] if p is not None) for r in chart['voicings']}
    require(len(actual) == len(policy['events']), 'HARMONY_TIMELINE_EVENT_MEMBERSHIP')
    from .constrained_voicing import expected_passings
    passings, _ = expected_passings(source)
    from score_data_generator.notation.constrained_voicing import selected as constrained_selected
    from score_data_generator.notation.developed_bass import joint_members_selected
    joint_bass_voices = frozenset()
    voicing = source.get('voicing', {}).get('policy')
    if constrained_selected(voicing) and joint_members_selected(source.get('score_variation')):
        grammar = source['grammar_plan']['policy']
        excluded = {w['voice_id'] for w in voicing['passing']['windows']}
        excluded.update(t['voice_id'] for t in grammar.get('state_context', {}).get('ties', ()))
        if 'relation:tie' in grammar.get('rhythm_targets', ()):
            excluded.update(v['voice_id'] for v in source['voices'] if v['role'] == 'bass')
        joint_bass_voices = frozenset(v['voice_id'] for v in source['voices']
            if v['role'] == 'bass' and v['voice_id'] not in excluded)
    previous = {}
    for declared, harmony in zip(policy['events'], actual, strict=True):
        anchor = harmony['anchor']
        require(anchor['measure_index'] == declared['measure_index']
            and _ratio(anchor['onset']) == Fraction(*declared['onset'])
            and _ratio(harmony['duration']) == Fraction(*declared['duration']), 'HARMONY_TIMELINE_EXACT_INTERVAL')
        if harmony['harmony_kind'] == 'no_chord':
            continue
        state = _active(source['state_timeline'], anchor['staff_id'], anchor['measure_index'], _ratio(anchor['onset']))
        step, alter = root_in(state, declared['root_degree'])
        require((harmony['root_step'], harmony['root_alter']) == (step, alter + declared['root_alter']),
            'HARMONY_TIMELINE_ROOT_AUTHORITY')
        tones = dict(zip((d for d, _ in recipe_tones(policy['symbols'][declared['recipe_ref']], policy_id=POLICY)),
            spelled_tones(harmony), strict=True))
        degree = declared['bass']['degree']
        require((harmony['bass_step'], harmony['bass_alter']) == (tones[degree] if degree != 1 else (None, 0)),
            'HARMONY_TIMELINE_BASS_AUTHORITY')
        bass_step, bass_alter = tones[degree]
        bass_midi = (12 * (declared['bass']['octave'] + 1) + NATURAL['cdefgab'.index(bass_step)] + bass_alter
            if 'octave' in declared['bass'] else None)
        bass_voices = {v['voice_id'] for v in source['voices'] if v['role'] == 'bass'}
        attack_indices = {}
        for event in source['events']:
            if (event['voice_id'] in bass_voices and event['measure_index'] == declared['measure_index']
                    and Fraction(*declared['onset']) <= _ratio(event['onset']) < Fraction(*declared['onset']) + Fraction(*declared['duration'])):
                passing = passings.get((event['voice_id'], event['measure_index'], _ratio(event['onset'])))
                if bass_midi is not None or passing is not None:
                    expected_midi = passing[0] if passing is not None else bass_midi
                    require(all(n['sounding_midi'] - (mapping_offset(source,n['note_id']) if guitar_event else 0) == expected_midi for n in event['notes']),
                        'HARMONY_TIMELINE_BASS_OCTAVE')
                elif event['notes'] and guitar_event:
                    # The new chart owns the physical root/slash octave jointly
                    # with all occupied strings, rather than the monophonic
                    # register-center optimizer used by the old instrumental path.
                    require(len(event['notes'])==1, 'HARMONY_TIMELINE_GUITAR_BASS_LEAF')
                    note=event['notes'][0]; base=note['sounding_midi']-mapping_offset(source,note['note_id'])
                    interior = guitar_goal and (event['voice_id'], event['measure_index'],
                        _ratio(event['onset'])) not in goal_locks
                    _guitar_bass_note(note, base, source['parts'][0],
                        shape_bass[harmony['harmony_id']], (bass_step, bass_alter),
                        tuple(tones.values()), interior=interior)
                elif event['notes']:
                    from score_data_generator.notation.developed_bass import domain, octave_selected as selected, monophonic_choice
                    from score_data_generator.notation.register_plan import window_for
                    require(selected(source.get('score_variation')), 'HARMONY_TIMELINE_AUTOMATIC_BASS_CONTEXT')
                    voice=event['voice_id']; phrase=next(p for p in source['grammar_plan']['phrases']
                        if p['voice_id']==voice and p['start_measure']<=event['measure_index']<=p['end_measure'])
                    window=window_for(source['register_plan'],voice,event['measure_index'])
                    cadence=(phrase['cadence']!='continuation' and event['measure_index']==phrase['end_measure']
                        and _ratio(event['onset'])+_ratio(event['duration'])
                            ==_ratio(source['measures'][event['measure_index']-1]['duration']))
                    if voice in joint_bass_voices:
                        from score_data_generator.notation.developed_bass import joint_member_domain
                        members=joint_member_domain(source['score_variation'],voice,event['measure_index'],
                            attack_indices.get(voice,0),harmony,declared,window,cadence=cadence)
                        values=tuple(value for _,value in members)
                    else:
                        values,_=domain(source['score_variation'],voice,event['measure_index'],attack_indices.get(voice,0),
                            harmony,declared,window,cadence=cadence)
                    require(len(event['notes'])==1 and event['notes'][0]['sounding_midi'] in {v[0] for v in values},
                        'HARMONY_TIMELINE_AUTOMATIC_BASS_DOMAIN')
                    note = event['notes'][0]; written = note['written_pitch']
                    voice_spec = next(v for v in source['voices'] if v['voice_id'] == voice)
                    part = next(p for p in source['parts'] if p['part_id'] == voice_spec['part_id'])
                    concert_degree = written['octave'] * 7 + 'cdefgab'.index(written['step']) + part['transposition_diatonic']
                    require(any(v[0] == note['sounding_midi'] and v[1] == concert_degree for v in values),
                        'HARMONY_TIMELINE_AUTOMATIC_BASS_SPELLING')
                    if 'voicing' not in source:
                        chosen=monophonic_choice(values,window['center_midi'],previous.get(voice))
                        require(event['notes'][0]['sounding_midi']==chosen[0],'HARMONY_TIMELINE_BASS_SELECTION')
                if event['notes']:
                    previous[event['voice_id']]=event['notes'][0]['sounding_midi']
                    attack_indices[event['voice_id']]=attack_indices.get(event['voice_id'],0)+1
    validate_modulations(source, policy)


def _guitar_bass_note(note, base, part, structural, declared, tones, *, interior):
    """Root/slash remains structural; only validated v2 interior attacks move."""
    written = note['written_pitch']
    if interior:
        require((written['step'], written['alter']) in tones,
            'HARMONY_TIMELINE_GUITAR_INTERIOR_MEMBER')
    else:
        step, alter = declared
        require(base == structural and base % 12 == (NATURAL['cdefgab'.index(step)] + alter) % 12,
            'HARMONY_TIMELINE_GUITAR_STRUCTURAL_BASS')
        require((written['step'], written['alter']) == declared,
            'HARMONY_TIMELINE_GUITAR_BASS_SPELLING')
    require(12 * (written['octave'] + 1) + NATURAL['cdefgab'.index(written['step'])]
        + written['alter'] + part['transposition_semitones'] == base,
        'HARMONY_TIMELINE_GUITAR_BASS_SPELLING')


def validate_developed_rhythm(source, voice):
    """Check actual held/pulsed/member cells at each immutable harmony interval."""
    from score_data_generator.notation.developed_bass import rhythm
    from .accompaniment_patterns import ordinary_beam_ids
    display_beams = ordinary_beam_ids(source)
    for declared in source['structured_harmony']['policy']['events']:
        number = declared['measure_index']
        onset = Fraction(*declared['onset'])
        duration = Fraction(*declared['duration'])
        cells = [c for c in source['grammar_plan']['cells'] if c['voice_id'] == voice and c['measure_index'] == number and (onset <= _ratio(c['onset']) < onset + duration)]
        expected = rhythm(source['score_variation'], voice, number, duration, fixed='octave' in (declared['bass'] or {}), onset=onset)
        require(len(cells) == len(expected), 'DEVELOPED_BASS_RHYTHM_COUNT')
        events = {e['event_id']: e for e in source['events']}
        cursor = onset
        for cell, (base, dots, rest) in zip(cells, expected, strict=True):
            wire = {'base': base, 'dots': dots, 'tuplet_ratio': None}
            require(cell['durations'] == [wire] and _ratio(cell['onset']) == cursor and (len(cell['event_ids']) == 1), 'DEVELOPED_BASS_RHYTHM_CELL')
            event = events[cell['event_ids'][0]]
            from score_data_generator.notation.variation_context import part_complexity
            if part_complexity(source.get('score_variation')):
                require(bool(event['notes']) != rest, 'DEVELOPED_BASS_PLANNED_REST')
            actual_duration = Fraction(2 ** (dots + 1) - 1, base * 2 ** dots)
            require(event['notated_duration'] == wire and _ratio(event['duration']) == actual_duration
                and _ratio(event['onset']) == cursor and (event['beam_group_id'] is None
                    or event['beam_group_id'] in display_beams) and not event['tuplet_group_id'],
                'DEVELOPED_BASS_RHYTHM_ACTUAL')
            cursor += actual_duration
        require(cursor == onset + duration, 'DEVELOPED_BASS_RHYTHM_CLOSURE')


def validate_modulations(source, policy):
    grammar = source['grammar_plan']['policy']
    selected = grammar['tonal_context']
    from score_data_generator.notation.modulation import normalize
    require(selected == normalize(selected), 'MODULATION_CANONICAL_SELECTION')
    rows = {d['event_id']: h for d, h in zip(policy['events'], source['harmonies'], strict=True)}
    changes = {r['measure_index']: r for r in grammar['key_changes']}
    for relation in selected['modulations']:
        number = relation['key_change_measure']
        require(number in changes and all(key in rows for key in
            (relation['before_harmony'], relation['after_harmony'], *relation['cadence'])), 'MODULATION_REFERENCE')
        before, after = (rows[relation[k]] for k in ('before_harmony', 'after_harmony'))
        require(before['anchor']['measure_index'] < number
            and after['harmony_kind'] == before['harmony_kind'] == 'chord', 'MODULATION_BOUNDARY')
        staff = before['anchor']['staff_id']
        old = _active(source['state_timeline'], staff, number - 1, Fraction(0))
        new = _active(source['state_timeline'], staff, number, Fraction(0))
        require((old['concert_key_fifths'], old['key_mode'], old['minor_policy']) !=
            (new['concert_key_fifths'], new['key_mode'], new['minor_policy']), 'MODULATION_CHANGED_KEY')
        if selected['policy_id']=='tonal-sections-v3':
            from .advanced_tonality import validate_modulation
            validate_modulation(source,relation,rows,old,new)
            continue
        for h, state, degree, function in ((before, old, relation['old_degree'], relation['old_function']),
                (after, new, relation['new_degree'], relation['new_function'])):
            require((h['root_step'], h['root_alter']) == root_in(state, degree)
                and function == roman(h, degree), 'MODULATION_FUNCTION_AND_ROOT')
        if relation['kind'] == 'common_chord_pivot':
            require(before is after, 'MODULATION_PIVOT_SINGLE_EVENT')
            for state in (old, new):
                scale = {root_in(state, d) for d in range(1, 8)}
                require(set(spelled_tones(before)) <= scale, 'MODULATION_PIVOT_SHARED_SPELLING')
        else:
            def pcs(h):
                return {(NATURAL['cdefgab'.index(s)] + a) % 12 for s, a in spelled_tones(h)}
            require(after['anchor']['measure_index'] == number and _ratio(after['anchor']['onset']) == 0
                and before is not after and pcs(before) == pcs(after) and len(pcs(before)) == 4
                and spelled_tones(before) != spelled_tones(after)
                and all(dict(recipe_tones(
                    {'kind': h['harmony_kind'], 'quality': h['quality'], 'degrees': h['degrees']}, policy_id=POLICY))
                    == {1: 0, 3: 3, 5: 6, 7: 9} for h in (before, after)), 'MODULATION_DIM7_REINTERPRETATION')
            incoming = {r['event_ids'][-1] for r in source['relations'] if r['kind'] == 'tie'}
            attacks = [e for e in source['events'] if e['measure_index'] == number and e['notes']]
            require(attacks and not any(e['event_id'] in incoming for e in attacks), 'MODULATION_EXPLICIT_REATTACK')
        dominant, tonic = (rows[k] for k in relation['cadence'])
        require(dominant['anchor']['measure_index'] >= number
            and (dominant['anchor']['measure_index'], _ratio(dominant['anchor']['onset'])) <
                (tonic['anchor']['measure_index'], _ratio(tonic['anchor']['onset']))
            and (tonic['root_step'], tonic['root_alter']) == root_in(new, 1)
            and (dominant['root_step'], dominant['root_alter']) in {root_in(new, 5), root_in(new, 7)}
            and tonic['quality'] in ({'minor', 'minor7'} if new['key_mode'] == 'minor' else {'major', 'major7'})
            and dominant['quality'] in ({'diminished7'} if (dominant['root_step'], dominant['root_alter']) == root_in(new, 7) else {'dominant7'}),
            'MODULATION_DESTINATION_CADENCE')
