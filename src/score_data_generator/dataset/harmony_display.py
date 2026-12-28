"""Independent source/display pitch-class spelling checks for portable views."""
from .contract import require

POLICIES = {"written", "concert", "none"}
_FIELDS = {"harmony_id", "part_id", "policy", "root_step", "root_alter", "bass_step", "bass_alter",
           "display", "transposition_semitones", "transposition_diatonic"}
from score_data_generator.notation.structured_harmony import SUFFIXES


def spelling(step, alter, semitones, diatonic):
    steps, tones = "cdefgab", (0, 2, 4, 5, 7, 9, 11)
    require(step in steps and type(alter) is int and alter in {-1, 0, 1}, "HARMONY_DISPLAY_SOURCE_SPELLING")
    old = steps.index(step)
    octave, new = divmod(old - diatonic, 7)
    accidental = tones[old] + alter - semitones - tones[new] - 12 * octave
    require(accidental in {-1, 0, 1}, "HARMONY_DISPLAY_UNSUPPORTED_SPELLING")
    return steps[new], accidental


def projected_display(harmony, part, policy):
    require(policy in POLICIES, "HARMONY_DISPLAY_POLICY")
    semitones, diatonic = (part["transposition_semitones"], part["transposition_diatonic"]) if policy == "written" else (0, 0)
    require(type(semitones) is int and type(diatonic) is int, "HARMONY_DISPLAY_TRANSPOSITION")
    root, root_alter = (None, 0) if harmony.get("harmony_kind") == "no_chord" else spelling(
        harmony["root_step"], harmony["root_alter"], semitones, diatonic)
    bass, bass_alter = spelling(harmony["bass_step"], harmony["bass_alter"], semitones, diatonic) if harmony["bass_step"] else (None, 0)
    return {"harmony_id": harmony["harmony_id"], "part_id": part["part_id"], "policy": policy,
        "root_step": root, "root_alter": root_alter, "bass_step": bass, "bass_alter": bass_alter,
        "display": harmony["display"] and policy != "none", "transposition_semitones": semitones,
        "transposition_diatonic": diatonic}


def validate_displays(semantic):
    notation = semantic.get("musical_notation")
    if notation is None:
        require("musical_notation" not in semantic and "harmony_displays" not in semantic,
            "HARMONY_DISPLAY_WITHOUT_NOTATION_POLICY")
        return {}
    require(type(notation) is dict and notation.get("policy_id") in
        {"musical-notation-v1", "common-pitched-notation-v1"}, "HARMONY_DISPLAY_NOTATION_POLICY")
    rows = semantic.get("harmony_displays")
    require(type(rows) is list and all(type(row) is dict and set(row) == _FIELDS for row in rows), "HARMONY_DISPLAY_FIELDS")
    require(all(type(row["display"]) is bool and all(type(row[key]) is int for key in
        ("root_alter", "bass_alter", "transposition_semitones", "transposition_diatonic")) for row in rows),
        "HARMONY_DISPLAY_FIELD_TYPE")
    projection = semantic.get("view_projection")
    if (projection or {}).get('kind') == 'compact_satb':
        from .compact_satb import validate_compact_source
        return validate_displays(validate_compact_source(semantic))
    if (projection or {}).get('kind') == 'ensemble_display':
        from .ensemble_display import validate_projection
        validate_projection(semantic)
        # The complete ensemble retains concert source harmonies. It is not
        # a written projection of the first part or a second display authority.
        require(rows == [], 'HARMONY_DISPLAY_SOURCE_SPELLING_BINDING')
        return {}
    expected = [projected_display(h, semantic["parts"][0], projection["harmony_policy"])
        for h in semantic["harmonies"]] if projection else []
    require(rows == expected, "HARMONY_DISPLAY_SOURCE_SPELLING_BINDING")
    return {row["harmony_id"]: row for row in rows}


def display_text(harmony, overlay=None):
    from score_data_generator.notation.structured_harmony import POLICY, EXTENSIONS_POLICY, TIMELINE_POLICY, text_for
    if harmony.get("semantic_policy") in (POLICY, EXTENSIONS_POLICY, TIMELINE_POLICY):
        return text_for(harmony, overlay, policy_id=harmony["semantic_policy"])
    pitch = overlay or harmony
    def name(step, alter):
        return step.upper() + {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}[alter]
    return name(pitch["root_step"], pitch["root_alter"]) + SUFFIXES['letters'][harmony["quality"]] + (
        "/" + name(pitch["bass_step"], pitch["bass_alter"]) if pitch["bass_step"] else "")


def _tempo_box(geometry, frame="CLEAN_PX"):
    from math import isfinite
    require(type(geometry) is dict and geometry.get("frame") == frame,
        "HARMONY_TEMPO_GEOMETRY_FRAME")
    box = geometry.get("bbox_xyxy")
    require(type(box) in (list, tuple) and len(box) == 4
        and all(type(v) in (int, float) and isfinite(v) for v in box)
        and box[0] <= box[2] and box[1] <= box[3], "HARMONY_TEMPO_FINITE_BOX")
    return list(box)


def _tempo_union(boxes):
    require(bool(boxes), "HARMONY_TEMPO_COMPLETE_CARRIER")
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
        max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _tempo_close(a, b):
    return len(a) == len(b) and all(abs(x-y) <= 1e-6 for x, y in zip(a, b))


def _tempo_glyph_precedes(right, left, *, document_selected):
    if right <= left:
        return True
    if not document_selected:
        return False
    # Independently transformed adjoining beat/dot envelopes can round the
    # same mathematical contact to adjacent floats. Admit only that one ULP;
    # this is not a pixel or staff-space overlap allowance.
    from math import inf, nextafter
    return right <= nextafter(left, inf)


def _tempo_owner(row, fragment, identity):
    require(row.get("source_svg_id") == identity
        and all(row.get(k) == fragment.get(k) for k in ("page_id", "page_no", "system_id",
            "engraving_system_id", "native_system_number", "measure_id", "measure_number",
            "display_staff_id")), "HARMONY_TEMPO_SOURCE_OWNER")


