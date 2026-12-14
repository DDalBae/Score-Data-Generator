"""Closed common-mode conjunction for the explicitly varied sustained piano."""

POLICY = "sustained-piano-polyphony-v3"


def normalize_polyphony(value, *, family=None, meter=None, measures=None, grammar=None):
    defaults = dict(policy_id=POLICY, texture="melody_arpeggio_bass", piano_voice_count=3,
        fast_base=16, climax_64=False, partial_ties=False, chord_size=3,
        min_fast_per_mille=750, min_overlap_per_mille=750)
    if type(value) is not dict or set(value)-set(defaults):
        raise ValueError("POLYPHONY_POLICY_FIELDS")
    row={**defaults,**value}
    if (row['policy_id']!=POLICY or row['texture'] not in {'melody_arpeggio_bass','chordal_melody','cross_staff_run'}
            or type(row['piano_voice_count']) is not int or row['piano_voice_count'] not in {3,4}
            or type(row['fast_base']) is not int or row['fast_base'] not in {16,32}
            or type(row['chord_size']) is not int or row['chord_size'] not in {2,3,4,5}
            or any(type(row[k]) is not bool for k in ('climax_64','partial_ties'))
            or any(type(row[k]) is not int or row[k]!=750 for k in ('min_fast_per_mille','min_overlap_per_mille'))):
        raise ValueError('POLYPHONY_POLICY_VALUE')
    if (family is not None and family!='piano_grand_staff' or measures is not None and measures!=8
            or meter is not None and tuple(meter) not in {(3,4),(4,4),(6,8)}):
        raise ValueError('POLYPHONY_V3_CLOSED_PIANO_FRAME')
    if grammar is not None:
        from .phrase_variation import normalize
        normalize(grammar.get('phrase_variation'))
        if (grammar.get('mode','major')!='major' or grammar.get('minor_policy','natural')!='natural'
                or grammar.get('key_changes') and 'state_context' not in grammar or grammar.get('pickup_duration') or grammar.get('midbar_clef')
                or set(grammar).intersection({'continuity','meter_timeline','nested_tuplet','mixed_tuplet'})):
            raise ValueError('POLYPHONY_V3_CLOSED_GRAMMAR')
        if 'state_context' in grammar:
            from .state_context import grammar_scope
            grammar_scope(grammar, family=family, meter=meter, measures=measures)
        if meter is not None and grammar.get('beat_groups') not in (None,[3,3] if tuple(meter)==(6,8) else [1]*meter[0]):
            raise ValueError('POLYPHONY_V3_METRIC_GROUPS')
    return row


def selected(value):
    if type(value) is not dict:
        return False
    poly = value.get("polyphony", {})
    return type(poly) is dict and poly.get("policy", poly).get("policy_id") == POLICY


def check_notation(value):
    from .occurrences import selected as occurrence_selected, check_selection as check_occurrences
    if occurrence_selected(value):
        check_occurrences(value)
        return
    from .span_context import selected, check_selection
    if selected(value):
        check_selection(value)
        return
    # The existing piano span allocator and independent span validator own
    # this selection. No point allocator, new pedal engine or loose fallback.
    if (type(value) is not dict or value.get("policy") != "common-pitched-notation-v1"
            or set(value) - {"policy", "targets", "joints", "spans", "fingering", "attachments"}
            or value.get("targets") != ["pedal:span"]
            or value.get("joints", []) != [] or value.get("spans", []) != []
            or value.get("fingering") is not None or value.get("attachments", {}) != {}):
        raise ValueError("PHRASE_PIANO_EXISTING_PEDAL_SELECTION")


def check_context(family, intent):
    from .phrase_variation import normalize
    grammar, poly = (intent.get('grammar', {}), intent.get('polyphony', {}))
    normalize(grammar.get('phrase_variation'))
    meter = (intent.get('meter_count'), intent.get('meter_unit'))
    normalize_polyphony(poly, family=family, meter=meter, measures=intent.get('measure_count'), grammar=grammar)
    page = intent.get('page_layout', {})
    from .span_context import selected as span_selected, check_repedal
    spans = span_selected(intent.get('notation'))
    if spans and ('pedal:span' in intent['notation'].get('targets', [])) != ('repedal' in intent):
        raise ValueError('PITCHED_SPAN_CONTEXT_SINGLE_PEDAL_AUTHORITY')
    if 'repedal' in intent and spans:
        check_repedal(intent['repedal'], intent['notation'], meter=meter)
    if family != 'piano_grand_staff' or not selected(intent) or intent.get('composition', {}).get('policy_id') != 'composable-music-v1' or ((intent.get('measure_count'), intent.get('page_count'), intent.get('part_count'), 0) != (8, 1, 1, 0)) or (intent.get('texture') != 'broken_chord_bass') or (intent.get('concert_fifths') != 0) or (intent.get('register_profile') != 'normal') or (intent.get('navigation') != 'none') or (intent.get('rest_plan') != 'none') or any((k in intent for k in ('piano_layout', 'harmony_response', 'harmony_bass', 'tempo_timeline', 'instrumentation', 'tablature', 'techniques', 'rhythm_section', 'measure_repeats', 'beat_repeats', 'ensemble_interaction'))) or (page.get('policy_id') != 'printable-score-page-v1') or (page.get('profile') != 'standard') or (page.get('page_format') != 'A4_portrait') or (page.get('length_mode') != 'fixed') or ('part_labels' in page) or ('policy_id' in intent.get('harmony', {})) or (grammar.get('rhythm_targets') not in ([], ['rhythm:tuplet_3_2'])):
        raise ValueError('PHRASE_PIANO_CLOSED_COMPONENT_SCOPE')
    if 'repedal' in intent and (not spans) and (intent['repedal'].get('policy_id') != 'piano-independent-pedals-v2'):
        raise ValueError('PHRASE_PIANO_CLOSED_COMPONENT_SCOPE')
    if 'notation' in intent:
        check_notation(intent['notation'])
    controls = intent['time_controls']
    if len(controls) != 1 or any((controls[0].get(k) != v for k, v in {'kind': 'tempo', 'measure_index': 1, 'onset': [0, 1], 'scope': 'global', 'part_id': None, 'placement': 'above', 'beat_unit': 4, 'beat_dots': 0}.items())) or type(controls[0].get('bpm')) is not int or (controls[0]['bpm'] <= 0):
        raise ValueError('PHRASE_PIANO_INITIAL_TEMPO')
