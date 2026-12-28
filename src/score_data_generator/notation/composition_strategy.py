"""Current section, material, role and metric planning contract."""
from copy import deepcopy
from fractions import Fraction
from functools import lru_cache
from itertools import product
from .meter_timeline import GROUPS, group_intervals, normalize_groups
from .sectional_form import normalize as normalize_form, transform_motive
from .rule_sampling import choose
from .instrumental_strategy import POLICY as INSTRUMENTAL_POLICY, ALGORITHM as INSTRUMENTAL_ALGORITHM
POLICY = INSTRUMENTAL_POLICY
FORMS = ('auto','binary','ternary','rondo','theme_variations','through_composed')

def selected(value):
    return type(value) is dict and 'composition_strategy' in value

def normalize(value):
    from .instrumental_strategy import check_selection
    from .strategy_meter import normalize_selection
    if type(value) is not dict or value.get('policy_id') != INSTRUMENTAL_POLICY:
        raise ValueError('CURRENT_COMPOSITION_STRATEGY_POLICY')
    allowed={'policy_id','strategy','beat_groups','difficulty','form','meter_timeline',
        'meter_timeline_auto','tuplet','instrumental_polyphony','section_strategy_pattern',
        'shared_resources','technique_state_plan','tonal_context','selection_mode','phrase_interaction','surface_policy',
        'development_scope'}
    if set(value)-allowed or not {'policy_id','strategy','beat_groups','difficulty','form'} <= set(value):
        raise ValueError('CURRENT_STRATEGY_FIELDS')
    check_selection(value)
    if 'development_scope' in value and (value['development_scope'] != 'independent'
            or 'selection_mode' not in value):
        raise ValueError('INDEPENDENT_DEVELOPMENT_REQUIRES_SELECTION_LAW')
    if 'surface_policy' in value:
        if value['surface_policy'] not in ('strict_field', 'tonal_steps'):
            raise ValueError('PHRASE_SURFACE_POLICY')
        if value['surface_policy'] == 'tonal_steps' and not (
                value.get('tonal_context') and value.get('selection_mode')):
            raise ValueError('PHRASE_SURFACE_TONAL_CONTEXT')
    if 'phrase_interaction' in value and value['phrase_interaction'] not in (
            'auto', 'handoff', 'held_answer', 'ostinato'):
        raise ValueError('PHRASE_INTERACTION_SELECTION')
    if value['strategy'] not in ('line_first','sonority_process_first','section_sequence') or value['difficulty'] not in ('D1','D2','D3','D4','D5') or value['form'] not in FORMS:
        raise ValueError('CURRENT_STRATEGY_SELECTION')
    if type(value['beat_groups']) is not list or not value['beat_groups'] or any(type(n) is not int or n<=0 for n in value['beat_groups']):
        raise ValueError('CURRENT_STRATEGY_BEAT_GROUPS')
    if 'tuplet' in value and value['tuplet'] not in ('none','triplet'):
        raise ValueError('CURRENT_STRATEGY_TUPLET')
    from .instrument_resources import POLICY as RESOURCE_POLICY
    if 'shared_resources' in value and value['shared_resources'] != RESOURCE_POLICY:
        raise ValueError('SHARED_RESOURCE_SELECTION')
    from .instrument_techniques import SHARED_STATE_POLICY
    if 'technique_state_plan' in value and (value.get('shared_resources') is None or value['technique_state_plan'] != SHARED_STATE_POLICY):
        raise ValueError('SHARED_TECHNIQUE_STATE_SELECTION')
    current = deepcopy(value)
    if 'selection_mode' in current:
        from .selection_law import normalize_mode
        current['selection_mode'] = normalize_mode(current['selection_mode'])
    if 'tonal_context' in current:
        from .authority_boundaries import normalize_tonal_context
        current['tonal_context'] = normalize_tonal_context(current['tonal_context'])
    current.setdefault('shared_resources', RESOURCE_POLICY)
    return normalize_selection(current)