def _tempo_numbers(value):
    require(type(value) is list and 1 <= len(value) <= 128
        and all(type(n) is int and n > 0 for n in value) and len(value) == len(set(value)),
        "HARMONY_TEMPO_COMPLETE_CARRIER")
    return value


def validate_tempo_order(semantic, visual, staff, alignment=None, *, page_policy=None, engraving=None):
    """Validate each selected control from its actual owning system."""
    from score_data_generator.notation.text_lanes import section_owned_harmony_rows
    policy = (page_policy or {}).get("tempo_presentation", {}).get("policy_id")
    if section_owned_harmony_rows(semantic):
        _validate_section_harmony_rows(semantic, visual, engraving)
    from score_data_generator.notation.document_context import page_measures
    local = page_measures(engraving, visual.get('page_no'))
    if local is not None:
        return _document_tempo_order(semantic, visual, staff, alignment, page_policy, local)
    anchored=policy=='anchored-tempo-presentation-v1'
    bar = policy in {"bar-anchored-tempo-presentation-v1",'anchored-tempo-presentation-v1'}
    if policy not in {"system-start-tempo-presentation-v1", "bar-anchored-tempo-presentation-v1",'anchored-tempo-presentation-v1'}:
        return _validate_tempo_order(semantic, visual, staff, alignment, page_policy=page_policy)
    from score_data_generator.notation.tempo_timeline import validate_source
    require("tempo_timeline" in semantic, "HARMONY_TEMPO_TIMELINE_SELECTION_REQUIRED")
    validate_source(semantic)
    controls = [c for c in semantic['time_controls'] if c['kind']=='tempo'] if anchored else semantic['time_controls']
    require(1<=len(controls)<=8 if anchored else 2 <= len(controls) <= 3 if bar else len(controls) == 2, "HARMONY_TEMPO_TIMELINE_CONTROL_COUNT")
    results = [_validate_tempo_order(semantic, visual, staff, alignment,
        page_policy=page_policy, selected_control=control) for control in controls]
    require(results[0]["native_system_number"] == 1
        and (all(a["native_system_number"] <= b["native_system_number"] for a,b in zip(results,results[1:])) if bar
            else results[1]["native_system_number"] > 1
            and results[0]["first_system_id"] != results[1]["first_system_id"]),
        "HARMONY_TEMPO_TIMELINE_SYSTEM_ORDER")
    if bar:
        for i, first in enumerate(results):
            for second in results[i+1:]:
                if first['first_system_id'] != second['first_system_id']:
                    continue
                a,b=first['tempo_bbox_xyxy'],second['tempo_bbox_xyxy']
                gap=.75*max(first['staff_space_px'],second['staff_space_px'])
                require(a[2]+gap <= b[0]+1e-6 or b[2]+gap <= a[0]+1e-6
                    or a[3]+gap <= b[1]+1e-6 or b[3]+gap <= a[1]+1e-6,
                    'HARMONY_TEMPO_CARRIERS_CLEARANCE')
    return {**results[0], "tempo_changes": results[1:]}


def _validate_section_harmony_rows(source, visual, engraving):
    """Bind every visible chord and its text to the actual selected page/system."""
    require(type(engraving) is dict, 'SECTION_HARMONY_ENGRAVING')
    systems = [s for s in engraving['systems'] if s['page_number'] == visual['page_no']]
    require(bool(systems), 'SECTION_HARMONY_ENGRAVING')
    by_measure = {bar: (ordinal, s['system_id']) for ordinal, s in enumerate(systems, 1)
        for bar in s['measure_numbers']}
    wanted = {h['harmony_id']: h for h in source['harmonies'] if h['display']
        and h['anchor']['measure_index'] in by_measure}
    known = {h['harmony_id'] for h in source['harmonies']}
    seen = set()
    for observed in visual.get('harmonies', []):
        identity = observed['harmony_id']
        require(identity in wanted and identity not in seen, 'SECTION_HARMONY_CARRIER_OWNER')
        seen.add(identity)
        origin = wanted[identity]
        bar = origin['anchor']['measure_index']
        ordinal, system = by_measure[bar]
        fragments = observed.get('fragments', [])
        require(all(observed.get(k) == v for k, v in origin.items()) and len(fragments) == 1,
            'SECTION_HARMONY_CARRIER_OWNER')
        fragment = fragments[0]
        require(fragment.get('measure_number') == bar and fragment.get('source_svg_id') == identity
            and fragment.get('page_id') == visual['page_id'] and fragment.get('page_no') == visual['page_no']
            and fragment.get('native_system_number') == ordinal and fragment.get('engraving_system_id') == system,
            'SECTION_HARMONY_CARRIER_OWNER')
    require(seen == set(wanted), 'SECTION_HARMONY_CARRIER_OWNER')
    regions = [r for r in visual.get('text_regions', ()) if r.get('role') == 'harmony_symbol'
        or r.get('owner_kind') == 'harmony' or r.get('source_svg_id') in known]
    require(len(regions) == len(wanted) and {r.get('source_svg_id') for r in regions} == set(wanted),
        'SECTION_HARMONY_TEXT_OWNER')
    overlays = validate_displays(source)
    for row in regions:
        origin = wanted[row['source_svg_id']]
        require(row.get('role') == 'harmony_symbol' and row.get('owner_kind') == 'harmony'
            and row.get('time_anchor') == origin['anchor']
            and row.get('text') == display_text(origin, overlays.get(origin['harmony_id'])),
            'SECTION_HARMONY_TEXT_OWNER')


def _groove_only(semantic):
    return (semantic.get('sound_kind') == 'unpitched' and semantic.get('family') == 'drumset'
            and semantic.get('percussion_groove') is not None)


def _require_no_groove_harmony(semantic, visual, alignment):
    require(all('harmonies' not in graph for graph in (semantic, visual, alignment or {}))
            and not any(row.get('owner_kind') == 'harmony' or row.get('role') == 'harmony_symbol'
                        for row in [*visual.get('text_regions', ()), *visual.get('objects', ())]),
            'DOCUMENT_GROOVE_UNREQUESTED_HARMONY')


