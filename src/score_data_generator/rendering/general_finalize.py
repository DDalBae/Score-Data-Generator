"""Finalize actual notation without legacy receipt annotations."""

from __future__ import annotations

from xml.etree import ElementTree as ET


def _materialize_native_style(root):
    """Expand the pinned native stylesheet, including its actual text faces.

    Presentation attributes have lower CSS specificity than these rules. The
    equivalent explicit values make shared geometry independent of a partial
    CSS interpreter, while unknown styles fail closed.
    """
    namespace = "{http://www.w3.org/2000/svg}"
    identity = root.get("id", "")
    rules = ((["g.ending", "g.fing", "g.reh", "g.tempo"], "font-weight", "bold"),
             (["g.dir", "g.dynam", "g.mNum"], "font-style", "italic"),
             (["g.label"], "font-weight", "normal"),
             (["ellipse", "path", "polygon", "polyline", "rect"], "stroke", "currentColor"))
    expected = "".join(", ".join(f"#{identity} {selector}" for selector in selectors)
                       + " {" + key + ":" + value + ("}" if key == "stroke" else ";}")
                       for selectors, key, value in rules)
    parents = {child: node for node in root.iter() for child in node}
    for sheet in tuple(root.iter(namespace + "style")):
        content = sheet.text or ""
        if "@font-face" in content:
            continue  # TextOutliner verifies the exact bundled CSS before removal.
        if content.strip() != expected:
            raise ValueError("UNSUPPORTED_NATIVE_SVG_STYLESHEET")
        for node in root.iter():
            tag = node.tag.rsplit("}", 1)[-1]
            classes = node.get("class", "").split()
            inline = {entry.split(":", 1)[0].strip() for entry in node.get("style", "").split(";") if ":" in entry}
            for selectors, key, value in rules:
                if key not in inline and any(selector == tag or selector in [tag + "." + cls for cls in classes]
                                             for selector in selectors):
                    node.set(key, value)
        parents[sheet].remove(sheet)