def validate_intent(intent, family):
    from .instrumental_strategy import frame_limit
    if 'staffed_chord_symbols' in intent.get('page_layout', {}):
        strategy = intent.get('composition_strategy', {})
        if (family != 'lead_sheet' or intent['page_layout']['staffed_chord_symbols'] is not True
            or strategy.get('strategy') != 'section_sequence' or 'functional' not in strategy.get('section_strategy_pattern', ())):
            raise ValueError('STAFFED_CHORD_SYMBOLS_REQUIRE_SOURCE_HARMONY')
    s = normalize(intent.get('composition_strategy'))
    required = {'schema_version', 'composition_strategy', 'measure_count', 'page_count', 'meter_count', 'meter_unit', 'part_count', 'texture', 'concert_fifths', 'register_profile', 'time_controls', 'navigation', 'rest_plan', 'harmony', 'targets', 'composition', 'page_layout'}
    optional_tempo = {'tempo_timeline'}
    if set(intent) - optional_tempo - {'instrumentation', 'notation', 'tablature', 'ensemble_context'} != required or intent['schema_version'] != 'sdg_musical_intent' or family not in {'piano_grand_staff', 'ensemble_score_bounded', 'lead_sheet', 'piano_vocal', 'choir_satb_open'} or (type(intent['measure_count']) is not int) or (not 8 <= intent['measure_count'] <= frame_limit(s)) or (intent['page_count'] != 1) or (type(intent['concert_fifths']) is not int) or (not -4 <= intent['concert_fifths'] <= 4) or (intent['register_profile'] != 'normal') or (intent['rest_plan'] != 'none') or (intent['harmony'] is not None):
        raise ValueError('PROCEDURAL_STRATEGY_CONTEXT')
    from .strategy_navigation import normalize as normalize_navigation
    normalize_navigation(intent['navigation'],intent['measure_count'])
    normalize_groups((intent['meter_count'], intent['meter_unit']), s['beat_groups'])
    if 'meter_timeline' in s:
        from .meter_timeline import normalize_timeline
        normalize_timeline(s['meter_timeline'], initial_meter=(intent['meter_count'], intent['meter_unit']), initial_groups=s['beat_groups'])
        if any((c['measure_index'] > intent['measure_count'] for c in s['meter_timeline']['changes'])):
            raise ValueError('PROCEDURAL_METER_MEASURE_RANGE')
    names = []
    if family == 'piano_grand_staff':
        if 'instrumentation' in intent or intent['part_count'] != 1 or intent['texture'] != 'broken_chord_bass':
            raise ValueError('PROCEDURAL_STRATEGY_PIANO_TOPOLOGY')
    elif family in ('piano_vocal', 'choir_satb_open'):
        from .score_formats import FIXED_SCORES
        instruments, texture = FIXED_SCORES[family]
        if ('instrumentation' in intent or intent['part_count'] != len(instruments)
                or intent['texture'] != texture or s.get('instrumental_polyphony')):
            raise ValueError('STRATEGY_FIXED_SCORE_TOPOLOGY')
        names = list(instruments)
    elif 'instrumentation' in intent:
        from .instrumentation import normalize_declaration
        inst = normalize_declaration(intent['instrumentation'])
        names = [p['instrument_id'] for p in inst['parts']]
        allowed = [['violin', 'violin', 'viola', 'cello'], ['flute', 'clarinet_bb', 'cello'], ['flute'], ['oboe'], ['clarinet_bb'], ['marimba']]
        allowed += [['guitar'], ['alto_sax_eb'], ['trumpet_bb'], ['horn_f'], ['flute', 'horn_f', 'violin', 'viola', 'cello', 'snare']]
        from .instrument_resources import selected as shared_selected, validate_parts
        shared = shared_selected(s)
        if shared:
            validate_parts(inst['parts'])
        if not shared and names not in allowed or inst != intent['instrumentation'] or intent['part_count'] != len(names) or (intent['texture'] != 'roles'):
            raise ValueError('PROCEDURAL_STRATEGY_INSTRUMENT_CAPABILITY')
        polyphony = s.get('instrumental_polyphony', False)
        if polyphony and (names not in (['guitar'], ['marimba'])
                or inst['policy_id'] != 'bounded-instrumental-voices-v1'
                or inst['parts'][0]['voice_count'] != 2):
            raise ValueError('INSTRUMENTAL_SELECTED_VOICE_BINDING')
        if not polyphony and any((p['voice_count'] != 1 for p in inst['parts'])):
            raise ValueError('INSTRUMENTAL_UNSELECTED_POLYPHONY')
    elif family != 'lead_sheet' or intent['part_count'] != 1:
        raise ValueError('PROCEDURAL_STRATEGY_TOPOLOGY')
    from .instrument_resources import tonal_surface_capable
    if s.get('surface_policy') == 'tonal_steps' and ('ensemble_context' in intent
            or not tonal_surface_capable(names or ('piano' if family == 'piano_grand_staff' else 'oboe',))):
        raise ValueError('PHRASE_SURFACE_INSTRUMENT_CONTEXT')
    if 'ensemble_context' in intent:
        from .ensemble_context import normalize as normalize_context
        if family != 'ensemble_score_bounded' or not shared_selected(s):
            raise ValueError('CURRENT_ENSEMBLE_SHARED_RESOURCES_REQUIRED')
        normalize_context(intent['ensemble_context'], instrumentation=intent.get('instrumentation'), measure_count=intent['measure_count'])
    if 'tablature' in intent:
        if names != ['guitar']:
            raise ValueError('PROCEDURAL_STRATEGY_TAB_CAPABILITY')
        _tab_pitch_domains(intent['tablature'], intent['instrumentation'])
    elif 'instrumentation' in intent and names == ['guitar']:
        raise ValueError('PROCEDURAL_STRATEGY_GUITAR_SETUP_REQUIRED')
    from .music_features import normalize_selector
    normalize_selector(intent['composition'], canonical=True)
    if intent['composition']['harmony_display_selection'] != 'explicit':
        raise ValueError('PROCEDURAL_STRATEGY_NO_FUNCTIONAL_DISPLAY')
    from .document_presentation import validate_tempo_request
    if 'tempo_timeline' in intent:
        from .tempo_timeline import check_controls, BAR_POLICY
        if intent['tempo_timeline'] != {'policy_id': BAR_POLICY}:
            raise ValueError('STRATEGY_TEMPO_TIMELINE_SCOPE')
        check_controls(intent['time_controls'], intent['measure_count'], intent['tempo_timeline'])
    validate_tempo_request(intent['page_layout'], intent['time_controls'], intent.get('tempo_timeline'))
    if 'notation' in intent:
        from .composable_expressions import check_selection
        check_selection(intent['notation'], measure_count=intent['measure_count'])
        targets = {'dynamic:p', 'dynamic:mf', 'dynamic:f', 'articulation:staccato', 'articulation:tenuto', 'articulation:accent'}
        targets |= {'hairpin:cres', 'hairpin:dim', 'breath:comma', 'pedal:span', 'relation:slur'}
        from .attachment_plan import selected as combined_selected
        if combined_selected(intent['notation']):
            # The common owner already checked each explicit target and its exact union.
            targets |= {row['target'] for row in intent['notation']['occurrence_plan']['occurrences']}
        from .instrument_resources import selected as shared_selected
        if shared_selected(s):
            from .expression_plan import RESOURCE_POINTS
            targets |= RESOURCE_POINTS
            if 'pedal:span' in intent['notation']['targets'] and family != 'piano_grand_staff' and ('piano' not in names):
                raise ValueError('EXPRESSION_CONTEXT_PIANO_PART_REQUIRED')
        if not set(intent['notation']['targets']) <= targets:
            raise ValueError('PROCEDURAL_STRATEGY_NOTATION_SCOPE')