def _document_tempo_order(semantic, visual, staff, alignment, page_policy, local):
    """A page with no new tempo inherits source state, not a copied carrier."""
    controls = [c for c in semantic.get('time_controls', []) if c.get('kind') == 'tempo' and c.get('scope') == 'global']
    wanted = [c for c in controls if c['anchor']['measure_index'] in local]
    actual = [c for c in visual.get('time_controls', []) if c.get('kind') == 'tempo']
    require([c['control_id'] for c in actual] == [c['control_id'] for c in wanted], 'DOCUMENT_TEMPO_PAGE_MEMBERSHIP')
    require(visual.get('coordinate_space') == 'CLEAN_PX' and visual.get('page_id') == staff.get('page_id'),
        'DOCUMENT_TEMPO_CLEAN_PAGE')
    harmonies = [h for h in semantic.get('harmonies', []) if h['display'] and h['anchor']['measure_index'] in local]
    # A groove has its own time controls and no pitched harmony lane. Bind
    # the absence on all three wires, never infer an empty pitched score.
    groove = _groove_only(semantic)
    if groove:
        _require_no_groove_harmony(semantic, visual, alignment)
    actual_harmonies = [] if groove else visual.get('harmonies')
    require(type(actual_harmonies) is list and
            [h['harmony_id'] for h in actual_harmonies] == [h['harmony_id'] for h in harmonies],
        'DOCUMENT_HARMONY_PAGE_MEMBERSHIP')
    for source, row in zip(harmonies, actual_harmonies, strict=True):
        require(all(row.get(k) == v for k,v in source.items()) and len(row.get('fragments', [])) == 1,
            'DOCUMENT_HARMONY_SOURCE')
        fragment = row['fragments'][0]
        require(fragment['page_no'] == visual['page_no'] and fragment['page_id'] == visual['page_id']
            and fragment['measure_number'] == source['anchor']['measure_index'], 'DOCUMENT_HARMONY_OWNER')
        top, space = _presentation_staff(staff, source['anchor']['staff_id'], fragment['system_id'], semantic)
        require(_tempo_box(fragment['geometry'])[3] <= top - .75*space + 1e-6, 'DOCUMENT_HARMONY_ABOVE_STAFF')
    if alignment is not None:
        require(alignment.get('time_controls') == visual.get('time_controls')
            and alignment.get('harmonies') == visual.get('harmonies'), 'DOCUMENT_TEMPO_ALIGNMENT')
    results = [_validate_tempo_order(semantic, visual, staff, alignment, page_policy=page_policy,
        selected_control=c, local_measures=local) for c in wanted]
    require(all(type(r) is dict for r in results), 'DOCUMENT_TEMPO_PRINT_POLICY')
    if results:
        require([r['native_system_number'] for r in results] == sorted(r['native_system_number'] for r in results),
            'DOCUMENT_TEMPO_SYSTEM_ORDER')
        return {**results[0], 'tempo_changes':results[1:], 'page_no':visual['page_no']}
    ids = {c['control_id'] for c in controls}
    require(not any(r.get('source_svg_id') in ids or r.get('role') == 'tempo_instruction'
        for r in [*visual.get('objects', []), *visual.get('text_regions', [])]), 'DOCUMENT_TEMPO_UNREQUESTED_CARRIER')
    inherited = [c for c in controls if c['anchor']['measure_index'] < min(local)]
    return {'status':'NO_NEW_TEMPO_ON_PAGE_SOURCE_STATE_INHERITED', 'control_id':None,
        'tempo_bbox_xyxy':None, 'tempo_changes':[], 'page_no':visual['page_no'],
        'inherited_control_id':inherited[-1]['control_id'] if inherited else None,
        'performance':'NOT_COMPUTED'}