def finalize_general_svg(raw: str, text_outliner=None, text_qualification=None, *, score=None,
                         engraving=None, raster_size=None, _compact_namespace=None,
                         _initial_namespace=None, _adaptive_namespace=None) -> bytes:
    if _compact_namespace not in (None, '', 'svg'):
        raise ValueError('SVG_COMPACT_NAMESPACE_REPLAY_SCOPE')
    if _initial_namespace not in (None, '', 'svg'):
        raise ValueError('SVG_INITIAL_NAMESPACE_REPLAY_SCOPE')
    if _adaptive_namespace not in (None, '', 'svg'):
        raise ValueError('SVG_ADAPTIVE_NAMESPACE_REPLAY_SCOPE')
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = ET.fromstring(raw)
    _materialize_native_style(root)
    parents = {child: node for node in root.iter() for child in node}
    for node in tuple(root.iter()):
        classes = set(node.get("class", "").split())
        if not classes.intersection({"bounding-box", "content-bounding-box"}):
            continue
        parent = parents.get(node)
        cursor = parent
        text_owned = False
        while cursor is not None:
            text_owned |= cursor.tag.rsplit("}", 1)[-1] in {"text", "tspan"}
            cursor = parents.get(cursor)
        if text_owned and parent is not None:
            parent.remove(node)
        else:
            node.set("style", "display:none")
            node.set("visibility", "hidden")
    if score is not None:
        from .rational_boundaries import bind_native_fragments
        bind_native_fragments(root,score)
        from .tempo_curve import prepare_native_anchors
        prepare_native_anchors(root,score)
        from .tab_harmonic import add as add_tab_harmonic
        add_tab_harmonic(root,score,engraving,text_outliner)
        from .tablature_diagram import add_chord_diagrams
        add_chord_diagrams(root, score)
        from .tablature_technique import add_tab_techniques
        add_tab_techniques(root, score)
        from .tab_bend import add_tab_bends
        add_tab_bends(root, score)
        from .guitar_instructions import add as add_guitar_instructions
        add_guitar_instructions(root,score,raster_size)
        from .guitar_chart import add as add_guitar_chart
        add_guitar_chart(root,score,raster_size)
        from .directional_gesture import add_directional_gestures
        add_directional_gestures(root, score)
    if text_outliner is not None:
        if score is not None and engraving is not None:
            from .tab_presentation import prepare as prepare_tab_presentation
            prepare_tab_presentation(root, score, engraving, text_outliner=text_outliner,
                text_qualification=text_qualification)
        text_outliner.outline(root, text_qualification)
    elif any("".join(node.itertext()).strip() for node in root.iter("{http://www.w3.org/2000/svg}text")):
        raise ValueError("TEXT_OUTLINE_CONTEXT_REQUIRED")
    root.set("data-omr-finalizer", "omr-general-finalizer-v1")
    if _initial_namespace is not None:
        ET.register_namespace(_initial_namespace, 'http://www.w3.org/2000/svg')
    final = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    if score is not None:
        from .beam_hooks import finalize_beam_hooks
        final = finalize_beam_hooks(final, score, raster_size)
        from .ledger_edges import fit_terminal_ledgers
        final = fit_terminal_ledgers(final, score, raster_size)
    if score is not None and engraving is not None:
        from .occurrence_layout import finalize_beamed_marks
        final = finalize_beamed_marks(final, score, engraving, raster_size)
        from .tab_presentation import center_frets
        final = center_frets(final, score, engraving, raster_size)
        from .tab_harmonic import finalize_placement
        final = finalize_placement(final, score, engraving, raster_size)
    if score is not None and engraving is not None:
        from .ensemble_surfaces import finalize as finalize_ensemble_surfaces
        final = finalize_ensemble_surfaces(final,score,engraving,raster_size)
    if score is not None:
        from .ossia_layout import finalize_ossia_connectors
        final = finalize_ossia_connectors(final, score, raster_size)
        from .occurrence_layout import finalize_occurrence_priority
        final = finalize_occurrence_priority(final, score, raster_size)
    if score is not None and engraving is not None:
        from .part_cue import finalize_part_cues
        final = finalize_part_cues(final, score, engraving, raster_size)
        from .adaptive_staff_gap import prepare as prepare_staff_gap
        if _adaptive_namespace is not None:
            # Replay the observed cold geometry-import transition after the
            # pristine input was serialized. Production keeps its existing path.
            ET.register_namespace(_adaptive_namespace, 'http://www.w3.org/2000/svg')
        final = prepare_staff_gap(final, score, engraving, raster_size)
        from .piano_rest_layout import finalize_piano_rests
        final = finalize_piano_rests(final, score, engraving, raster_size)
        from .piano_beam_layout import finalize_piano_beams
        final = finalize_piano_beams(final, score, engraving, raster_size)
        from .fingering import finalize_fingering
        final = finalize_fingering(final, score, engraving, raster_size)
        from .piano_hand import finalize_piano_hands
        final = finalize_piano_hands(final, score, engraving, raster_size)
    if score is not None:
        from .tuplet_layout import clear_flat_tuplet_beams, finalize_nested_tuplets, finalize_tab_tuplets
        final = finalize_nested_tuplets(final, score)
        final = finalize_tab_tuplets(final, score)
        final = clear_flat_tuplet_beams(final, score)
    if getattr(getattr(score,"musical",None),"pedal_timeline",None) is not None:
        from .pedal_notch import finalize_pedal_notches
        final = finalize_pedal_notches(final,score)
    if score is not None and any(c.span is not None and c.kind == "glissando" for c in score.notation_controls):
        from .span_finalization import finalize_span_fragments
        final = finalize_span_fragments(final, score)
    if engraving is not None:
        mapping = engraving.as_mapping() if hasattr(engraving, "as_mapping") else engraving
        from score_data_generator.core.layout_candidates import FINAL_LAYOUT_POLICY, NativeLayoutV3
        native = mapping.get("native_layout", {})
        if score is not None and not (native.get("policy_id") == FINAL_LAYOUT_POLICY
                and native.get("candidate_id") != "baseline"):
            from .slur_repair import finalize_ensemble_slurs
            final = finalize_ensemble_slurs(final, score, raster_size)
            from .slur_repair import finalize_realized_guitar_slurs
            final = finalize_realized_guitar_slurs(final, score, raster_size)
            from .slur_repair import finalize_context_slurs
            final = finalize_context_slurs(final, score, raster_size)
        if native.get("policy_id") == FINAL_LAYOUT_POLICY:
            policy = NativeLayoutV3.from_mapping(native).final_policy()
            if policy is not None:
                if score is None:
                    raise ValueError("FINAL_SLUR_SOURCE_SCORE_REQUIRED")
                from .slur_repair import finalize_slur_policy
                final = finalize_slur_policy(final, score, policy, raster_size)
                if native["candidate_id"] == "source_side" and 'technique_text' not in mapping.get('page_layout',{}):
                    from .technique_layout import finalize_technique_text
                    final = finalize_technique_text(final, score, raster_size)
        if score is not None:
            from .tab_tie import finalize_placement as finalize_tab_ties
            final = finalize_tab_ties(final, score, mapping, raster_size)
            from .harmony_layout import finalize_harmony_spacing
            final = finalize_harmony_spacing(final, score, mapping, raster_size)
            from .page_centering import finalize_page_centering
            final = finalize_page_centering(final, score, mapping, raster_size)
            from .text_lane_layout import finalize_text_lanes
            if _compact_namespace is not None:
                ET.register_namespace(_compact_namespace, 'http://www.w3.org/2000/svg')
            final = finalize_text_lanes(final, score, mapping, raster_size)
            if 'technique_text' in mapping.get('page_layout',{}):
                from .technique_layout import finalize_technique_text
                final = finalize_technique_text(final,score,raster_size,page_policy=mapping['page_layout'],engraving=mapping)
            from .tempo_curve import finalize_tempo_curves
            final=finalize_tempo_curves(final,score,mapping,raster_size)
            from .repeat_layout import finalize_repeat_boundaries
            final=finalize_repeat_boundaries(final,score,mapping,raster_size)
            from .state_display_layout import finalize_state_display_spacing
            final=finalize_state_display_spacing(final,score,mapping,raster_size)
            from .adaptive_staff_gap import finalize as finalize_staff_gap
            final = finalize_staff_gap(final, score, mapping, raster_size)
            from .ensemble_surfaces import _measure_numbers
            final = _measure_numbers(final, score.as_mapping(), mapping, raster_size)
            from .tab_system_reflow import finalize as finalize_tab_systems
            final = finalize_tab_systems(final, score, mapping, raster_size)
    return final