def pick(seed, *address, values, costs=None, policy=POLICY):
    if not values:
        raise ValueError('PROCEDURAL_STRATEGY_EMPTY_LEGAL_DOMAIN')
    return choose([policy, seed, *address], values, costs=costs)

def _sections(seed, count, form, *, policy=POLICY, mode=None):
    from score_data_generator.contracts.composition_strategy import StrategySection

    def draw(*args, **kwargs):
        return pick(*args, policy=policy, **kwargs)
    form = draw(seed, 'form', values=FORMS[1:]) if form == 'auto' else form
    k = {'binary': 2, 'ternary': 3, 'rondo': 5, 'theme_variations': 4, 'through_composed': 4}[form]
    minimum = 1 if count < 2 * k else 2
    lengths = []
    remaining = count
    if mode:
        from .selection_law import laws_for
        from .rule_sampling import choose as choose_length
        from .development_arc import suffix_count
        law, = laws_for(mode, seed, 'phrase_proportions', (form,))
    for i in range(k - 1):
        legal = tuple((n for n in range(minimum, min(32, remaining - minimum * (k - i - 1)) + 1) if minimum * (k - i - 1) <= remaining - n <= 32 * (k - i - 1)))
        if mode:
            # The name fixes reference topology, not bar numbers. Use the
            # actual remaining span; returns can recall an opening length.
            returning = (form == 'rondo' and i > 0 and i % 2 == 0)
            typical = lengths[0] if returning else Fraction(remaining,k-i)
            n = choose_length([policy, seed, 'section_span', form, i, *lengths], legal,
                              weights=[suffix_count(remaining-n, (minimum,)*(k-i-1)) for n in legal]
                              if law == 'free' else None,
                              costs=[abs(n-typical) for n in legal] if law != 'free' else None)
        else:
            n = draw(seed, 'section_length', i, values=legal, costs=[abs(n - Fraction(count, k)) for n in legal])
        lengths.append(n)
        remaining -= n
    lengths.append(remaining)
    rows = []
    start = 1
    for i, n in enumerate(lengths):
        ref = 0 if form == 'ternary' and i == k - 1 or (form == 'rondo' and i > 0 and (i % 2 == 0)) or (form == 'theme_variations' and i > 0) else None
        transform = ('identity' if form in ('ternary', 'rondo') else draw(seed, 'section_transform', i, values=('inversion', 'retrograde', 'rotate'))) if ref is not None else 'identity'
        function = 'statement' if i == 0 else 'return' if ref is not None else 'contrast' if i % 2 else 'development'
        rows.append(StrategySection('section_' + str(i + 1), start, start + n - 1, function, ref, transform))
        start += n
    return tuple(rows)

