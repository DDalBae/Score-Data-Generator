"""Pure all-view membership and declared instrumental topology joins."""
from score_data_generator.notation.part_rhythm import BUNDLE
from .contract import require


def validate_view_selection(selected, frozen):
    from score_data_generator.notation.part_silence import selection
    cue_requested = any('cue_overlay' in view for view in frozen['score_views'])
    ossia_requested=any('ossia_display' in view for view in frozen['score_views'])
    ensemble_requested=any('ensemble_display' in view for view in frozen['score_views'])
    if selection(frozen['intent']) is None and not cue_requested and not ossia_requested and not ensemble_requested:
        return
    projection=selected.get('view_projection') or {}
    views=[v for v in frozen['score_views'] if v['view_id']==projection.get('view_id')]
    require(len(views)==1, 'COMPOSITION_PART_REQUEST_VIEW_ID')
    require((projection.get('ensemble_display') or {}).get('selection')==views[0].get('ensemble_display'),
        'COMPOSITION_ENSEMBLE_REQUEST_VIEW_SELECTION')
    require(projection.get('ossia_display')==views[0].get('ossia_display'),'OSSIA_PLANNED_VIEW_DISPLAY')
    expected='complete_part_silence_2_to_8_boundary_split_v1' if views[0]['compress_rests'] else 'disabled'
    require(projection.get('multi_rest_policy')==expected, 'COMPOSITION_PART_COMPRESSION_REQUEST')
    from .part_cue_overlay import selected as cue_selected, normalize_selection
    cue = cue_selected(selected)
    requested = views[0].get('cue_overlay')
    require((cue is not None) == (requested is not None)
        and (cue is None or cue['selection'] == normalize_selection(requested)), 'CUE_PLANNED_VIEW_SELECTION')


def validate_rest_mei(source, mei):
    """Read actual count, carrier and staff from MEI, independently of receipts."""
    from score_data_generator.notation.page_fit_policy import parse_mei
    ns='{http://www.music-encoding.org/ns/mei}'
    xml='{http://www.w3.org/XML/1998/namespace}id'
    tree=parse_mei(mei)
    expected=[]
    for token in (source.get('view_projection') or {}).get('printed_tokens',[]):
        if token['kind']!='multi_rest':continue
        for staff in source['staves']:
            number=str(staff['number'])
            expected.append((str(token['source_measure_numbers'][0]),number,
                token['token_id']+'_s'+number,str(len(token['source_measure_numbers']))))
    actual=[]
    for measure in tree.iter(ns+'measure'):
        for staff in measure.findall(ns+'staff'):
            for rest in staff.iter(ns+'multiRest'):
                require(set(rest.attrib)=={xml,'num','block'} and rest.get('block')=='true'
                    and not list(rest), 'COMPOSITION_PART_MEI_REST_ATTRIBUTES')
                actual.append((measure.get('n'),staff.get('n'),rest.get(xml),rest.get('num')))
    require(len(list(tree.iter(ns+'multiRest')))==len(actual) and actual==expected,
        'COMPOSITION_PART_MEI_REST_SOURCE_COUNT_CARRIER')