def _validate_tempo_order(semantic, visual, staff, alignment=None, *, page_policy=None, selected_control=None, local_measures=None):
    """Recompute a selected initial row from complete actual primitive envelopes.

    No SVG repair receipt or saved PASS establishes authority. Historical
    structured harmony remains on its existing display contract.
    """
    from math import isfinite
    from statistics import median
    from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY
    from score_data_generator.notation.music_features import presentation_for_view as presentation_for
    from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
    presentation = presentation_for(semantic)
    grouped = grouped_meter_selected(semantic)
    from score_data_generator.notation.part_rhythm import selected as part_selected
    from score_data_generator.notation.phrase_piano import selected as phrase_piano_selected
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_chain_selected
    expressive_curve_selected = semantic.get('tempo_timeline', {}).get('policy_id') == 'anchored-tempo-curve-v2'
    # Strategy selection alone does not select the explicit beat wire. An
    # expression-free single-part strategy retains the quarter-only control.
    strategy_context = semantic.get('composition_strategy', {}).get('selection', {}).get('policy_id') in ('instrumental-section-strategy-v1',)
    strategy_beat = strategy_context and semantic.get('musical_notation') is not None
    explicit_beat = _groove_only(semantic) or strategy_beat or expressive_curve_selected or grouped or part_selected(semantic) or (
        (phrase_piano_selected(semantic) or beat_chain_selected(semantic.get("beat_repeats", {}).get("policy")))
        and semantic.get("musical_notation") is not None)
    document_selected="tempo_presentation" in (page_policy or {})
    anchored=(page_policy or {}).get('tempo_presentation',{}).get('policy_id')=='anchored-tempo-presentation-v1'
    bar_selected=(page_policy or {}).get('tempo_presentation',{}).get('policy_id') in {'bar-anchored-tempo-presentation-v1','anchored-tempo-presentation-v1'}
    if (presentation is None and not document_selected
            and (semantic.get("structured_harmony") or {}).get("policy", {}).get("policy_id") != EXTENSIONS_POLICY):
        return None
    require(visual.get("coordinate_space") == "CLEAN_PX" and (local_measures is not None or visual.get("page_no") == 1)
        and staff.get("coordinate_space") == "RASTER_PIXEL"
        and visual.get("page_id") == staff.get("page_id")
        and visual.get("score_id") == semantic.get("score_id"), "HARMONY_TEMPO_CLEAN_PAGE")
    if selected_control is None:
        sources = [c for c in semantic.get("time_controls", []) if c.get("kind") == "tempo"
            and c.get("scope") == "global" and c.get("anchor", {}).get("measure_index") == 1
            and c.get("anchor", {}).get("onset") == {"numerator": 0, "denominator": 1}]
        require(len(sources) == 1, "HARMONY_TEMPO_SOURCE_CONTROL")
        source = sources[0]
    else:
        source = selected_control
    measure_number = source["anchor"]["measure_index"]
    if document_selected:
        staves,parts=semantic.get('staves'),semantic.get('parts')
        require(type(staves) is list and bool(staves) and type(parts) is list and bool(parts)
            and type(staves[0].get('number')) is int and staves[0]['number']==1
            and source['anchor'].get('staff_id')==staves[0].get('staff_id')
            and source['anchor'].get('part_id')==staves[0].get('part_id')==parts[0].get('part_id'),
            'DOCUMENT_PRESENTATION_INITIAL_STAFF_OWNER')
    from score_data_generator.notation.document_presentation import tempo_projection
    projection=tempo_projection(source,page_policy or {})
    word_printed=(bool(source["text"]) if expressive_curve_selected else True) if projection is None else projection["word_printed"]
    metronome_printed=projection is None or projection["metronome_printed"]
    if explicit_beat or document_selected:
        from .metronome import validate_source, validate_metronomes
        from .tempo_curve import selected as curve_selected
        validate_source(source, explicit_beat or semantic.get("musical_notation") is not None,
            curve=curve_selected(semantic),extended=semantic.get('tempo_timeline',{}).get('policy_id')=='anchored-tempo-curve-v2')
        validate_metronomes(semantic, visual,page_policy=page_policy)
    require(source.get("placement") == "above"
        and (explicit_beat or document_selected or source.get("beat_unit") == 4 and source.get("beat_dots") == 0
            and source.get("display_policy") == "native_metrend_quarter_glyph_v1")
        and type(source.get("metronome_bpm")) is int
        and type(source.get("text")) is str and (bool(source["text"]) or (anchored or expressive_curve_selected) and not word_printed), "HARMONY_TEMPO_SOURCE_CONTROL")
    identity = source["control_id"]
    actual = [c for c in visual.get("time_controls", []) if c.get("control_id") == identity]
    require(len(actual) == 1 and all(actual[0].get(k) == v for k, v in source.items()),
        "HARMONY_TEMPO_SOURCE_OWNER")
    control = actual[0]
    fragments = control.get("fragments")
    require(type(fragments) is list and len(fragments) == 1, "HARMONY_TEMPO_COMPLETE_CARRIER")
    fragment = fragments[0]
    require(fragment.get("source_svg_id") == identity and fragment.get("page_id") == visual["page_id"]
        and fragment.get("page_no") == visual['page_no']
        and (fragment.get("native_system_number") == 1 if selected_control is None
            else type(fragment.get("native_system_number")) is int and fragment["native_system_number"] >= 1)
        and fragment.get("measure_number") == measure_number and fragment.get("kind") == "MUSICAL_TIME_CONTROL",
        "HARMONY_TEMPO_SOURCE_OWNER")
    system = fragment["system_id"]
    texts = sorted((r for r in visual.get("text_regions", []) if r.get("source_svg_id") == identity),
        key=lambda r: _tempo_box(r.get("geometry"))[0])
    expected_texts=([source["text"]] if word_printed else [])+(["= "+str(source["metronome_bpm"])] if metronome_printed else [])
    metric=source.get('metric_relation')
    if metric is not None:
        require(expressive_curve_selected, 'HARMONY_TEMPO_METRIC_SELECTION')
        expected_texts=(projection['expected_texts'] if projection is not None else
            ([source['text']] if word_printed else []) + ['= ' + str(source['metronome_bpm']) + ' ;', '='])
    require(len(texts)==len(expected_texts) and [r.get("text", "").strip() for r in texts]
        == expected_texts, "HARMONY_TEMPO_COMPLETE_TEXT")
    for text in texts:
        _tempo_owner(text, fragment, identity)
        require(text.get("time_control_id") == identity and text.get("time_anchor") == source["anchor"]
            and text.get("owner_kind") == "musical_time" and text.get("role") == "tempo_instruction"
            and text.get("font_source") == "verified_bundle_Liberation_css"
            and text.get("target_disposition") == "MUSIC_NOTATION_TARGET", "HARMONY_TEMPO_TEXT_PROVIDER")
    glyphs = [o for o in visual.get("objects", []) if o.get("source_svg_id") == identity]
    from .metronome import _BEATS
    expected_beat = _BEATS[(source["beat_unit"], source["beat_dots"])] if explicit_beat or document_selected else ("ECA5", "metronome_quarter_note")
    codepoints = (expected_beat[0],) + (("ECB7",) if (explicit_beat or document_selected) and source["beat_dots"] else ())
    expected_classes = ([expected_beat[1]] + (["metronome_augmentation_dot"] if (explicit_beat or document_selected) and source["beat_dots"] else [])) if metronome_printed else []
    if metric is not None and metronome_printed:
        for side in ('old','new'):
            expected_classes.append(_BEATS[(metric[side+'_beat_unit'],metric[side+'_beat_dots'])][1])
            if metric[side+'_beat_dots']:expected_classes.append('metronome_augmentation_dot')
    require([g.get("class_key") for g in glyphs] == expected_classes,
        "HARMONY_TEMPO_BEAT_PROVIDER")
    glyph = glyphs[0] if metronome_printed else None
    for actual_glyph in glyphs:
        _tempo_owner(actual_glyph, fragment, identity)
    evidence = control.get("metronome_glyph")
    if not metronome_printed:
        require(evidence=={"status":"SOURCE_ONLY_NOT_PRINTED","source_control_id":identity,
            "quarter_equivalent_bpm":projection["quarter_equivalent_bpm"],"actual_glyph_count":0},"HARMONY_TEMPO_HIDDEN_BEAT")
    require(not metronome_printed or type(evidence) is dict and evidence.get("codepoint") == codepoints[0]
        and evidence.get("class_key") == glyph["class_key"] and evidence.get("source_control_id") == identity
        and type(evidence.get("source_shape_number")) is int
        and evidence["source_shape_number"] == glyph.get("source_shape_number")
        and evidence.get("geometry") == glyph.get("geometry")
        and evidence.get("beat_unit") == source["beat_unit"]
        and evidence.get("beat_dots") == source["beat_dots"]
        and evidence.get("provider_evidence") == "actual_native_selected_bundled_woff2_outline_and_metrics",
        "HARMONY_TEMPO_BEAT_PROVIDER")
    components = [(_tempo_numbers(t.get("source_shape_numbers")), t["geometry"]) for t in texts]
    components.extend((_tempo_numbers([g.get("source_shape_number")]), g["geometry"]) for g in glyphs)
    numbers = [n for ns, _ in components for n in ns]
    require(len(numbers) == len(set(numbers))
        and sorted(numbers) == sorted(_tempo_numbers(fragment.get("shape_numbers"))),
        "HARMONY_TEMPO_COMPLETE_CARRIER")
    box = _tempo_union([_tempo_box(g) for _, g in components])
    require(_tempo_close(box, _tempo_box(fragment.get("geometry"))), "HARMONY_TEMPO_CARRIER_ENVELOPE")
    if metric is not None and metronome_printed:
        # Native carrier order: [word] beat = BPM ; old-beat = new-beat.
        # Equality glyphs remain in the same owned carrier; none are discarded
        # to make the historical beat/BPM count appear to match.
        primary=1+source['beat_dots'];old=1+metric['old_beat_dots']
        sequence=([('text',texts[0])] if word_printed else [])
        sequence += [('glyph',g) for g in glyphs[:primary]] + [('text',texts[int(word_printed)])]
        sequence += [('glyph',g) for g in glyphs[primary:primary+old]] + [('text',texts[-1])]
        sequence += [('glyph',g) for g in glyphs[primary+old:]]
        ordered=all(_tempo_glyph_precedes(_tempo_box(a['geometry'])[2],_tempo_box(b['geometry'])[0],document_selected=True)
            if ak==bk=='glyph' else _tempo_box(a['geometry'])[2]<=_tempo_box(b['geometry'])[0]
            for (ak,a),(bk,b) in zip(sequence,sequence[1:]))
    else:
        ordered=(not (metronome_printed and word_printed) or _tempo_box(texts[0]["geometry"])[2] <= _tempo_box(glyph["geometry"])[0])
        ordered=ordered and all(_tempo_glyph_precedes(_tempo_box(a['geometry'])[2],
            _tempo_box(b['geometry'])[0],document_selected=document_selected or part_selected(semantic)) for a,b in zip(glyphs,glyphs[1:]))
        ordered=ordered and (not metronome_printed or _tempo_box(glyphs[-1]['geometry'])[2]<=_tempo_box(texts[-1]['geometry'])[0])
    require(ordered
        and (len(texts)<2 or abs(_tempo_box(texts[0].get("baseline"))[1]-_tempo_box(texts[-1].get("baseline"))[1]) <= 1e-6),
        "HARMONY_TEMPO_TEXT_BEAT_NUMBER_ORDER")
    surfaces = [s for s in staff.get("surfaces", []) if s.get("display_staff_id") == source["anchor"]["staff_id"]
        and s.get("system_id") == system]
    from score_data_generator.notation.text_lanes import presentation_staff_lines
    require(len(surfaces) == 1 and surfaces[0].get("line_count") == presentation_staff_lines(semantic, source['anchor']['staff_id'])
        and surfaces[0].get("page_id") == visual["page_id"], "HARMONY_TEMPO_ACTUAL_STAFF")
    if selected_control is not None:
        measures = {m["measure_id"]: m["number"] for m in semantic["measures"]}
        members = surfaces[0].get("source_measure_ids")
        require(type(members) is list and bool(members) and len(set(members)) == len(members)
            and all(identity in measures for identity in members)
            and (measure_number in [measures[identity] for identity in members] if bar_selected
                else min(measures[identity] for identity in members) == measure_number)
            and fragment.get("measure_id") in members,
            "HARMONY_TEMPO_ACTUAL_SYSTEM_START")
    spacings = surfaces[0].get("local_spacing_px")
    require(type(spacings) is list and bool(spacings) and all(type(p) is list and len(p) == 2
        and all(type(v) in (int, float) and isfinite(v) for v in p) and p[1] > 0 for p in spacings),
        "HARMONY_TEMPO_ACTUAL_STAFF")
    space = median(p[1] for p in spacings)
    if anchored:
        from .tempo_curve_geometry import validate_point_anchor
        validate_point_anchor(semantic,source,control,fragment)
    elif bar_selected:
        from .document_presentation import bar_start
        target,_=bar_start(visual,staff,source['anchor']['staff_id'],system,fragment['measure_id'],measure_number,source=semantic)
        require(abs(box[0]-target)<=.01*space,'DOCUMENT_PRESENTATION_BAR_START_ALIGNMENT')
    elif projection is not None and projection["policy"]["horizontal_anchor"]=="staff_start":
        from .document_presentation import staff_start
        target=staff_start(staff,source["anchor"]["staff_id"],system,source=semantic)
        require(abs(box[0]-target)<=.01*space,"DOCUMENT_PRESENTATION_STAFF_START_ALIGNMENT")
    elif document_selected and (page_policy or {}).get('text_lanes') is None:
        meter=[r for r in visual.get('notation_states',()) if r.get('kind')=='meterSig'
            and r.get('display_staff_id')==source['anchor']['staff_id']
            and r.get('measure_number')==r.get('notation_measure_number')==1
            and r.get('cautionary') is False and r.get('system_id')==system]
        require(len(meter)<=1,'DOCUMENT_PRESENTATION_INITIAL_METER_ANCHOR')
        if meter:
            anchors=[o for o in visual.get('objects',()) if o.get('source_svg_id')==meter[0].get('source_svg_id')]
        else:
            ids={e['event_id'] for e in semantic.get('events',()) if e.get('measure_index')==1
                and e.get('display_staff_id')==source['anchor']['staff_id']
                and e.get('onset')=={'numerator':0,'denominator':1}}
            anchors=[o for o in visual.get('objects',()) if ids.intersection(o.get('semantic_event_ids',()))]
        require(bool(anchors),'DOCUMENT_PRESENTATION_INITIAL_MUSIC_ANCHOR')
        target=min(_tempo_box(o.get('geometry'))[0] for o in anchors)
        require(abs(box[0]-target)<=.01*space,'DOCUMENT_PRESENTATION_INITIAL_ANCHOR_ALIGNMENT')
    if document_selected and (page_policy or {}).get('text_lanes') is None:
        moving={c['control_id'] for c in semantic.get('time_controls',())} if bar_selected else {identity}
        if anchored:moving.update(r['transition_id'] for r in semantic['tempo_timeline']['ramps'])
        obstacles=[_tempo_box(r.get('geometry')) for r in
            [*visual.get('objects',()),*visual.get('text_regions',())]
            if r.get('system_id')==system and r.get('source_svg_id') not in moving]
        require(all(b[1]-box[3]>=.75*space-1e-6 for b in obstacles if b[0]<box[2] and b[2]>box[0]),
            'DOCUMENT_PRESENTATION_ACTUAL_OBSTACLE_CLEARANCE')
    source_harmonies = semantic.get("harmonies", [])
    # A selected nonfunctional strategy can have a complete tempo carrier and
    # no harmony controls. Absence is source-owned, not an omitted glyph.
    require(type(source_harmonies) is list and (bool(source_harmonies) or document_selected or strategy_context), "HARMONY_TEMPO_HARMONY_MEMBERSHIP")
    if presentation is not None:
        require(all(type(h.get("display")) is bool and h["display"] == presentation["harmony_display"]
            for h in source_harmonies) and (presentation["harmony_display"]
            or presentation["harmony_display_selection"] in {"explicit", "written_part_projection"}), "COMPOSABLE_PRESENTATION_DISPLAY_BINDING")
    displayed_harmonies = source_harmonies if presentation is None and not document_selected else [h for h in source_harmonies if h["display"]]
    if local_measures is not None:
        displayed_harmonies = [h for h in displayed_harmonies if h['anchor']['measure_index'] in local_measures]
    actual_harmonies = visual.get("harmonies", [])
    require(type(actual_harmonies) is list and [h.get("harmony_id") for h in actual_harmonies]
        == [h.get("harmony_id") for h in displayed_harmonies], "HARMONY_TEMPO_HARMONY_MEMBERSHIP")
    overlays = validate_displays(semantic)
    first = []
    for h, observed in zip(displayed_harmonies, actual_harmonies):
        overlay = overlays.get(h["harmony_id"])
        expected_text = display_text(h, overlay)
        require(all(observed.get(k) == v for k, v in h.items())
            and observed.get("display_spelling") == overlay and observed.get("displayed_text") == expected_text,
            "HARMONY_TEMPO_HARMONY_SOURCE_BINDING")
        rows = observed.get("fragments")
        require(type(rows) is list and len(rows) == 1, "HARMONY_TEMPO_HARMONY_MEMBERSHIP")
        f = rows[0]
        require(f.get("source_svg_id") == h["harmony_id"] and f.get("measure_number") == h["anchor"]["measure_index"]
            and f.get("page_id") == visual["page_id"] and f.get("page_no") == visual['page_no'],
            "HARMONY_TEMPO_HARMONY_SOURCE_BINDING")
        regions = [r for r in visual.get("text_regions", []) if r.get("source_svg_id") == h["harmony_id"]]
        require(len(regions) == 1, "HARMONY_TEMPO_HARMONY_MEMBERSHIP")
        region = regions[0]
        _tempo_owner(region, f, h["harmony_id"])
        require(region.get("harmony_id") == h["harmony_id"] and region.get("time_anchor") == h["anchor"]
            and region.get("text") == expected_text and region.get("owner_kind") == "harmony"
            and region.get("role") == "harmony_symbol" and region.get("font_source") == "verified_bundle_Liberation_css"
            and sorted(_tempo_numbers(region.get("source_shape_numbers"))) == sorted(_tempo_numbers(f.get("shape_numbers")))
            and _tempo_close(_tempo_box(region.get("geometry")), _tempo_box(f.get("geometry"))),
            "HARMONY_TEMPO_HARMONY_SOURCE_BINDING")
        if presentation is not None:
            top, local_space = _presentation_staff(staff, h["anchor"]["staff_id"], f["system_id"], semantic)
            # A global native harmony carrier lives directly under measure,
            # so its historical fragment display_staff_id is None. The exact
            # semantic anchor selects the independently packaged staff surface.
            require(f.get("display_staff_id") in (None, h["anchor"]["staff_id"])
                and _tempo_box(f["geometry"])[3] <= top - .75 * local_space + 1e-6,
                "COMPOSABLE_PRESENTATION_HARMONY_ABOVE_STAFF")
        if f.get("system_id") == system:
            require(f.get("native_system_number") == fragment["native_system_number"], "HARMONY_TEMPO_HARMONY_SOURCE_BINDING")
            first.append((h["harmony_id"], _tempo_box(f["geometry"])))
    from score_data_generator.notation.text_lanes import section_owned_harmony_rows
    if section_owned_harmony_rows(semantic):
        membership = surfaces[0].get('source_measure_ids')
        require(type(membership) is list and bool(membership), 'SECTION_HARMONY_STAFF_MEASURES')
        on_staff = {m['number'] for m in semantic['measures'] if m['measure_id'] in membership}
        require(len(on_staff) == len(membership) and {identity for identity, _ in first} == {
            h['harmony_id'] for h in displayed_harmonies if h['anchor']['measure_index'] in on_staff},
            'SECTION_HARMONY_CARRIER_OWNER')
    require(bool(first) or section_owned_harmony_rows(semantic) or (document_selected or strategy_context) and not displayed_harmonies or presentation is not None and not presentation["harmony_display"],
        "HARMONY_TEMPO_HARMONY_MEMBERSHIP")
    if strategy_context and not source_harmonies:
        require(not any(r.get('owner_kind') == 'harmony' or r.get('role') == 'harmony_symbol'
            for r in [*visual.get('text_regions', ()), *visual.get('objects', ())]),
            'HARMONY_TEMPO_UNREQUESTED_HARMONY_CARRIER')
    if alignment is not None:
        require(alignment.get("page_id") == visual.get("page_id")
            and alignment.get("score_id") == semantic.get("score_id") == visual.get("score_id")
            and alignment.get("time_controls") == visual.get("time_controls")
            and (alignment.get("harmonies") == actual_harmonies if not _groove_only(semantic)
                 else all('harmonies' not in graph for graph in (semantic, visual, alignment))),
            "HARMONY_TEMPO_ALIGNMENT_BINDING")
    harmony_top = min(b[1] for _, b in first) if first else None
    gap, required = (harmony_top-box[3], .75*space) if first else (None, None)
    if first:
        require(gap >= required-1e-6, "HARMONY_TEMPO_ROW_ORDER_GAP")
    if presentation is not None or document_selected or strategy_context:
        top, local_space = _presentation_staff(staff, source["anchor"]["staff_id"], system, semantic)
        require(box[3] <= top - .75 * local_space + 1e-6, "COMPOSABLE_PRESENTATION_TEMPO_ABOVE_STAFF")
        harmonic_ids = {h["harmony_id"] for h in source_harmonies}
        if presentation is not None and not presentation["harmony_display"]:
            require(not any(r.get("source_svg_id") in harmonic_ids or r.get("role") == "harmony_symbol"
                for r in visual.get("text_regions", ()))
                and not any(r.get("source_svg_id") in harmonic_ids for r in visual.get("objects", ())),
                "COMPOSABLE_PRESENTATION_HIDDEN_HARMONY_CARRIER")
    size = visual.get("raster_size")
    require(type(size) is list and len(size) == 2 and all(type(v) is int and v > 0 for v in size)
        and 0 <= box[0] < box[2] <= size[0] and 0 <= box[1] < box[3] <= size[1],
        "HARMONY_TEMPO_PAGE_BOUNDS")
    return {"policy_id": ("initial-tempo-presentation-v1" if document_selected and presentation is None else EXTENSIONS_POLICY) if presentation is None else presentation["policy_id"],
        "status": "ACTUAL_CLEAN_TEMPO_ORDER_RECOMPUTED",
        **({"native_system_number": fragment["native_system_number"], "measure_index": measure_number}
            if selected_control is not None else {}),
        "measurement_frame": "CLEAN_PX", "control_id": identity,
        "tempo_source_shape_numbers": sorted(numbers), "tempo_bbox_xyxy": box, "staff_space_px": space,
        "minimum_gap_per_mille": 750, "required_gap_px": required, "actual_gap_px": gap,
        "harmony_top_px": harmony_top, "first_system_id": system, "harmony_ids": [h for h, _ in first],
        "time_anchor": source["anchor"], "beat_codepoint": evidence["codepoint"] if metronome_printed else None,
        "text_region_ids": [r["region_id"] for r in texts], "coordinate_frame": "CLEAN_PX",
        "complete_tempo_text": [r["text"] for r in texts], "beat_source_shape_number": glyph["source_shape_number"] if metronome_printed else None,
        **({"tempo_projection":projection} if projection is not None else {}),
        **({"dot_source_shape_numbers": [g["source_shape_number"] for g in glyphs[1:]],
            "quarter_equivalent_bpm": evidence["quarter_equivalent_bpm"]} if explicit_beat else {}),
        "scope": "actual_primitive_envelopes_not_glyph_silhouettes",
        "exact_visible_ink": "NOT_COMPUTED", "recognition": "NOT_COMPUTED",
        **({"resolved_presentation": presentation, "displayed_harmony_count": len(actual_harmonies),
            "chord_row_gap_status": "REQUIRED" if presentation["harmony_display"]
                else "NOT_APPLICABLE_NO_DISPLAYED_HARMONY"} if presentation is not None else {})}


