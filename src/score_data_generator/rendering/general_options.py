"""Versioned active multi-family profile, separate from migration options."""

from __future__ import annotations
from .active_engine import ADDITIONAL_ATTRIBUTES

FONT_FAMILIES = {"gootville": "Gootville", "bravura": "Bravura", "leland": "Leland"}
PROFILE_ID = "omr-general-render-v1"
GENERAL_ATTRIBUTES = ADDITIONAL_ATTRIBUTES + (
    "note@accid.ges", "note@oct.ges", "note@staff", "note@stem.dir",
    "chord@staff", "space@dur", "space@dots", "accid@accid",
    "accid@accid.ges", "tuplet@num", "tuplet@numbase", "beam@breaksec",
    "slur@startid", "slur@endid", "tie@startid", "tie@endid",
    "hairpin@startid", "hairpin@endid", "hairpin@form",
    "octave@startid", "octave@endid", "octave@dis", "octave@dis.place",
    "clef@dis", "clef@dis.place",
)
GENERAL_V2_ATTRIBUTES = GENERAL_ATTRIBUTES + (
    "dynam@startid", "dynam@place", "artic@artic", "artic@place",
    "fermata@startid", "fermata@place", "fermata@shape", "breath@startid", "breath@place",
    "trill@startid", "trill@place", "mordent@startid", "mordent@place", "mordent@form",
    "turn@startid", "turn@place", "turn@form", "arpeg@startid", "arpeg@plist", "arpeg@order",
    "pedal@startid", "pedal@endid", "pedal@dir", "pedal@form", "pedal@place",
    "fTrem@beams", "note@stem.mod", "graceGrp@grace", "graceGrp@attach",
    "repeatMark@func", "repeatMark@tstamp", "ending@n", "ending@lendsym",
    "measure@left", "measure@right", "measure@label", "measure@metcon", "meterSig@sym",
    "accid@enclose",
    "slur@curvedir", "slur@startho",
    "tempo@startid", "tempo@place", "reh@startid", "reh@place", "dir@startid", "dir@place",
)


def resolved_page_options(engraving):
    """Physical margins plus explicitly selected internal native lane space."""
    from score_data_generator.core.page_layout import PageLayout
    options = PageLayout.from_mapping(engraving['page_layout']).native_options()
    if 'technique_text' in engraving['page_layout'] and 'time_control_layout' in engraving:
        from score_data_generator.core.grouped_layout import GroupedTimeLayoutV1
        lanes = GroupedTimeLayoutV1.from_mapping(engraving['time_control_layout'])
        offset = max((p.vertical_offset_vu for p in lanes.placements), default=0)
        options['pageMarginTop'] += (offset + 1) * options['unit']
    return options


