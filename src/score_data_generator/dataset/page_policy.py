"""Independent closed printable-policy and source/engraving wire bindings."""
from .contract import canonical_digest, require

_FORMATS = {"A4_portrait": (2100, 2970), "A3_portrait": (2970, 4200)}
_FIELDS = {"policy_id", "profile", "length_mode", "page_format", "margin_mm", "minimum_staff_space_px",
    "minimum_notehead_height_px", "min_vertical_per_mille", "max_gap_per_mille", "max_measures",
    "allow_partial_last_page", "systems_per_page", "system_gap_spaces", "exact_breaks"}


def page_size_mm(policy):
    """Physical page size from the already closed source page-format enum."""
    require(type(policy) is dict and policy.get("page_format") in _FORMATS,
        "PAGE_POLICY_ID_OR_ENUM")
    return [value / 10 for value in _FORMATS[policy["page_format"]]]


def selected_page_policy(parent, view_id=None):
    """Effective policy copied from the verified source or its planned view."""
    from .views_graph import selected_view
    view = selected_view(parent, view_id)
    return view.get("source_page_policy", parent.get("source_page_policy"))


def validate_page_policy(policy):
    require(type(policy) is dict and set(policy) - {"staff_gap_spaces", "raster_scale", "max_vertical_justification_per_mille", "text_lanes", "part_labels", "part_label_display", "tempo_presentation", "tempo_curve_presentation", "fit_policy", "technique_text", "document_context", "repeat_display", "piano_hands", "fingering", "piano_engraving", "piano_display", "adaptive_staff_gap", "tab_presentation", "slur_placement", "tab_harmonic_placement", "tab_tie_placement", "tab_rest_placement", "sustain_notation", "staffed_chord_symbols", "staff_clefs"} == _FIELDS, "PAGE_POLICY_FIELDS")
    if 'staff_clefs' in policy:
        from score_data_generator.notation.register_reading import STAFF_CLEFS
        require(policy['staff_clefs'] == STAFF_CLEFS, 'STAFF_CLEF_POLICY')
    if 'staffed_chord_symbols' in policy:
        require(policy['staffed_chord_symbols'] is True, 'STAFFED_CHORD_SYMBOLS_SELECTION')
    if 'sustain_notation' in policy:
        from score_data_generator.notation.sustain_carriers import SustainNotation
        require(policy['sustain_notation']==SustainNotation.from_mapping(policy['sustain_notation']).as_mapping(),
            'SUSTAIN_NOTATION_PAGE_POLICY')
    if 'tab_rest_placement' in policy:
        from score_data_generator.notation.tab_rest_placement import TabRestPlacement
        require(policy['tab_rest_placement'] == TabRestPlacement.from_mapping(policy['tab_rest_placement']).as_mapping()
            and (policy['profile'], policy['length_mode'], policy['page_format']) == ('standard', 'fixed', 'A4_portrait'),
            'TAB_REST_PLACEMENT_PAGE_POLICY')
    if 'tab_tie_placement' in policy:
        from score_data_generator.notation.tab_tie_placement import TabTiePlacement
        require(policy['tab_tie_placement'] == TabTiePlacement.from_mapping(policy['tab_tie_placement']).as_mapping()
            and (policy['profile'], policy['length_mode'], policy['page_format']) == ('standard', 'fixed', 'A4_portrait'),
            'TAB_TIE_PLACEMENT_PAGE_POLICY')
    if 'tab_harmonic_placement' in policy:
        from score_data_generator.notation.tab_harmonic_placement import TabHarmonicPlacement
        require(policy['tab_harmonic_placement'] == TabHarmonicPlacement.from_mapping(policy['tab_harmonic_placement']).as_mapping()
            and (policy['profile'], policy['length_mode'], policy['page_format']) == ('standard', 'fixed', 'A4_portrait'),
            'TAB_HARMONIC_PLACEMENT_PAGE_POLICY')
    if 'slur_placement' in policy:
        from score_data_generator.notation.slur_placement import SlurPlacement
        require(policy['slur_placement'] == SlurPlacement.from_mapping(policy['slur_placement']).as_mapping()
            and (policy['profile'], policy['length_mode'], policy['page_format']) == ('standard', 'fixed', 'A4_portrait'),
            'SLUR_PLACEMENT_PAGE_POLICY')
    if 'tab_presentation' in policy:
        from score_data_generator.notation.tab_presentation import TabPresentation
        require(policy['tab_presentation'] == TabPresentation.from_mapping(policy['tab_presentation']).as_mapping()
            and (policy['profile'], policy['length_mode'], policy['page_format']) == ('standard', 'fixed', 'A4_portrait'),
            'TAB_PRESENTATION_PAGE_POLICY')
    if 'adaptive_staff_gap' in policy:
        from score_data_generator.notation.adaptive_staff_gap import normalize
        try:
            normalized_gap = normalize(policy['adaptive_staff_gap'])
        except (ValueError, TypeError):
            normalized_gap = None
        require(type(policy['adaptive_staff_gap']) is dict
            and policy['adaptive_staff_gap'] == normalized_gap
            and policy.get('piano_engraving') == {'policy_id': 'piano-beam-clearance-v1'}
            and 'staff_gap_spaces' not in policy
            and (policy['profile'], policy['length_mode'], policy['page_format']) == ('standard', 'fixed', 'A4_portrait'),
            'ADAPTIVE_STAFF_GAP_PAGE_POLICY')
    if 'piano_display' in policy:
        from score_data_generator.notation.piano_display import normalize
        require(policy['piano_display'] == normalize(policy['piano_display'])
            and policy.get('piano_engraving') == {'policy_id': 'piano-beam-clearance-v1'},
            'PIANO_DISPLAY_PAGE_POLICY')
    if 'piano_engraving' in policy:
        require(type(policy['piano_engraving']) is dict
            and policy['piano_engraving'] == {'policy_id': 'piano-beam-clearance-v1'}
            and (policy['profile'], policy['length_mode'], policy['page_format']) == ('standard', 'fixed', 'A4_portrait'),
            'PIANO_ENGRAVING_PAGE_POLICY')
    if 'fingering' in policy:
        fingers = policy['fingering']
        require(type(fingers) is dict and set(fingers) == {'policy_id', 'show', 'density'}
            and fingers['policy_id'] == 'hand-fingering-display-v1' and type(fingers['show']) is bool
            and type(fingers['density']) is str and fingers['density'] in {'sparse', 'detailed'}
            and (policy['profile'], policy['length_mode'], policy['page_format']) == ('standard', 'fixed', 'A4_portrait'),
            'FINGERING_PAGE_POLICY')
    if 'piano_hands' in policy:
        hands = policy['piano_hands']
        require(type(hands) is dict and set(hands) == {'policy_id', 'show', 'style'}
            and hands['policy_id'] == 'piano-hand-labels-v1' and type(hands['show']) is bool
            and type(hands['style']) is str and hands['style'] in {'abbreviated', 'full'}
            and (policy['profile'], policy['length_mode'], policy['page_format']) == ('standard', 'fixed', 'A4_portrait'),
            'PIANO_HAND_PAGE_POLICY')
    if "repeat_display" in policy:
        from score_data_generator.notation.repeat_display import RepeatDisplay
        require(policy["repeat_display"] == RepeatDisplay.from_mapping(policy["repeat_display"]).as_mapping()
            and (policy["profile"], policy["length_mode"], policy["page_format"]) == ("standard", "fixed", "A4_portrait"),
            "REPEAT_DISPLAY_PAGE_POLICY")
    if 'document_context' in policy:
        from score_data_generator.notation.document_context import DocumentContext
        require(policy['document_context'] == DocumentContext.from_mapping(policy['document_context']).as_mapping()
            and 'fit_policy' not in policy and not policy['exact_breaks'] and policy['systems_per_page']==0
            and (policy['profile'],policy['length_mode'],policy['page_format'])==('standard','fixed','A4_portrait'),
            'DOCUMENT_CONTEXT_PAGE_POLICY')
    if 'technique_text' in policy:
        from score_data_generator.notation.technique_presentation import TechniqueText
        require(policy['technique_text']==TechniqueText.from_mapping(policy['technique_text']).as_mapping()
            and (policy['profile'],policy['length_mode'],policy['page_format'])==('standard','fixed','A4_portrait'),
            'TECHNIQUE_TEXT_PAGE_POLICY')
    from score_data_generator.notation.document_presentation import PartLabelDisplay,TempoPresentation,TempoCurvePresentation
    for name,kind in (("part_label_display",PartLabelDisplay),("tempo_presentation",TempoPresentation),
            ("tempo_curve_presentation",TempoCurvePresentation)):
        if name in policy:
            require(policy[name]==kind.from_mapping(policy[name]).as_mapping()
                and policy["profile"]=="standard" and policy["length_mode"]=="fixed"
                and policy["page_format"]=="A4_portrait", "DOCUMENT_PRESENTATION_PAGE_POLICY")
    if "part_labels" in policy:
        from score_data_generator.notation.part_labels import PartLabels
        require(policy["part_labels"] == PartLabels.from_mapping(policy["part_labels"]).as_mapping()
            and policy["profile"] == "standard" and policy["length_mode"] == "fixed"
            and policy["page_format"] == "A4_portrait" and "text_lanes" not in policy,
            "PART_LABELS_PAGE_POLICY")
    if "text_lanes" in policy:
        from score_data_generator.notation.text_lanes import TextLanes
        require(policy["text_lanes"] == TextLanes.from_mapping(policy["text_lanes"]).as_mapping()
            and policy["profile"] == "standard" and policy["length_mode"] == "fixed", "TEXT_LANES_PAGE_POLICY")
    require(policy["policy_id"] == "printable-score-page-v1"
        and type(policy["profile"]) is str and policy["profile"] in {"full_printable", "standard", "sparse_excerpt"}
        and type(policy["length_mode"]) is str and policy["length_mode"] in {"fixed", "auto_phrase"}
        and type(policy["page_format"]) is str and policy["page_format"] in _FORMATS, "PAGE_POLICY_ID_OR_ENUM")
    for key, low, high in (("margin_mm", 8, 25), ("minimum_staff_space_px", 4, 12),
            ("minimum_notehead_height_px", 2, 8), ("min_vertical_per_mille", 500, 950),
            ("max_gap_per_mille", 50, 250), ("max_measures", 4, 128), ("systems_per_page", 0, 16)):
        require(type(policy[key]) is int and low <= policy[key] <= high, "PAGE_POLICY_BOUND:" + key)
    gaps = policy["system_gap_spaces"]
    require(type(policy["allow_partial_last_page"]) is bool and type(gaps) is list and len(gaps) == 2
        and all(type(n) is int for n in gaps) and 3 <= gaps[0] <= gaps[1] <= 24, "PAGE_POLICY_GAP_OR_LAST_PAGE")
    if "staff_gap_spaces" in policy:
        require(type(policy["staff_gap_spaces"]) is int and 3 <= policy["staff_gap_spaces"] <= 12, "PAGE_POLICY_STAFF_GAP")
    if "raster_scale" in policy:
        require(type(policy["raster_scale"]) is int and policy["raster_scale"] in {40, 60, 80}, "PAGE_POLICY_RASTER_SCALE")
    if "max_vertical_justification_per_mille" in policy:
        value = policy["max_vertical_justification_per_mille"]
        require(type(value) is int and 0 <= value <= 200, "PAGE_POLICY_VERTICAL_JUSTIFICATION")
    breaks = policy["exact_breaks"]
    require(type(breaks) is list and len(breaks) <= 4
        and all(type(page) is list and 1 <= len(page) <= 16
            and all(type(n) is int and 1 <= n <= 6 for n in page) for page in breaks)
        and (not breaks or policy["length_mode"] == "fixed"), "PAGE_POLICY_EXACT_BREAKS")
    require(policy["length_mode"] != "auto_phrase" or policy["profile"] != "sparse_excerpt", "PAGE_POLICY_AUTO_EXCERPT")
    if "fit_policy" in policy:
        from score_data_generator.notation.page_fit_policy import FitPolicy
        require(policy["fit_policy"] == FitPolicy.from_mapping(policy["fit_policy"]).as_mapping(),
            "PAGE_FIT_POLICY_CANONICAL")
        require(policy["profile"] == "standard" and policy["length_mode"] == "fixed"
            and policy["page_format"] == "A4_portrait" and not policy["exact_breaks"]
            and policy["systems_per_page"] == 0, "PAGE_FIT_POLICY_SCOPE_OR_CONFLICT")