def _presentation_staff(staff, staff_id, system_id, semantic=None):
    """Actual line curves establish staff top independently of any receipt."""
    from math import isfinite
    from statistics import median
    surfaces = [s for s in staff.get("surfaces", ()) if s.get("display_staff_id") == staff_id
        and s.get("system_id") == system_id]
    from score_data_generator.notation.text_lanes import presentation_staff_lines
    count = presentation_staff_lines(semantic, staff_id)
    require(len(surfaces) == 1 and surfaces[0].get("line_count") == count,
        "COMPOSABLE_PRESENTATION_ACTUAL_STAFF")
    surface = surfaces[0]
    curves = surface.get("ordered_line_curves_px")
    require(type(curves) in (list, tuple) and len(curves) == count
        and all(type(line) in (list, tuple) and len(line) >= 2
            and all(type(p) in (list, tuple) and len(p) == 2
                and all(type(v) in (int, float) and isfinite(v) for v in p) for p in line)
            for line in curves), "COMPOSABLE_PRESENTATION_STAFF_LINES")
    first = [p[1] for p in curves[0]]
    require(max(first)-min(first) <= 1e-6, "COMPOSABLE_PRESENTATION_HORIZONTAL_STAFF")
    spacing = surface.get("local_spacing_px")
    require(type(spacing) in (list, tuple) and bool(spacing)
        and all(type(pair) in (list, tuple) and len(pair) == 2
            and all(type(v) in (int, float) and isfinite(v) for v in pair) and pair[1] > 0 for pair in spacing),
        "COMPOSABLE_PRESENTATION_ACTUAL_STAFF")
    return first[0], median(pair[1] for pair in spacing)