def general_options(engraving: dict, selected_font: str, *, percussion: bool=False, grouped: bool=False, musical: bool=False, musical_notation: bool=False, common_pitched_notation: bool=False, tablature: bool=False, repedal: bool=False, time_controls=(), expression_plan: bool=False, beat_repeat_chain: bool=False, rhythm_slash: bool=False, piano_hands: bool=False, fingering_plan: bool=False, cue_overlay=None, notation_occurrences: bool=False, ensemble_display: bool=False, harmonics: bool=False, percussion_techniques: bool=False, tab_event_anchors: bool=False) -> dict:
    if selected_font not in FONT_FAMILIES:
        raise ValueError(f'UNQUALIFIED_ACTIVE_FONT:{selected_font}')
    options = {'inputFrom': 'mei', 'pageWidth': engraving.get('page_width', 2100), 'pageHeight': engraving.get('page_height', 2970), 'pageMarginTop': 80, 'pageMarginBottom': 80, 'pageMarginLeft': 80, 'pageMarginRight': 80, 'scale': 40, 'unit': 9.0, 'svgViewBox': True, 'svgHtml5': True, 'svgBoundingBoxes': True, 'svgContentBoundingBoxes': True, 'font': FONT_FAMILIES[selected_font], 'fontFallback': 'Bravura', 'fontTextLiberation': True, 'svgAdditionalAttribute': list(GENERAL_V2_ATTRIBUTES if engraving.get('profile') == 'modern_full_score_core_v2' else GENERAL_ATTRIBUTES), 'breaks': 'encoded', 'condense': 'none', 'header': 'none', 'footer': 'none', 'useBraceGlyph': False, 'octaveAlternativeSymbols': False}
    policy = engraving.get('native_readability')
    if grouped or (percussion and time_controls):
        from score_data_generator.core.grouped_layout import GroupedTimeLayoutV1
        planned_time = GroupedTimeLayoutV1.from_mapping(engraving['time_control_layout'])
        options.update(planned_time.native_options())
        options['svgAdditionalAttribute'] += [f'{tag}@{attribute}' for tag in ('tempo', 'dir', 'reh') for attribute in ('tstamp', 'staff', 'mm', 'mm.unit', 'midi.bpm', 'vo')]
        if grouped or (percussion and 'part_label_display' in engraving.get('page_layout', {})):
            options['svgAdditionalAttribute'] += ['grpSym@symbol', 'grpSym@type', 'label@corresp', 'labelAbbr@corresp']
        if not grouped and percussion and time_controls:
            options['svgAdditionalAttribute'] += ['symbol@glyph.auth', 'symbol@glyph.num']
    if musical:
        options['svgAdditionalAttribute'] += ['harm@tstamp', 'harm@staff', 'harm@place', 'harm@type', 'harm@vo', 'symbol@glyph.auth', 'symbol@glyph.num', 'multiRest@num', 'multiRest@block']
    if beat_repeat_chain:
        options['svgAdditionalAttribute'] += ['beatRpt@beatdef', 'beatRpt@slash']
    if repedal:
        options['svgAdditionalAttribute'] += ['pedal@tstamp', 'pedal@tstamp2', 'pedal@staff', 'pedal@vgrp']
    if musical_notation:
        options['svgAdditionalAttribute'] += ['tempo@mm.dots', 'arpeg@arrow', 'fing@startid', 'fing@staff', 'fing@layer', 'fing@place', 'gliss@startid', 'gliss@endid', 'gliss@staff', 'gliss@layer', 'gliss@lform']
    elif time_controls:
        from score_data_generator.core.metronome import DISPLAY_POLICY
        if any((getattr(control, 'display_policy', None) == DISPLAY_POLICY for control in time_controls)):
            options['svgAdditionalAttribute'].append('tempo@mm.dots')
    if common_pitched_notation:
        options['svgAdditionalAttribute'] += ['trill@endid', 'trill@extender', 'trill@accidupper', 'trill@accidlower', 'trill@staff', 'trill@layer', 'dir@corresp', 'dir@type', 'dir@layer']
        options['svgAdditionalAttribute'] += ['caesura@startid', 'caesura@place', 'arpeg@place']
        options['svgAdditionalAttribute'] += [f'{tag}@{attribute}' for tag in ('dynam', 'fermata', 'breath', 'caesura', 'mordent', 'turn', 'arpeg') for attribute in ('staff', 'layer')]
    if notation_occurrences:
        if not common_pitched_notation:
            raise ValueError('OCCURRENCE_COMMON_NATIVE_OPTIONS_REQUIRED')
        attributes = [f'{tag}@{attribute}' for tag in ('dynam', 'fermata', 'breath', 'caesura', 'trill', 'mordent', 'turn', 'arpeg', 'dir', 'reh', 'hairpin') for attribute in ('staff', 'layer', 'place', 'tstamp', 'corresp')]
        attributes += [f'{tag}@{attribute}' for tag in ('trill', 'mordent', 'turn') for attribute in ('accidupper', 'accidlower', 'delayed')]
        attributes += ['note@head.mod', 'accid@func', 'accid@enclose', 'accid@accid', 'accid@accid.ges', 'graceGrp@type', 'graceGrp@corresp', 'arpeg@enclose']
        for value in attributes:
            if value not in options['svgAdditionalAttribute']:
                options['svgAdditionalAttribute'].append(value)
    if harmonics:
        options['svgAdditionalAttribute'] += ['note@head.shape', 'note@type', 'note@corresp', 'chord@type', 'chord@corresp']
    if percussion or rhythm_slash:
        options['svgAdditionalAttribute'] += ['note@loc', 'note@head.shape']
    if percussion_techniques:
        if not percussion:
            raise ValueError('PERCUSSION_TECHNIQUE_NATIVE_CONTEXT_REQUIRED')
        if 'note@head.mod' not in options['svgAdditionalAttribute']:
            options['svgAdditionalAttribute'].append('note@head.mod')
    if expression_plan:
        if not common_pitched_notation:
            raise ValueError('EXPRESSION_PLAN_COMMON_NATIVE_OPTIONS_REQUIRED')
        options['svgAdditionalAttribute'] += ['hairpin@place', 'hairpin@staff', 'hairpin@layer']
    if tablature:
        options['svgAdditionalAttribute'] += ['tabGrp@dur', 'tabGrp@dots', 'tabGrp@corresp', 'note@tab.course', 'note@tab.fret']
        if 'tab_presentation' in engraving.get('page_layout', {}):
            options['svgAdditionalAttribute'] += ['staffDef@scale', 'note@fontsize', 'tabDurSym@fontsize', 'tempo@fontsize', 'dynam@fontsize']
    if tab_event_anchors:
        if not tablature:
            raise ValueError('TAB_EVENT_ANCHORS_REQUIRE_TAB_VIEW')
        attributes = [f'{tag}@{key}' for tag in ('dynam', 'hairpin') for key in ('type', 'corresp', 'staff', 'layer', 'place')]
        for attribute in attributes:
            if attribute not in options['svgAdditionalAttribute']:
                options['svgAdditionalAttribute'].append(attribute)
    if policy is not None:
        if engraving.get('profile') != 'modern_full_score_core_v2':
            raise ValueError('NATIVE_READABILITY_REQUIRES_CORE_V2')
        from score_data_generator.core.layout import NativeReadability
        native = NativeReadability.from_mapping(policy)
        options.update(slurCurveFactor=float(native.slur_curve_factor), slurEndpointFlexibility=float(native.slur_endpoint_flexibility), slurMargin=float(native.slur_margin))
    if 'native_layout' in engraving:
        from score_data_generator.core.layout_candidates import NativeLayoutV1
        options.update(NativeLayoutV1.from_mapping(engraving['native_layout']).as_mapping()['native_options'])
    if 'page_layout' in engraving:
        options.update(resolved_page_options(engraving))
        if 'tab_rest_placement' in engraving['page_layout']:
            from score_data_generator.notation.tab_rest_placement import TabRestPlacement
            TabRestPlacement.from_mapping(engraving['page_layout']['tab_rest_placement'])
            if not tablature:
                raise ValueError('TAB_REST_PLACEMENT_NATIVE_REQUIRES_TAB_VIEW')
            for attribute in ('rest@loc', 'rest@type'):
                if attribute not in options['svgAdditionalAttribute']:
                    options['svgAdditionalAttribute'].append(attribute)
        if 'tab_tie_placement' in engraving['page_layout']:
            from score_data_generator.notation.tab_tie_placement import TabTiePlacement
            TabTiePlacement.from_mapping(engraving['page_layout']['tab_tie_placement'])
            if not tablature:
                raise ValueError('TAB_TIE_PLACEMENT_NATIVE_REQUIRES_TAB_VIEW')
            for attribute in ('tie@endho', 'tie@type', 'tie@corresp'):
                if attribute not in options['svgAdditionalAttribute']:
                    options['svgAdditionalAttribute'].append(attribute)
        if 'piano_engraving' in engraving['page_layout']:
            from score_data_generator.notation.piano_engraving import PianoEngraving
            PianoEngraving.from_mapping(engraving['page_layout']['piano_engraving'])
            options['beamMixedStemMin'] = 8.0
        if engraving['page_layout'].get('tempo_presentation', {}).get('policy_id') == 'anchored-tempo-presentation-v1':
            for attribute in ('tempo@tstamp', 'tempo@staff', 'dir@tstamp', 'dir@staff', 'dir@type', 'dir@corresp'):
                if attribute not in options['svgAdditionalAttribute']:
                    options['svgAdditionalAttribute'].append(attribute)
    if 'temporal_document' in engraving:
        for attribute in ('symbol@glyph.auth', 'symbol@glyph.num', 'barLine@form', 'barLine@corresp', 'dir@startid', 'dir@staff', 'dir@type', 'dir@corresp', 'reh@startid', 'reh@staff', 'reh@corresp', 'reh@tstamp', 'tempo@startid', 'tempo@staff', 'tempo@mm', 'tempo@mm.unit', 'measure@metcon', 'measure@type', 'measure@corresp'):
            if attribute not in options['svgAdditionalAttribute']:
                options['svgAdditionalAttribute'].append(attribute)
    if piano_hands:
        for attribute in ('dir@startid', 'dir@staff', 'dir@layer', 'dir@place', 'dir@type', 'dir@corresp'):
            if attribute not in options['svgAdditionalAttribute']:
                options['svgAdditionalAttribute'].append(attribute)
    if fingering_plan:
        for attribute in ('fing@startid', 'fing@staff', 'fing@layer', 'fing@place'):
            if attribute not in options['svgAdditionalAttribute']:
                options['svgAdditionalAttribute'].append(attribute)
    if 'piano_display' in engraving.get('page_layout', {}):
        for attribute in ('octave@staff', 'octave@layer', 'rest@staff'):
            if attribute not in options['svgAdditionalAttribute']:
                options['svgAdditionalAttribute'].append(attribute)
    if cue_overlay is not None:
        if cue_overlay.get('policy_id') != 'part-cue-overlay-v1' or cue_overlay.get('role') != 'printed_reference' or type(cue_overlay.get('cue_scale')) is not float or (cue_overlay['cue_scale'] != 0.7):
            raise ValueError('CUE_NATIVE_OPTIONS_POLICY')
        options.update(midiNoCue=True, graceFactor=cue_overlay['cue_scale'])
        for tag in ('note', 'rest', 'mRest', 'beam', 'tie', 'layer', 'dir'):
            for attribute in ('cue', 'type', 'corresp') if tag in {'note', 'rest', 'mRest'} else ('type', 'corresp'):
                value = tag + '@' + attribute
                if value not in options['svgAdditionalAttribute']:
                    options['svgAdditionalAttribute'].append(value)
        for value in ('dir@startid', 'dir@staff', 'dir@layer', 'dir@place', 'rest@loc', 'mRest@loc', 'tie@staff', 'tie@layer'):
            if value not in options['svgAdditionalAttribute']:
                options['svgAdditionalAttribute'].append(value)
    if ensemble_display:
        options.update(condense='auto', condenseFirstPage=True, condenseTempoPages=True)
        attributes = [f'{tag}@corresp' for tag in ('note', 'chord', 'rest', 'mRest', 'beam', 'tuplet', 'slur', 'tie', 'dynam', 'hairpin', 'artic', 'fermata', 'breath', 'trill', 'mordent', 'turn', 'arpeg', 'fing')]
        attributes += ['dir@type', 'dir@staff', 'dir@tstamp']
        for value in attributes:
            if value not in options['svgAdditionalAttribute']:
                options['svgAdditionalAttribute'].append(value)
    if 'sustain_notation' in engraving.get('page_layout', {}):
        from score_data_generator.notation.sustain_carriers import SustainNotation, MEASURE_RESTS
        chosen = SustainNotation.from_mapping(engraving['page_layout']['sustain_notation'])
        owners = (('mRest@corresp',) if chosen.policy_id == MEASURE_RESTS else
                  ('note@corresp', 'chord@corresp', 'tabGrp@corresp'))
        for value in owners:
            if value not in options['svgAdditionalAttribute']:
                options['svgAdditionalAttribute'].append(value)
    # Multiple selected owners may require the same MEI attribute. Native
    # emits each requested entry, so duplicate requests create invalid XML.
    # Preserve the first occurrence and every distinct authority attribute.
    options['svgAdditionalAttribute'] = list(dict.fromkeys(options['svgAdditionalAttribute']))
    return options