def plan(selection, seed, count, voices, parts, *, meter, pitch_domains=None, concert_fifths=0, ensemble_context=None, string_setups=()):
    from score_data_generator.contracts.composition_strategy import ProceduralStrategySelection, StrategyLine, StrategyContact, StrategyField, StrategyWindow, ProceduralStrategyPlan
    selection = normalize(selection)
    groups = normalize_groups(meter, selection['beat_groups'])
    from .strategy_materials import plan as material_plan
    return material_plan(selection, seed, count, voices, parts, meter=meter, pitch_domains=pitch_domains, concert_fifths=concert_fifths, ensemble_context=ensemble_context, string_setups=string_setups)

def metric_for_plan(plan, count):
    from .strategy_meter import metrics
    return metrics(plan, count)

def _ranked_spellings(midi, key_fifths, transposition_semitones=0, *, mode='major', minor_policy='natural'):
    """Rank written spellings in the actual tonal context, never change MIDI."""
    from .voicing import NATURAL, pitch
    from .tonal_grammar import scale_spell
    written = midi - transposition_semitones
    # There are only two possible registers at a chromatic seam (B#/Cb).
    # Preserve the old octave, degree and accidental tie order exactly.
    candidates = []
    for octave in range(max(0, (written-1)//12-1), min(9, (written+1)//12)):
        for step, natural in NATURAL.items():
            alter = written - 12*(octave+1) - natural
            if -1 <= alter <= 1:
                candidates.append(pitch(step, octave, alter))
    if mode == 'minor':
        # A raised scale degree may need a double accidental in a legal key.
        # Add only its exact scale spelling, not a wider pitch/voicing domain.
        candidates += [p for octave in range(0, 9) for step in range(7)
            if (p := scale_spell(7*octave+step, key_fifths, mode, minor_policy))[0] == written
            and p not in candidates]
    return tuple(sorted(candidates, key=lambda p: (p[2] != scale_spell(p[1], key_fifths, mode, minor_policy)[2], abs(p[2]), 'cdefgab'[p[1] % 7])))

def spell_sounding_pitch(midi, key_fifths, transposition_semitones=0, *, mode='major', minor_policy='natural'):
    return _ranked_spellings(midi, key_fifths, transposition_semitones, mode=mode, minor_policy=minor_policy)[0]

def _joint_spellings(midis, key_fifths, transposition_semitones=0, *, mode='major', minor_policy='natural'):
    if not 1 <= len(midis) <= 4 or len(set(midis)) != len(midis):
        return None
    domains = tuple((_ranked_spellings(m, key_fifths, transposition_semitones, mode=mode, minor_policy=minor_policy) for m in midis))
    if any((not row for row in domains)):
        return None
    preferred = tuple((row[0] for row in domains))
    if len({p[1] for p in preferred}) == len(preferred):
        return preferred
    legal = []
    for row in product(*(tuple(enumerate(domain)) for domain in domains)):
        pitches = tuple((p for _, p in row))
        if len({p[1] for p in pitches}) == len(pitches):
            ranks = tuple((rank for rank, _ in row))
            legal.append(((sum(ranks), ranks), pitches))
    return min(legal, key=lambda row: row[0])[1] if legal else None

def spell_chord_pitches(midis, key_fifths, transposition_semitones=0, *, mode='major', minor_policy='natural'):
    """Choose joint spelling before events, preserving every legal first choice."""
    result = _joint_spellings(tuple(midis), key_fifths, transposition_semitones, mode=mode, minor_policy=minor_policy)
    if result is None:
        raise ValueError('PROCEDURAL_CHORD_WRITTEN_POSITION_DOMAIN_EMPTY')
    return result


def event_spelling_context(plan, voice_id, measure, onset, state, part):
    """Resolve selected tonal obligations before materializing written leaves.

    A prepared tie keeps its original context across a key boundary. Functional
    minor V/vii and boundary tendencies use the harmonic leading tone even when
    the surrounding line selected natural minor. Unselected/major stays exact.
    """
    result = (state.key_fifths, state.key_mode, state.minor_policy)
    tonal = plan.selection.tonal_context
    if tonal is None:
        return state.key_fifths, 'major', 'natural'
    if not (tonal.mode == 'minor' or any(r.mode == 'minor' for r in tonal.key_changes)):
        return result
    for row in plan.boundaries or ():
        positions = ((row.preparation_measure, row.preparation_onset),
            (row.measure_index, Fraction(0)), (row.measure_index, row.unit))
        if row.voice_id == voice_id and (measure, onset) in positions:
            written_key = row.concert_fifths - (7*part.transposition_semitones-12*part.transposition_diatonic)
            return written_key, row.mode, 'harmonic' if row.mode == 'minor' else row.minor_policy
    for row in plan.harmonic_intervals or ():
        if row.measure_index == measure and row.onset <= onset < row.onset+row.duration and row.mode == 'minor':
            return result[0], row.mode, ('harmonic' if row.degree in (5, 7)
                or row.minor_policy != 'natural' else row.minor_policy)
    return result

def chord_leaf_domain(pitch, candidates, key_fifths, transposition_semitones):
    return tuple(n for n in candidates if _joint_spellings((n, pitch), key_fifths, transposition_semitones) is not None)


def select_chord_leaf(seed, address, pitch, candidates, key_fifths, transposition_semitones=0, *, policy=POLICY, selection_law=None):
    """Keep addressed MIDI preference whenever a legal joint spelling exists."""
    legal = chord_leaf_domain(pitch, candidates, key_fifths, transposition_semitones)
    if not legal:
        raise ValueError('PROCEDURAL_CHORD_WRITTEN_POSITION_DOMAIN_EMPTY')
    if selection_law is not None:
        from .selection_law import draw
        # Filter actual joint spelling first. Free selection gives every legal
        # sounding lower leaf one ticket, with no hidden distance preference.
        return draw(selection_law,[policy,seed,*address],legal,
            costs=[abs(n-pitch) for n in legal])
    preferred = pick(seed, *address, values=candidates, costs=[abs(n - pitch) for n in candidates], policy=policy)
    return preferred if preferred in legal else pick(seed, *address, values=legal, costs=[abs(n - pitch) for n in legal], policy=policy)

def cells(plan, count, *, written_context=None, string_setups=()):
    if count != plan.sections[-1].end_measure:
        raise ValueError('PROCEDURAL_STRATEGY_SOURCE_LENGTH')
    if written_context is None:
        if plan.chord_voices:
            raise ValueError('PROCEDURAL_CHORD_WRITTEN_CONTEXT_REQUIRED')
        written_context = {}
    elif type(written_context) is not dict or set(written_context) != {l.voice_id for l in plan.lines} or any((type(v) is not tuple or len(v) != 2 or any((type(n) is not int for n in v)) for v in written_context.values())):
        raise ValueError('PROCEDURAL_CHORD_WRITTEN_CONTEXT')
    from .strategy_materials import cells as material_cells
    return material_cells(plan, count, written_context=written_context, string_setups=string_setups)

def stages(intent):
    selection = normalize(intent['composition_strategy'])
    policy = selection['policy_id']
    algorithm = INSTRUMENTAL_ALGORITHM
    from .instrument_resources import selected as shared_selected, ALGORITHM as RESOURCE_ALGORITHM
    if shared_selected(selection):
        algorithm = RESOURCE_ALGORITHM
    rows = [dict(stage_id='frame', algorithm=policy, owner='composition.musical_score', requires=[], produces=['frame', 'topology']), dict(stage_id='composition_strategy', algorithm=algorithm, owner='notation.composition_strategy', requires=['frame', 'topology'], produces=['metric_sections', 'role_windows', 'line_materials', 'pitch_fields']), dict(stage_id='events', algorithm=algorithm, owner='composition.planned_strategy', requires=['frame', 'topology', 'metric_sections', 'role_windows', 'line_materials', 'pitch_fields'], produces=['events'])]
    rows[1]['produces'] += ['motif_placements', 'rhythm_slots']
    rows[2]['requires'] += ['motif_placements', 'rhythm_slots']
    if selection.get('phrase_interaction') in ('held_answer', 'auto'):
        rows[1]['produces'].append('held_response_ending')
        rows[2]['requires'].append('held_response_ending')
    if selection.get('selection_mode') is not None:
        rows[1]['produces'] += ['field_clock', 'pitch_episodes', 'phrase_register_law']
        rows[2]['requires'] += ['field_clock', 'pitch_episodes', 'phrase_register_law']
        if selection.get('development_scope') == 'independent':
            rows[1]['produces'].extend(['window_pulse_contours','independent_slot_releases'])
            rows[2]['requires'].extend(['window_pulse_contours','independent_slot_releases'])
    if selection.get('surface_policy') == 'tonal_steps':
        rows[1]['produces'].append('tonal_surface_resolutions')
        rows[2]['requires'].append('tonal_surface_resolutions')
    if shared_selected(selection):
        rows[1]['produces'].append('instrument_resources')
        rows[2]['requires'].append('instrument_resources')
    if 'meter_timeline' in intent['composition_strategy'] or 'meter_timeline_auto' in intent['composition_strategy']:
        rows.insert(2, dict(stage_id='meter', algorithm='bar-meter-timeline-v3', owner='notation.meter_timeline', requires=['frame', 'metric_sections'], produces=['metric_context']))
        rows[3]['requires'].append('metric_context')
    if 'ensemble_context' in intent:
        rows.insert(1, dict(stage_id='ensemble_context', algorithm='player-instrument-context-v1',
            owner='notation.ensemble_strategy', requires=['frame','topology'],
            produces=['player_instrument_state','subgroup_activity','released_change_intervals']))
        next(r for r in rows if r['stage_id']=='composition_strategy')['requires'] += ['player_instrument_state','subgroup_activity','released_change_intervals']
    if selection.get('selection_mode') is not None:
        from .selection_law import REVISION as SELECTION_REVISION
        position = next(i for i, row in enumerate(rows) if row['stage_id'] == 'composition_strategy')
        rows[position]['requires'].append('musical_selection_laws')
        rows.insert(position, dict(stage_id='musical_selection', algorithm=SELECTION_REVISION,
            owner='notation.selection_law', requires=['frame', 'topology'],
            produces=['musical_selection_laws']))
    if 'tempo_timeline' in intent:
        rows.append(dict(stage_id='tempo_timeline', algorithm=intent['tempo_timeline']['policy_id'], owner='notation.tempo_timeline', requires=['events'], produces=['tempo_intervals']))
    if selection.get('technique_state_plan'):
        rows.append(dict(stage_id='instrument_techniques', algorithm=selection['technique_state_plan'], owner='notation.instrument_techniques', requires=['metric_sections', 'instrument_resources', 'events'], produces=['part_technique_state', 'technique_time_carriers']))
    if intent['navigation'] != 'none':
        rows.append(dict(stage_id='navigation',algorithm=intent['navigation']['policy_id'],owner='core.navigation',requires=['frame','events'],produces=['playback_visits']))
    if 'notation' in intent:
        from .composable_expressions import stage_for
        rows.append(deepcopy(stage_for(intent['notation'])))
    return rows

def _tab_pitch_domains(tab, instrumentation):
    """Pure closed guitar setup validation; no typed Score/composer import."""
    if (type(tab) is not dict or set(tab) != {'policy_id', 'parts', 'chord_diagrams'}
            or tab['policy_id'] != 'modern-string-tab-v2'
            or tab['chord_diagrams'] is not False
            or type(tab['parts']) is not list or len(tab['parts']) != 1):
        raise ValueError('PROCEDURAL_STRATEGY_TAB_SCOPE')
    row = tab['parts'][0]
    if type(row) is not dict or set(row) != {'part_id', 'open_midi', 'capo_fret', 'max_fret'} or len(instrumentation['parts']) != 1 or (instrumentation['parts'][0]['instrument_id'] != 'guitar') or (row['part_id'] != instrumentation['parts'][0]['part_id']) or (type(row['open_midi']) is not list or len(row['open_midi']) != 6 or any(type(n) is not int for n in row['open_midi']) or any(abs(a-b)>2 for a,b in zip(row['open_midi'], (64,59,55,50,45,40))) or any(a<=b for a,b in zip(row['open_midi'],row['open_midi'][1:]))) or (type(row['capo_fret']) is not int) or (not 0 <= row['capo_fret'] <= 5) or (type(row['max_fret']) is not int) or (not 5 <= row['max_fret'] <= 12):
        raise ValueError('PROCEDURAL_STRATEGY_TAB_SETUP')
    return {row['part_id']: tuple(sorted({p + row['capo_fret'] + f for p in row['open_midi'] for f in range(row['max_fret'] + 1)}))}

def pitch_domains_for_intent(intent, voices):
    if 'tablature' not in intent:
        return None
    from .instrument_resources import selected, string_role_domains
    if selected(intent.get('composition_strategy')):
        return string_role_domains(intent['tablature'], intent['instrumentation'], voices)
    domains = _tab_pitch_domains(intent['tablature'], intent['instrumentation'])
    return {v.voice_id: domains[v.part_id] for v in voices if v.part_id in domains}

def validate_music_bundle(music, family):
    """Explicit v5 all-parts join, retaining the existing bundle wire policy."""
    from .instrumentation import normalize_declaration
    selected = normalize(music.get('composition_strategy'))
    rows = normalize_declaration(music.get('instrumentation'))['parts']
    from .instrument_resources import selected as shared_selected, validate_parts
    shared = shared_selected(selected)
    if shared:
        validate_parts(rows)
    if family != 'ensemble_score_bounded' or (not shared and tuple((r['instrument_id'] for r in rows)) not in (('flute', 'clarinet_bb', 'cello'), ('violin', 'violin', 'viola', 'cello'))) or any((r['voice_count'] != 1 or (not shared and r['staff_type'] != 'standard') for r in rows)):
        raise ValueError('PROCEDURAL_ALL_PARTS_CAPABILITY')
    expected = dict(part_indices=list(range(1, len(rows) + 1)), page_count=1, compress_rests=False, written_policy='written', parent_count=None, bundle_policy=dict(policy_id='instrumental-all-parts-v2'))
    if 'ensemble_views' in music.get('views', {}):
        from .ensemble_display import normalize_views
        expected['ensemble_views'] = normalize_views(music['views']['ensemble_views'], music.get('ensemble_context'))
    if 'page_components' in music.get('views', {}):
        from .view_page_components import ViewPageComponents
        expected['page_components'] = ViewPageComponents.from_mapping(music['views']['page_components']).as_mapping()
    if music.get('views') != expected:
        raise ValueError('PROCEDURAL_ALL_PARTS_SELECTION')
    return expected

def validate_manifest_bundle(parent, source):
    """Reuse complete-parent membership and page authority; never cut views."""
    if source.get('composition_strategy', {}).get('selection', {}).get('policy_id') != INSTRUMENTAL_POLICY:
        raise ValueError('PROCEDURAL_ALL_PARTS_SOURCE')
    from .instrumental_views import validate_manifest_selection
    validate_manifest_selection(parent, source)