def validate_origin_views(parent, frozen):
    intent = frozen["intent"]
    parts = intent["instrumentation"]["parts"] if 'instrumentation' in intent else [{'part_id':'part_1'}]
    if any(v.get('kind') == 'compact_satb' for v in frozen['score_views']):
        require(frozen['family'] == 'choir_satb_open' and intent['part_count'] == 4
                and 'instrumentation' not in intent, 'COMPACT_SATB_PLANNED_PARTS')
        parts = [dict(part_id=f'part_{n}') for n in range(1, 5)]
    views = parent.get("score_views", [])
    bundled=any('bundle_policy' in v for v in frozen['score_views'])
    require((parent.get("source_view_bundle_policy") == {"policy_id": BUNDLE} if bundled else 'source_view_bundle_policy' not in parent)
        and parent.get("part_order") == [p["part_id"] for p in parts]
        and [v.get("view_id") for v in views] == [v["view_id"] for v in frozen["score_views"]]
        and [v.get("part_order") for v in views] == [([p['part_id'] for p in parts] if v.get('kind') in ('ensemble_display', 'compact_satb')
            else [parts[v["part_index"] - 1]["part_id"]]) for v in frozen["score_views"]],
        "COMPOSITION_PART_ORIGIN_ALL_VIEWS")
    for actual, planned in zip(views, frozen["score_views"], strict=True):
        require(actual.get("source_page_policy") == planned.get("page_layout"), "COMPOSITION_PART_VIEW_PAGE")
        require(('source_cue_overlay' in actual) == ('cue_overlay' in planned)
            and actual.get('source_cue_overlay') == planned.get('cue_overlay'), 'CUE_ORIGIN_VIEW_SELECTION')
    for actual, planned in zip((parent, *views), (frozen, *frozen['score_views']), strict=True):
        require([r.get("font_id") for r in actual.get("renders", [])] == frozen["fonts"]
            and all(len(r.get("page_order", [])) == planned['page_count'] for r in actual.get("renders", [])), "COMPOSITION_PART_FONT_PAGE")