def validate_document_engraving(engraving, semantic, render):
    """Source/font/page partition binding shared by optional page observations."""
    require(engraving.get("schema_version") == "omr_engraving_plan_core_v2" and engraving.get("encoded_breaks") is True
        and engraving.get("score_id") == semantic["score_id"]
        and engraving.get("semantic_sha256") == canonical_digest(semantic), "PAGE_ENGRAVING_SOURCE_BINDING")
    require(engraving.get("font_id") == render["font_id"], "PAGE_ENGRAVING_FORMAT_OR_FONT")
    from score_data_generator.notation.document_context import LONG_POLICY, DocumentContext, page_measures
    declared = engraving.get('page_layout', {}).get('document_context', {})
    long_document = declared.get('policy_id') == LONG_POLICY
    context = DocumentContext.from_mapping(declared) if long_document else None
    maximum_pages = 16 if long_document else 4
    maximum_systems = 128 if long_document else 64
    systems = engraving.get("systems")
    require(type(systems) is list and 1 <= len(systems) <= maximum_systems and all(type(s) is dict
        and set(s) == {"system_id", "number", "page_number", "measure_numbers"}
        and type(s["system_id"]) is str and s["system_id"] and type(s["number"]) is int
        and type(s["page_number"]) is int and 1 <= s["page_number"] <= maximum_pages
        and type(s["measure_numbers"]) is list and s["measure_numbers"]
        and all(type(n) is int for n in s["measure_numbers"]) for s in systems), "PAGE_ENGRAVING_SYSTEMS")
    require([s["number"] for s in systems] == list(range(1, len(systems)+1))
        and len({s["system_id"] for s in systems}) == len(systems) and systems[0]["page_number"] == 1
        and all(b["page_number"]-a["page_number"] in (0, 1) for a, b in zip(systems, systems[1:])), "PAGE_ENGRAVING_SYSTEM_ORDER")
    measures = [m["number"] for m in semantic["measures"]]
    require(measures and measures == sorted(set(measures))
        and [n for s in systems for n in s["measure_numbers"]] == measures, "PAGE_ENGRAVING_SOURCE_MEASURES")
    pages = systems[-1]["page_number"]
    if long_document:
        require(context.measure_count == len(measures) and context.page_count == pages,
            'DOCUMENT_V3_ACTUAL_SOURCE_LENGTH')
        page_measures(engraving, pages)
    require(len(render["page_order"]) == pages
        and render["page_order"] == [f"{semantic['score_id']}_p{n:03d}" for n in range(1, pages+1)], "PAGE_ENGRAVING_PAGE_ORDER")
    projection = semantic.get("view_projection")
    require(projection is None or projection.get("page_count") == pages, "PAGE_ENGRAVING_VIEW_PAGE_COUNT")
    return systems, measures, pages, projection