def _tempo_metadata(value):
    if type(value) is dict:
        return {k: _tempo_metadata(v) for k, v in value.items() if k not in {"geometry", "baseline"}}
    if type(value) is list:
        return [_tempo_metadata(v) for v in value]
    return value


def _tempo_capture_owner(original, child):
    """Compare exact owners after the geometry's clipping has been replayed."""
    expected = _tempo_metadata(original)
    if "visibility" in original and "geometry" in original:
        require("clean_visibility" not in original, "HARMONY_TEMPO_CAPTURE_OWNER")
        clipping = child["geometry"]["clipping"]
        require(clipping in {"NONE", "CLIPPED", "OUTSIDE_PAGE"}, "HARMONY_TEMPO_CAPTURE_OWNER")
        expected["clean_visibility"] = original["visibility"]
        expected["visibility"] = ({"CLIPPED": "PARTIALLY_CLIPPED", "OUTSIDE_PAGE": "OUTSIDE_PAGE"}.get(
            clipping, original["visibility"]))
    require(_tempo_metadata(child) == expected, "HARMONY_TEMPO_CAPTURE_OWNER")


def load_tempo_order(dataset, row, semantic, visual, alignment, transform, read_json, *, capture_map=None, page_policy=None, engraving=None):
    """Validate actual packaged clean geometry and replay every selected carrier."""
    from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY
    from score_data_generator.notation.music_features import presentation_for_view as presentation_for
    presentation = presentation_for(semantic)
    from .page_policy import selected_page_policy
    actual_page=selected_page_policy(dataset.parents[row["parent_id"]],row.get("view_id")) or {}
    require(page_policy is None or page_policy==actual_page,"DOCUMENT_PRESENTATION_SELECTED_PAGE_BINDING")
    page_policy=actual_page
    document_selected="tempo_presentation" in page_policy
    if (presentation is None and not document_selected
            and (semantic.get("structured_harmony") or {}).get("policy", {}).get("policy_id") != EXTENSIONS_POLICY):
        return None
    clean = dataset.by_id[row["clean_parent_id"]]
    require(clean.get("sample_id") == row["clean_parent_id"] and clean.get("coordinate_frame") == "CLEAN_PX"
        and clean.get("clean_parent_id") == clean.get("sample_id")
        and all(clean.get(k) == row.get(k) for k in ("parent_id", "font_id", "page_id", "page_no", "view_id", "split", "split_family")),
        "HARMONY_TEMPO_CLEAN_PARENT_BINDING")
    cv, cs = read_json(clean["roles"]["visual"]), read_json(clean["roles"]["staff_truth"])
    cv, cs = cv.get("visual_truth", cv), cs.get("staff_truth", cs)
    ca = read_json(clean["roles"]["alignment"])
    from .page_policy import selected_page_policy
    page=selected_page_policy(dataset.parents[row["parent_id"]],row.get("view_id")) or {}
    result = validate_tempo_order(semantic, cv, cs, ca,page_policy=page,engraving=engraving)
    if presentation is not None:
        from .page_policy import selected_page_policy
        page = selected_page_policy(dataset.parents[row["parent_id"]], row.get("view_id"))
        require(type(page) is dict and page.get("page_format") == "A4_portrait"
            and page.get("length_mode") == "fixed" and page.get("profile") == "standard",
            "COMPOSABLE_PRESENTATION_PAGE_POLICY")
        selected = page.get("text_lanes")
        require((presentation["selection"] == "explicit") == (selected is not None)
            and (selected is None or selected.get("policy_id") == presentation["policy_id"]),
            "COMPOSABLE_PRESENTATION_SELECTION_BINDING")
        margin = page["margin_mm"] * cv["raster_size"][1] / 297
        boxes = [*([result['tempo_bbox_xyxy']] if result.get('tempo_bbox_xyxy') is not None else []), *[change["tempo_bbox_xyxy"] for change in result.get("tempo_changes", [])], *[_tempo_box(f["geometry"])
            for h in cv["harmonies"] for f in h["fragments"]]]
        require(all(b[1] >= margin - 1e-6 and b[3] <= cv["raster_size"][1] - margin + 1e-6 for b in boxes),
            "COMPOSABLE_PRESENTATION_PAGE_CAPACITY")
    require(alignment.get("time_controls") == ca.get("time_controls")
        and alignment.get("harmonies") == ca.get("harmonies"), "HARMONY_TEMPO_ALIGNMENT_BINDING")
    if transform is None:
        require(visual == cv, "HARMONY_TEMPO_CLEAN_PARENT_BINDING")
    else:
        from .primitive_transport import PrimitiveTransport
        replay = PrimitiveTransport(transform["transform"], page_map=capture_map)
        identities = {result["control_id"], *(change["control_id"] for change in result.get("tempo_changes", []))}
        lanes = [("time_controls", "control_id")]
        if _groove_only(semantic):
            _require_no_groove_harmony(semantic, visual, alignment)
        else:
            identities.update(h["harmony_id"] for h in semantic["harmonies"])
            lanes.append(("harmonies", "harmony_id"))
        for key, identity in (("objects", "visual_id"), ("text_regions", "region_id")):
            before_rows = [r for r in cv[key] if r.get("source_svg_id") in identities]
            after_rows = [r for r in visual[key] if r.get("source_svg_id") in identities]
            before = {r[identity]: r for r in before_rows}
            after = {r[identity]: r for r in after_rows}
            require(len(before) == len(before_rows) and len(after) == len(after_rows)
                and before.keys() == after.keys(), "HARMONY_TEMPO_CAPTURE_MEMBERSHIP")
            for name, original in before.items():
                child = after[name]
                replay.validate(original["geometry"], child["geometry"], prefix="HARMONY_TEMPO_CAPTURE")
                if "baseline" in original:
                    replay.validate(original["baseline"], child["baseline"], prefix="HARMONY_TEMPO_BASELINE")
                _tempo_capture_owner(original, child)
        for key, identity in lanes:
            before = [r for r in cv[key] if r.get(identity) in identities]
            after = [r for r in visual[key] if r.get(identity) in identities]
            require(_tempo_metadata(before) == _tempo_metadata(after), "HARMONY_TEMPO_CAPTURE_OWNER")
            for original, child in zip(before, after):
                for f, g in zip(original["fragments"], child["fragments"]):
                    replay.validate(f["geometry"], g["geometry"], prefix="HARMONY_TEMPO_FRAGMENT")
                if "metronome_glyph" in original and original["metronome_glyph"].get("status")!="SOURCE_ONLY_NOT_PRINTED":
                    replay.validate(original["metronome_glyph"]["geometry"], child["metronome_glyph"]["geometry"],
                        prefix="HARMONY_TEMPO_BEAT")
    return {**result, "clean_parent_id": row["clean_parent_id"], "capture_replay": transform is not None}