def validate_source_intent(source, intent):
    from .navigation import selected as navigation_selected, from_request
    navigation = navigation_selected(intent.get('navigation'))
    if navigation:
        from score_data_generator.notation.music_features import principal_id
        expected_navigation = from_request(intent['navigation'], principal_id(source), intent['measure_count'])
        require(source.get('navigation') == expected_navigation,
            'COMPOSITION_PART_NAVIGATION_REQUEST')
    from .part_rhythm import validate_part_rhythm_source
    from score_data_generator.notation.part_rhythm import AUTO_POLICY, resolve_auto
    require(source.get("instrumentation") == intent["instrumentation"], "COMPOSITION_PART_INSTRUMENTATION_REQUEST")
    ids = [p["part_id"] for p in intent["instrumentation"]["parts"]]
    selected = [p["part_id"] for p in source["parts"]]
    from score_data_generator.notation.ensemble_context import player_for
    context=intent.get('ensemble_context')
    suffixes=lambda pid: ['']+[f'_div_{n}' for n in range(2,len(player_for(context,pid)['subgroups'])+1)] if context else ['']
    from score_data_generator.notation.guitar_realization import selected as guitar_event_selected
    chart_request = intent.get('tablature', {}).get('harmony_chart')
    if guitar_event_selected(chart_request):
        # The new public chart-v4 contract declares two real voices on one
        # original staff. Displaying that source as TAB changes neither ID nor
        # ownership; its exact projection is checked by views_graph upstream.
        # Do not generalize historical one-voice part-rhythm declarations.
        from .instrumentation import validate_declaration, STRING_VOICES_POLICY
        declaration = intent['instrumentation']
        declared = validate_declaration(declaration)
        require(declaration['policy_id'] == STRING_VOICES_POLICY and context is None
            and len(ids) == 1 and declared[ids[0]]['instrument_id'] == 'guitar'
            and declared[ids[0]]['voice_count'] == 2 and chart_request['part_id'] == ids[0]
            and (source.get('tablature') or {}).get('harmony_chart', {}).get('policy') == chart_request,
            'COMPOSITION_GUITAR_EVENT_REQUEST_TOPOLOGY')
        pid = ids[0]
        require(selected == ids and len(source['staves']) == 1
            and source['staves'][0]['staff_id'] == 'staff_1'
            and source['staves'][0]['part_id'] == pid
            and [v['voice_id'] for v in source['voices']] == ['voice_1_1', 'voice_1_2']
            and [(v['part_id'], v['semantic_staff_id'], v['number'], v['role']) for v in source['voices']]
                == [(pid, 'staff_1', 1, 'melody'), (pid, 'staff_1', 2, 'bass')],
            'COMPOSITION_PART_ORIGINAL_TOPOLOGY')
    else:
        require(selected == [p for p in ids if p in selected]
            and [v["voice_id"] for v in source["voices"]] == [f"voice_{i}_1{s}" for i, p in enumerate(ids, 1) if p in selected for s in suffixes(p)]
            and [s["staff_id"] for s in source["staves"]] == [f"staff_{i}{s}" for i, p in enumerate(ids, 1) if p in selected for s in suffixes(p)],
            "COMPOSITION_PART_ORIGINAL_TOPOLOGY")
    from score_data_generator.notation.metric_rhythm import selected as metric_selected
    if metric_selected(intent):
        from .metric_rhythm import validate_states, validate_windows
        validate_states(source); validate_windows(source)
    else:
        validate_part_rhythm_source(source)
    if intent["grammar"].get("part_rhythm_plan", {}).get("policy_id") == AUTO_POLICY:
        require(source["grammar_plan"]["policy"]["part_rhythm_plan"] == resolve_auto(
            source_seed=source["seed"], phrase_variation=intent["grammar"]["phrase_variation"],
            part_ids=ids, meter=(intent["meter_count"], intent["meter_unit"]),
            measure_count=intent["measure_count"],silence_windows=intent['grammar']['part_rhythm_plan'].get('silence_windows'),
            phrase_distribution=intent.get('phrase_distribution'), repeat_policy=intent.get('measure_repeats')), "COMPOSITION_PART_AUTOMATIC_REQUEST_REPLAY")
    if source.get("view_projection") is None:
        controls = source.get("time_controls", [])
        if source.get('ensemble_context') is not None:
            from .ensemble_context import validate_source
            from score_data_generator.notation.ensemble_context import context_labels
            validate_source(source)
            derived={r['control_id'] for r in context_labels(source['ensemble_context'],source['staves'])}
            controls=[c for c in controls if c['control_id'] not in derived]
        if 'techniques' in intent:
            from .instrument_techniques import validate_requested_techniques
            validate_requested_techniques(source,intent['techniques'])
            technique_ids={s['control_id'] for s in source['instrument_techniques']['states']}
            controls=[c for c in controls if c['control_id'] not in technique_ids]
        from .tempo_curve import selected as curve_selected, validate_curve_source
        if curve_selected(intent):
            require(curve_selected(source) and source['tempo_timeline']==intent['tempo_timeline'],
                'COMPOSITION_PART_CURVE_REQUEST_SELECTOR')
            validate_curve_source(source)
            require(len(controls)==len(intent['time_controls']), 'COMPOSITION_PART_CURVE_CONTROL_COUNT')
            for i,(control,requested) in enumerate(zip(controls,intent['time_controls'],strict=True),1):
                tempo=requested['kind']=='tempo'
                identity=requested['control_id'] if tempo else f"time_{source['score_id']}_{i:03d}"
                anchor=control.get('anchor',{})
                require(control.get('control_id')==identity
                    and anchor.get('staff_id')==source['staves'][0]['staff_id']
                    and anchor.get('part_id')==source['staves'][0]['part_id']
                    and all(control.get(k)==requested[k] for k in ('kind','text','scope','placement','beat_unit','beat_dots'))
                    and control.get('metronome_bpm')==requested['bpm']
                    and anchor.get('measure_index')==requested['measure_index']
                    and anchor.get('onset')=={'numerator':requested['onset'][0],'denominator':requested['onset'][1]}
                    and (not tempo or control.get('return_to_control_id')==requested['return_to_control_id']),
                    'COMPOSITION_PART_CURVE_CONTROL_REQUEST')
        else:
            from score_data_generator.notation.part_silence import selection
            from score_data_generator.notation.music_features import principal_id
            expected=len(intent['time_controls']) if navigation or selection(intent) is not None else 1
            require(len(controls)==expected and all(c.get('control_id')==f"time_{principal_id(source)}_{i:03d}"
                and c.get('anchor',{}).get('staff_id')==source['staves'][0]['staff_id']
                and c.get('anchor',{}).get('part_id')==source['staves'][0]['part_id'] for i,c in enumerate(controls,1)),
                'COMPOSITION_PART_INITIAL_TEMPO_OWNER')