def validate_page_engraving(policy, engraving, semantic, render):
    validate_page_policy(policy)
    rest_placement = engraving.get('page_layout', {}).get('tab_rest_placement')
    if 'tab_rest_placement' in policy or rest_placement is not None:
        require(policy.get('tab_rest_placement') == rest_placement and rest_placement is not None,
            'TAB_REST_PLACEMENT_SOURCE_POLICY_BINDING')
        from score_data_generator.notation.tab_rest_placement import native_hints
        native_hints(semantic, engraving)
    tie_placement = engraving.get('page_layout', {}).get('tab_tie_placement')
    if 'tab_tie_placement' in policy or tie_placement is not None:
        require(policy.get('tab_tie_placement') == tie_placement and tie_placement is not None,
            'TAB_TIE_PLACEMENT_SOURCE_POLICY_BINDING')
        from score_data_generator.notation.tab_tie_placement import TabTiePlacement
        TabTiePlacement.from_mapping(tie_placement).validate_source(semantic)
    harmonic_placement = engraving.get('page_layout', {}).get('tab_harmonic_placement')
    if 'tab_harmonic_placement' in policy or harmonic_placement is not None:
        require(policy.get('tab_harmonic_placement') == harmonic_placement and harmonic_placement is not None,
            'TAB_HARMONIC_PLACEMENT_SOURCE_POLICY_BINDING')
        from score_data_generator.notation.tab_harmonic_placement import TabHarmonicPlacement
        TabHarmonicPlacement.from_mapping(harmonic_placement).validate_source(semantic)
    actual_slur = engraving.get('page_layout', {}).get('slur_placement')
    staffed = engraving.get('page_layout', {}).get('staffed_chord_symbols')
    if 'staffed_chord_symbols' in policy or staffed is not None:
        require(staffed is True and policy.get('staffed_chord_symbols') is True
            and semantic['family'] == 'lead_sheet' and bool(semantic.get('harmonies'))
            and all(h['display'] is True for h in semantic['harmonies'])
            and semantic['composition']['resolved_presentation']['harmony_display'] is True,
            'STAFFED_CHORD_SYMBOLS_BINDING')
    if 'slur_placement' in policy or actual_slur is not None:
        require(policy.get('slur_placement') == actual_slur and actual_slur is not None,
            'SLUR_PLACEMENT_SOURCE_POLICY_BINDING')
        from score_data_generator.notation.slur_placement import SlurPlacement
        SlurPlacement.from_mapping(actual_slur).validate_source(semantic)
    if 'tab_presentation' in policy:
        require(semantic.get('tablature', {}).get('view_kind') == 'tablature'
            and engraving.get('page_layout', {}).get('tab_presentation') == policy['tab_presentation'],
            'TAB_PRESENTATION_VIEW_BINDING')
        from score_data_generator.notation.tab_presentation import validate_generic_context
        validate_generic_context(semantic, engraving)
    declared = semantic.get('composition', {}).get('resolved_presentation', {})
    actual = engraving.get('page_layout', {})
    if any('staff_clefs' in row for row in (policy, declared, actual)):
        from score_data_generator.notation.register_reading import STAFF_CLEFS, check_readings
        require(policy.get('staff_clefs') == declared.get('staff_clefs') == actual.get('staff_clefs')
                == STAFF_CLEFS, 'STAFF_CLEFS_SOURCE_BINDING')
        check_readings(semantic)
    if any('adaptive_staff_gap' in row for row in (policy, declared, actual)):
        require(policy.get('adaptive_staff_gap') == declared.get('adaptive_staff_gap')
            == actual.get('adaptive_staff_gap') and policy.get('adaptive_staff_gap') is not None
            and 'staff_gap_spaces' not in actual,
            'ADAPTIVE_STAFF_GAP_SOURCE_BINDING')
        parts, staves = semantic.get('parts', []), semantic.get('staves', [])
        require(semantic.get('composition', {}).get('policy_id') == 'composable-music-v1'
            and semantic.get('family') == 'piano_grand_staff' and semantic.get('temporal_domain') is None
            and type(parts) is list and len(parts) == 1 and type(parts[0]) is dict
            and parts[0].get('instrument_id') == 'piano' and type(staves) is list and len(staves) == 2
            and all(type(s) is dict and s.get('part_id') == parts[0].get('part_id')
                and s.get('sound_kind') == 'pitched' for s in staves),
            'ADAPTIVE_STAFF_GAP_SOURCE_SCOPE')
    if any('piano_engraving' in row for row in (policy, declared, actual)):
        selection = {'policy_id': 'piano-beam-clearance-v1'}
        require(policy.get('piano_engraving') == declared.get('piano_engraving')
            == actual.get('piano_engraving') == selection,
            'PIANO_ENGRAVING_SOURCE_BINDING')
        # A separate singer is outside the numbered local keyboard pair.
        # The display contract still requires both pitched piano staves.
        from score_data_generator.notation.piano_engraving import keyboard_pair
        require(keyboard_pair(semantic) is not None, 'PIANO_ENGRAVING_SOURCE_SCOPE')
    fit_selected = "fit_policy" in policy or 'document_context' in policy
    require(("page_fit" in render) == fit_selected, "PAGE_FIT_SELECTION_REQUIRED")
    systems, measures, pages, projection = validate_document_engraving(engraving, semantic, render)
    require((engraving.get("page_width"), engraving.get("page_height")) == _FORMATS[policy["page_format"]],
        "PAGE_ENGRAVING_FORMAT_OR_FONT")
    require(4 <= len(measures) <= policy["max_measures"], "PAGE_ENGRAVING_SOURCE_MEASURES")
    if fit_selected:
        from .page_fit import verify
        require(engraving.get("page_layout") == policy, "PAGE_FIT_SOURCE_POLICY_BINDING")
        verify(render["page_fit"],semantic,engraving)
    breaks = policy["exact_breaks"]
    if breaks:
        require(len(breaks) == pages and (projection is None
            or all(t["kind"] == "measure" and len(t["source_measure_numbers"]) == 1 for t in projection["printed_tokens"])),
            "PAGE_ENGRAVING_EXACT_BREAK_PAGES")
        cursor, expected = 0, []
        for page, sizes in enumerate(breaks, 1):
            for size in sizes:
                expected.append((page, measures[cursor:cursor+size]))
                cursor += size
        require(cursor == len(measures) and [(s["page_number"], s["measure_numbers"]) for s in systems] == expected,
            "PAGE_ENGRAVING_EXACT_BREAK_PARTITION")
    elif policy["systems_per_page"]:
        tokens = projection["printed_tokens"] if projection else [{"source_measure_numbers": [n]} for n in measures]
        require(len(tokens) >= pages, "PAGE_ENGRAVING_TOKEN_PAGE_BUDGET")
        for page in range(pages):
            local = tokens[len(tokens)*page//pages:len(tokens)*(page+1)//pages]
            count = min(policy["systems_per_page"], len(local))
            expected = [[n for t in local[len(local)*i//count:len(local)*(i+1)//count] for n in t["source_measure_numbers"]]
                for i in range(count)]
            require([s["measure_numbers"] for s in systems if s["page_number"] == page+1] == expected,
                "PAGE_ENGRAVING_REQUESTED_SYSTEM_COUNT")