def replay_compact_namespace(raw, stored, text_outliner, qualification, *, score, engraving, raster_size):
    """Recompute every receipt under the known initial/compact serializations.

    A cold geometry import used to register svg: during the first compact
    proposal or before initial serialization. A saved first page can consequently
    have different primitive hashes from a warm replay. No hash or receipt is
    discarded: compare the complete independently finalized result, including
    later state and adaptive layout. Default production serialization is unchanged.
    """
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    from score_data_generator.notation.adaptive_staff_gap import selected as adaptive_selected
    if (mapping.get('page_layout', {}).get('text_lanes', {}).get('policy_id') != 'compact-tempo-harmony-v2'
            and not adaptive_selected(mapping)):
        return False
    from .state_display_layout import same_namespace_replay
    namespaces = dict(ET._namespace_map)
    try:
        candidates = [(initial, None, prefix) for initial in ('', 'svg') for prefix in ('', 'svg')]
        if adaptive_selected(mapping):
            # The first geometry import may register svg: only after the
            # pristine adaptive input. Recompute every nested receipt; no
            # primitive, inventory or intermediate hash is ignored.
            candidates = [('', 'svg', prefix) for prefix in ('', 'svg')] + candidates
        for initial, adaptive, prefix in candidates:
                replayed = finalize_general_svg(raw.decode('utf-8'), text_outliner, qualification,
                    score=score, engraving=mapping, raster_size=raster_size,
                    _compact_namespace=prefix, _initial_namespace=initial, _adaptive_namespace=adaptive)
                if (replayed == stored or same_svg_namespace_serialization(replayed, stored)
                        or same_namespace_replay(replayed, stored, score, mapping, raster_size)):
                    return True
        return False
    finally:
        ET._namespace_map.clear()
        ET._namespace_map.update(namespaces)


def same_svg_namespace_serialization(left: bytes, right: bytes) -> bool:
    """Compare only the two known SVG namespace spellings, preserving all else.

    Parsing validates namespace ownership; it never supplies comparison bytes.
    No tree reserialization, whitespace normalization or global namespace
    registration is performed. Callers must separately select this narrow gate.
    """
    from io import BytesIO
    import re

    declaration = b"<?xml version='1.0' encoding='utf-8'?>\n"
    svg = "http://www.w3.org/2000/svg"
    xlink = "http://www.w3.org/1999/xlink"
    default_open = b'<svg xmlns="' + svg.encode("ascii") + b'"'
    prefixed_open = b'<svg:svg xmlns:svg="' + svg.encode("ascii") + b'"'

    def spelling(payload):
        if type(payload) is not bytes or not payload.startswith(declaration):
            return None
        body = payload[len(declaration):]
        # ElementTree's final output has none of these constructs. Never erase
        # comments or interpret declarations/CDATA to make unequal bytes equal.
        if b"<!" in body or b"<?" in body:
            return None
        if body.startswith(default_open):
            prefix = ""
        elif body.startswith(prefixed_open):
            prefix = "svg"
        else:
            return None
        namespaces, root_seen = [], False
        try:
            for event, value in ET.iterparse(BytesIO(payload), events=("start-ns", "start")):
                if event == "start-ns":
                    if root_seen:
                        return None  # Includes same-URI nested shadow declarations.
                    namespaces.append(value)
                    continue
                root_seen = True
                if not isinstance(value.tag, str) or not value.tag.startswith("{" + svg + "}"):
                    return None
                if any(name.startswith("{") and not name.startswith("{" + xlink + "}")
                       for name in value.attrib):
                    return None
        except (ET.ParseError, ValueError):
            return None
        if namespaces not in ([(prefix, svg)], [(prefix, svg), ("xlink", xlink)]):
            return None
        if prefix == "svg":
            # Well-formed XML with comments/CDATA/PI excluded cannot contain a
            # literal '<' inside text or an attribute value. Only tag names match.
            body = default_open + body[len(prefixed_open):]
            body = re.sub(rb"(<\/?)svg:", rb"\1", body)
        return declaration + body

    first, second = spelling(left), spelling(right)
    return first is not None and second is not None and first == second
