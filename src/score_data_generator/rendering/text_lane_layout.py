"""Rigid source-owned initial tempo placement after native text outlining.

Actual primitive envelopes reserve clearance; they are not exact ink masks.
Ordinary native/provider, raster and collision gates remain mandatory.
"""
import json
from statistics import median
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.notation.text_lanes import COMPACT_POLICIES, TextLanes, section_owned_harmony_rows, source_control
from score_data_generator.visual.geometry import envelope_for_shapes, geometry_for_shape
from .page_centering import _index

RECEIPT = "data-omr-text-lanes"
HARMONY_ORDER_RECEIPT = "data-omr-harmony-tempo-order"
COMPOSABLE_RECEIPT = "data-omr-composable-presentation"
GROUPED_HARMONY_CARRIER = "data-omr-grouped-harmony-clearance"


def _box(index, node):
    shapes = index.descendant_shapes(node)
    if node.get('class')=='system':
        from .compact_text_lanes import _curve_shape
        shapes=[s for s in shapes if not _curve_shape(index,s)]
    if not shapes:
        raise ValueError("TEXT_LANES_ACTUAL_INK_REQUIRED")
    return envelope_for_shapes(index, shapes)["bbox_xyxy"]


def _translation(index, node, dx, dy):
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[node]
    if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or min(matrix.a, matrix.d) <= 0:
        raise ValueError("TEXT_LANES_AXIS_ALIGNED_CARRIER_REQUIRED")
    return {"original_transform": node.get("transform"), "dx": dx, "dy": dy,
            "local_dx": dx / matrix.a, "local_dy": dy / matrix.d}


def _transform(row):
    return (row["original_transform"] + " " if row["original_transform"] else "") + (
        f"translate({row['local_dx']:.12g},{row['local_dy']:.12g})")


def _proposal(index, source, engraving):
    policy = TextLanes.from_mapping(engraving["page_layout"]["text_lanes"])
    control = source_control(source, policy_id=policy.policy_id)
    return _proposal_for_control(index, source, engraving, policy, control)


def _proposal_for_control(index, source, engraving, policy, control, *, allow_hidden_harmony=False,reserve_systems=True):
    """Shared real-carrier placement math; selection remains at each boundary."""
    policy.validate()
    nodes = [n for n in index.source_instances(control["control_id"]) if n.get("class") == "tempo"]
    if len(nodes) != 1:
        raise ValueError("TEXT_LANES_SINGLE_NATIVE_TEMPO")
    tempo = nodes[0]
    systems = [n for n in index.elements if n.get("class") == "system" and not index.hidden[n]]
    system = index.ancestor(tempo, "system")
    measure_number=control['anchor']['measure_index']
    from score_data_generator.notation.part_silence import selection
    new_timeline=source.get('tempo_timeline') is not None or selection(source) is not None
    from .compact_text_lanes import _bar_tempo_selected, _anchored_tempo_selected, _bar_tempo_anchor, _layouts,_curve_shape
    layouts=_layouts(index,engraving,source=source)
    bar_selected = _bar_tempo_selected(engraving)
    positions=[i for i,row in enumerate(layouts) if (measure_number in row['measure_numbers']
        if bar_selected else row['measure_numbers'][0]==measure_number)]
    ordinal=positions[0] if len(positions)==1 else -1
    if (not systems or len(systems) != len(layouts) or ordinal<0
            or system is not systems[ordinal] or not new_timeline and ordinal!=0):
        raise ValueError("TEXT_LANES_INITIAL_SYSTEM")
    measure = index.ancestor(tempo, "measure")
    if measure is None or measure.get("data-n") != str(measure_number):
        raise ValueError("TEXT_LANES_INITIAL_MEASURE")
    staff = [n for n in measure if n.get("class") == "staff" and n.get("data-n") == "1"]
    if len(staff) != 1:
        raise ValueError("TEXT_LANES_INITIAL_STAFF")
    lines = [geometry_for_shape(index, s)["bbox_xyxy"] for s in index.descendant_shapes(staff[0])
             if index.parents[s.element] is staff[0]]
    centers = sorted((b[1] + b[3]) / 2 for b in lines)
    from score_data_generator.notation.text_lanes import presentation_staff_lines
    count = presentation_staff_lines(source, control['anchor']['staff_id'])
    if count != 5:
        # Native TAB line segments stop around frets. Count the distinct
        # horizontal string axes, not the number of paths on each axis.
        axes = []
        for y in centers:
            if not axes or abs(y - axes[-1]) > 1e-6: axes.append(y)
        centers = axes
    if len(centers) != count:
        raise ValueError("TEXT_LANES_FIVE_STAFF_LINES")
    if count == 1:
        from score_data_generator.geometry.staff import declared_native_staff_space
        space = declared_native_staff_space(index, staff[0], 9.0)
    else:
        space = median(b - a for a, b in zip(centers, centers[1:]))
    if space <= 0:
        raise ValueError("TEXT_LANES_STAFF_SPACE")
    meters = [n for n in staff[0].iter() if n.get("class") == "meterSig" and not index.hidden[n]]
    if len(meters) > 1:
        raise ValueError("TEXT_LANES_AMBIGUOUS_INITIAL_METER")
    native=None
    if _anchored_tempo_selected(engraving):
        from .tempo_curve import native_anchor
        native=native_anchor(index,control,source)
        target,anchor_kind,anchor=_box(index,tempo)[0],'native_time_anchor',tempo
    elif bar_selected:
        target, anchor_kind, anchor = _bar_tempo_anchor(index, system,
            layouts[ordinal], measure_number, count)
    elif meters:
        anchor = meters[0]
        anchor_kind = "initial_meter"
    else:
        # First applicable musical time, not the next pitched attack.
        events = [e for e in source["events"] if e["measure_index"] == measure_number
                  and e["display_staff_id"] == control["anchor"]["staff_id"]
                  and e["onset"] == {"numerator": 0, "denominator": 1}]
        candidates = [n for e in events for n in index.source_instances(e["event_id"])
                      if n.get("class") in {"note", "chord", "rest", "mRest"}]
        if not candidates:
            raise ValueError("TEXT_LANES_INITIAL_MUSIC_ANCHOR_MISSING")
        anchor = min(candidates, key=lambda n: _box(index, n)[0])
        anchor_kind = "initial_music"
    tempo_box = _box(index, tempo)
    from score_data_generator.notation.document_presentation import page
    selector=page(engraving).get("tempo_presentation")
    if bar_selected:
        pass  # Entire selected carrier aligns with the actual staff/bar boundary.
    elif selector is not None and selector["horizontal_anchor"]=="staff_start":
        from .compact_text_lanes import _staff_start
        target=_staff_start(index,staff[0],count);anchor_kind="staff_start";anchor=staff[0]
    else:target=_box(index,anchor)[0]
    dx = target - tempo_box[0]
    harmonies = [n for n in system.iter() if "harm" in n.get("class", "").split() and not index.hidden[n]]
    source_harmonies = {h["harmony_id"] for h in source.get("harmonies",()) if h["display"]
                        and h["anchor"]["measure_index"] in layouts[ordinal]["measure_numbers"]}
    if ((not harmonies and not allow_hidden_harmony and not section_owned_harmony_rows(source))
            or len(harmonies) != len(source_harmonies)
            or {n.get("data-id") for n in harmonies} != source_harmonies):
        raise ValueError("TEXT_LANES_HARMONY_SOURCE_ROW")
    gap = space * policy.minimum_gap_per_mille / 1000
    obstacles = [_box(index, n) for n in harmonies]
    tempo_shapes = {s.shape_number for s in index.descendant_shapes(tempo)}
    if bar_selected:
        tempo_shapes = {shape.shape_number for node in system.iter()
            if "tempo" in node.get("class", "").split() and not index.hidden[node]
            for shape in index.descendant_shapes(node)}
    for shape in index.descendant_shapes(system):
        if _curve_shape(index,shape):continue
        if shape.shape_number in tempo_shapes:
            continue
        box = geometry_for_shape(index, shape)["bbox_xyxy"]
        if box[0] < tempo_box[2] + dx and box[2] > tempo_box[0] + dx:
            obstacles.append(box)
    dy = min(0., min(b[1] for b in obstacles) - gap - tempo_box[3])
    width, height = index.raster_size
    margin = engraving["page_layout"]["margin_mm"] * height / (
        297 if engraving["page_layout"]["page_format"] == "A4_portrait" else 420)
    # Reserve only the missing space. Propagate to following systems only if
    # their existing gap would fall below the requested minimum (or old gap).
    bands = [_box(index, n) for n in systems]
    # A source-owned technique/continuation can be above the initial tempo.
    # Reserve the actual top of the entire first system, including the moved
    # tempo, before propagating only the missing inter-system clearance.
    from score_data_generator.notation.tab_presentation import compact_system_gap
    tab_gap = compact_system_gap(engraving, width)
    first_shift = margin - min(bands[0][1], tempo_box[1] + dy)
    shifts = [first_shift if tab_gap is not None else max(0., first_shift)]
    for i in range(1, len(systems)):
        prior_gap = bands[i][1] - bands[i-1][3]
        minimum = min(prior_gap, engraving["page_layout"]["system_gap_spaces"][0] * space)
        if source.get('tablature',{}).get('harmony_chart') is not None:
            # New chart ink is part of the actual system band. Its selected
            # owner reserves the declared minimum after adding the grid;
            # a negative native gap must not become permission to overlap.
            minimum = engraving['page_layout']['system_gap_spaces'][0] * space
        if tab_gap is not None:
            minimum = tab_gap
        needed = bands[i-1][3] + shifts[-1] + minimum - bands[i][1]
        shifts.append(needed if tab_gap is not None else max(0., needed))
    # The shared-stem reservation is allowed to grow only. A pre-pack
    # vertical extent can still shrink once all the marks have been placed.
    # The actual packed page must pass both _pack_systems and final extraction.
    from .adaptive_staff_gap import pending_system_pack
    if reserve_systems and (tempo_box[0] + dx < 0 or tempo_box[2] + dx > width
            or (any(b[3] + shift > height - margin + 1e-6 for b, shift in zip(bands, shifts))
                and not pending_system_pack(index, source, engraving))):
        if 'fit_policy' in engraving['page_layout'] or 'document_context' in engraving['page_layout']:
            from .layout_capacity import PageCapacityRejected
            raise PageCapacityRejected()
        raise ValueError("TEXT_LANES_PAGE_CAPACITY")
    return {"policy": policy.as_mapping(), "source_sha256": canonical_sha256(source),
        **({'native_time_anchor':native} if native is not None else {}),
        "engraving_sha256": canonical_sha256(engraving), "control_id": control["control_id"],
        "anchor_kind": anchor_kind, "anchor_svg_id": anchor.get("data-id", anchor.get("id")),
        "staff_space_px": space, "tempo": _translation(index, tempo, dx, dy),
        **({"native_system_number": ordinal + 1, "measure_index": measure_number,
            "original_bbox_px": tempo_box} if bar_selected else {}),
        "systems": [_translation(index, n, 0., shift) for n, shift in zip(systems, shifts)],
        "before_shapes": [{"number": s.shape_number,
            "bbox": geometry_for_shape(index, s)["bbox_xyxy"]} for s in index.descendant_shapes(tempo)]}


def _apply(index, receipt, *, receipt_attribute=RECEIPT):
    for node, row in _harmony_clearance_nodes(index, receipt):
        node.set("transform", _transform(row))
        node.set(GROUPED_HARMONY_CARRIER, row["harmony_id"])
    for placement in [receipt,*receipt.get('tempo_changes',[])]:
        if placement.get('control_id') is None:continue
        tempo = next(n for n in index.source_instances(placement["control_id"]) if n.get("class") == "tempo")
        tempo.set("transform", _transform(placement["tempo"]))
    systems = [n for n in index.elements if n.get("class") == "system" and not index.hidden[n]]
    for node, row in zip(systems, receipt["systems"]):
        if row["dy"]:
            node.set("transform", _transform(row))
    index.root.set(receipt_attribute, json.dumps(receipt, sort_keys=True, separators=(",", ":")))


def _harmony_tempo_control(source, engraving):
    """Select only the new closed H3 source's default initial tempo ordering.

    This grants no existing explicit text-lanes policy a new family/conjunction.
    The unchanged source/MEI owns the tempo; this finalizer moves that complete
    native carrier and reserves space using the existing fixed proposal math.
    """
    from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY
    from score_data_generator.notation.music_features import presentation_for_view as presentation_for
    if not isinstance(source, dict):
        return None
    if presentation_for(source) is not None:
        return None
    document_selected="tempo_presentation" in engraving.get("page_layout",{})
    if document_selected and "text_lanes" in engraving.get("page_layout",{}):
        return None
    structured = source.get("structured_harmony")
    if (not document_selected and (not isinstance(structured, dict) or not isinstance(structured.get("policy"), dict)
            or structured["policy"].get("policy_id") != EXTENSIONS_POLICY)):

        return None
    page = engraving.get("page_layout", {})
    if (not document_selected and (source.get("family") not in {"lead_sheet", "piano_vocal"}
            or not 4 <= len(source.get("measures", ())) <= 8
            or page.get("profile") != "standard" or page.get("length_mode") != "fixed"
            or page.get("page_format") != "A4_portrait" or "text_lanes" in page
            or not engraving.get("systems") or any(s["page_number"] != 1 for s in engraving["systems"])
            or not source.get("harmonies") or any(h.get("semantic_policy") != EXTENSIONS_POLICY
                or h.get("display") is not True for h in source["harmonies"]))):
        raise ValueError("HARMONY_TEMPO_ORDER_SOURCE_SCOPE")
    if document_selected:
        from score_data_generator.notation.document_presentation import tempo_projection
        if (page.get("profile")!="standard" or page.get("length_mode")!="fixed" or page.get("page_format")!="A4_portrait"
                or "text_lanes" in page or not engraving.get("systems") or any(s["page_number"]!=1 for s in engraving["systems"])):
            raise ValueError("DOCUMENT_PRESENTATION_INITIAL_TEMPO_SCOPE")
    controls = source.get("time_controls", ())
    from score_data_generator.notation.role_motion import selected as role_selected
    if role_selected(source.get('score_variation')):
        controls=[c for c in controls if c['kind']=='tempo']
    if document_selected and len(controls)==1:tempo_projection(controls[0],page)
    if len(controls) != 1 or not source.get("staves") or not source.get("parts"):
        raise ValueError("HARMONY_TEMPO_ORDER_INITIAL_CONTROL")
    control, staff = controls[0], source["staves"][0]
    anchor = control.get("anchor", {})
    if (control.get("kind") != "tempo" or control.get("scope") != "global"
            or control.get("placement") != "above" or type(control.get("text")) is not str or not control["text"].strip()
            or type(control.get("metronome_bpm")) is not int or control["metronome_bpm"] <= 0
            or type(anchor.get("measure_index")) is not int or anchor["measure_index"] != 1
            or type(anchor.get("onset")) is not dict or set(anchor["onset"]) != {"numerator", "denominator"}
            or any(type(v) is not int for v in anchor["onset"].values())
            or anchor["onset"] != {"numerator": 0, "denominator": 1}
            or anchor.get("staff_id") != staff["staff_id"] or anchor.get("part_id") != staff["part_id"]
            or staff["part_id"] != source["parts"][0]["part_id"] or type(staff["number"]) is not int or staff["number"] != 1):
        raise ValueError("HARMONY_TEMPO_ORDER_INITIAL_CONTROL")
    return control


def _harmony_order_proposal(index, source, engraving):
    from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY
    control = _harmony_tempo_control(source, engraving)
    if control is None:
        raise ValueError("HARMONY_TEMPO_ORDER_SOURCE_POLICY")
    return {**_proposal_for_control(index, source, engraving, TextLanes(), control,
                allow_hidden_harmony="tempo_presentation" in engraving.get("page_layout",{})),
            "source_policy_id": "initial-tempo-presentation-v1" if "tempo_presentation" in engraving.get("page_layout",{}) else EXTENSIONS_POLICY}


def validate_harmony_tempo_order(index, score, engraving):
    """Restore real carrier/system transforms and recompute the SVG-only receipt."""
    source = score.as_mapping() if hasattr(score, "as_mapping") else score
    selected = _harmony_tempo_control(source, engraving) is not None
    raw = index.root.get(HARMONY_ORDER_RECEIPT)
    if not selected:
        if raw is not None:
            raise ValueError("HARMONY_TEMPO_ORDER_UNREQUESTED_RECEIPT")
        return None
    if index.root.get(RECEIPT) is not None or raw is None:
        raise ValueError("HARMONY_TEMPO_ORDER_RECEIPT_REQUIRED")
    try:
        receipt = json.loads(raw)
        restored = _index(ET.tostring(index.root), index.raster_size)
        restored.root.attrib.pop(HARMONY_ORDER_RECEIPT)
        tempo = next(n for n in restored.source_instances(receipt["control_id"]) if n.get("class") == "tempo")
        nodes = [tempo, *[n for n in restored.elements if n.get("class") == "system" and not restored.hidden[n]]]
        rows = [receipt["tempo"], *receipt["systems"]]
        if len(nodes) != len(rows):
            raise ValueError("HARMONY_TEMPO_ORDER_RECEIPT_SYSTEMS")
        for i, (node, row) in enumerate(zip(nodes, rows)):
            expected = _transform(row) if i == 0 or row["dy"] else row["original_transform"]
            if node.get("transform") != expected:
                raise ValueError("HARMONY_TEMPO_ORDER_CARRIER_TRANSFORM")
            if row["original_transform"] is None:
                node.attrib.pop("transform", None)
            else:
                node.set("transform", row["original_transform"])
        actual = _harmony_order_proposal(_index(ET.tostring(restored.root), index.raster_size), source, engraving)
        if canonical_sha256(receipt) != canonical_sha256(actual):
            raise ValueError("HARMONY_TEMPO_ORDER_RECEIPT_RECOMPUTATION")
        return receipt
    except (KeyError, TypeError, StopIteration, ValueError) as exc:
        raise ValueError("HARMONY_TEMPO_ORDER_INVALID_RECEIPT") from exc


def validate_text_lanes(index, score, engraving):
    from score_data_generator.notation.music_features import presentation_for_view as presentation_for
    source = score.as_mapping() if hasattr(score, "as_mapping") else score
    if index.root.get('data-omr-tempo-curve') is not None:
        from .tempo_curve import stripped_curve_index
        index=stripped_curve_index(index)
    presentation = presentation_for(source)
    from .tab_presentation import SYSTEM_RECEIPT
    if index.root.get(SYSTEM_RECEIPT) is not None and (presentation is not None
            or _harmony_tempo_control(source, engraving) is not None
            or 'text_lanes' in engraving.get('page_layout', {})):
        raise ValueError('TAB_COMPACT_SYSTEMS_UNREQUESTED_RECEIPT')
    if presentation is not None:
        return _validate_composable_presentation(index, source, engraving, presentation)
    if index.root.get(COMPOSABLE_RECEIPT) is not None:
        raise ValueError("COMPOSABLE_PRESENTATION_UNREQUESTED_RECEIPT")
    # H3 uses the shared real-carrier arithmetic as its closed default style.
    # Its SVG-only receipt never becomes the old optional public wire field.
    harmony_order = validate_harmony_tempo_order(index, score, engraving)
    if harmony_order is not None:
        return None
    policy = engraving.get("page_layout", {}).get("text_lanes")
    if policy is not None and policy.get("policy_id") in COMPACT_POLICIES:
        if index.root.get(RECEIPT) is not None:
            raise ValueError("TEXT_LANES_OLD_RECEIPT_ON_COMPACT_POLICY")
        from .compact_text_lanes import validate_compact_text_lanes
        return validate_compact_text_lanes(index, score, engraving)
    if index.root.get("data-omr-compact-text-lanes") is not None:
        raise ValueError("TEXT_LANES_UNREQUESTED_COMPACT_RECEIPT")
    raw = index.root.get(RECEIPT)
    enabled = "text_lanes" in engraving.get("page_layout", {})
    if not enabled:
        if raw is not None:
            raise ValueError("TEXT_LANES_UNREQUESTED_RECEIPT")
        from .tab_presentation import validate_generic_compact_systems
        validate_generic_compact_systems(index, source, engraving)
        # SVG-only evidence; do not create the optional text_lanes wire field.
        return None
    if raw is None:
        raise ValueError("TEXT_LANES_RECEIPT_REQUIRED")
    source = score.as_mapping() if hasattr(score, "as_mapping") else score
    try:
        receipt = json.loads(raw)
        restored = _index(ET.tostring(index.root), index.raster_size)
        restored.root.attrib.pop(RECEIPT)
        tempo = next(n for n in restored.source_instances(receipt["control_id"]) if n.get("class") == "tempo")
        nodes = [tempo, *[n for n in restored.elements if n.get("class") == "system" and not restored.hidden[n]]]
        rows = [receipt["tempo"], *receipt["systems"]]
        if len(nodes) != len(rows):
            raise ValueError("TEXT_LANES_RECEIPT_SYSTEMS")
        for i, (node, row) in enumerate(zip(nodes, rows)):
            expected = _transform(row) if i == 0 or row["dy"] else row["original_transform"]
            if node.get("transform") != expected:
                raise ValueError("TEXT_LANES_CARRIER_TRANSFORM")
            if row["original_transform"] is None:
                node.attrib.pop("transform", None)
            else:
                node.set("transform", row["original_transform"])
        restored = _index(ET.tostring(restored.root), index.raster_size)
        actual = _proposal(restored, source, engraving)
        if canonical_sha256(receipt) != canonical_sha256(actual):
            raise ValueError("TEXT_LANES_RECEIPT_RECOMPUTATION")
        return receipt
    except (KeyError, TypeError, StopIteration, ValueError) as exc:
        raise ValueError("TEXT_LANES_INVALID_RECEIPT") from exc


def finalize_text_lanes(payload, score, engraving, raster_size=None):
    source = score.as_mapping() if hasattr(score, "as_mapping") else score
    from score_data_generator.notation.music_features import presentation_for_view as presentation_for
    presentation = presentation_for(source)
    if presentation is not None:
        return _finalize_composable_presentation(payload, source, engraving, presentation, raster_size)
    if _harmony_tempo_control(source, engraving) is not None:
        index = _index(payload, raster_size)
        if index.root.get(HARMONY_ORDER_RECEIPT) is not None:
            validate_harmony_tempo_order(index, source, engraving)
            return payload
        receipt = _harmony_order_proposal(index, source, engraving)
        _apply(index, receipt, receipt_attribute=HARMONY_ORDER_RECEIPT)
        result = ET.tostring(index.root, encoding="utf-8", xml_declaration=True)
        validate_harmony_tempo_order(_index(result, index.raster_size), source, engraving)
        return result
    if "text_lanes" not in engraving.get("page_layout", {}):
        from .tab_presentation import finalize_generic_compact_systems
        return finalize_generic_compact_systems(payload, score, engraving, raster_size)
    if engraving["page_layout"]["text_lanes"].get("policy_id") in COMPACT_POLICIES:
        from .compact_text_lanes import finalize_compact_text_lanes
        return finalize_compact_text_lanes(payload, score, engraving, raster_size)
    index = _index(payload, raster_size)
    if index.root.get(RECEIPT) is not None:
        validate_text_lanes(index, score, engraving)
        return payload
    receipt = _proposal(index, score.as_mapping(), engraving)
    _apply(index, receipt)
    result = ET.tostring(index.root, encoding="utf-8", xml_declaration=True)
    # Rebuild after both carrier and system translations; never reuse geometry.
    validate_text_lanes(_index(result, index.raster_size), score, engraving)
    return result


def _composable_control(source, engraving, presentation):
    from score_data_generator.notation.text_lanes import COMPACT_V2_POLICY, POLICY
    page = engraving.get("page_layout", {})
    if (page.get("profile") != "standard" or page.get("length_mode") != "fixed"
            or page.get("page_format") != "A4_portrait" or not engraving.get("systems")
            or 'document_context' not in page and any(s.get("page_number") != 1 for s in engraving["systems"])):
        raise ValueError("COMPOSABLE_PRESENTATION_PAGE_SCOPE")
    explicit = page.get("text_lanes")
    if (presentation["policy_id"] not in {POLICY, COMPACT_V2_POLICY}
            or (presentation["selection"] == "explicit") != (explicit is not None)
            or explicit is not None and TextLanes.from_mapping(explicit).policy_id != presentation["policy_id"]):
        raise ValueError("COMPOSABLE_PRESENTATION_SELECTION_BINDING")
    return source_control(source, policy_id=presentation["policy_id"])


def _composable_proposal(index, source, engraving, presentation):
    from score_data_generator.notation.text_lanes import CompactTextLanes
    control = _composable_control(source, engraving, presentation)
    from .compact_text_lanes import _controls,_layouts
    controls=_controls(index,source,engraving)
    sectional_rows = {}
    if presentation["harmony_display"] and section_owned_harmony_rows(source):
        sectional_rows["displayed_harmony_ids_by_system"] = {
            layout["system_id"]: [h["harmony_id"] for h in source["harmonies"]
                if h["display"] and h["anchor"]["measure_index"] in layout["measure_numbers"]]
            for layout in _layouts(index, engraving, source=source)}
    if not controls:
        # A continuation header/span can extend above the first staff even
        # without a tempo. Reuse actual whole-system capacity arithmetic.
        from .compact_text_lanes import _capacity, _systems, _staff_metrics
        systems=_systems(index,engraving,source=source)
        rows=[{'harmonies':[],'dy_px':0.,'staff_space_px':_staff_metrics(index,node,layout['measure_numbers'][0],
                source=source,measure_numbers=layout['measure_numbers'])[2]}
            for node,layout in zip(systems,_layouts(index,engraving,source=source),strict=True)]
        shifts=_capacity(index,systems,rows,[],engraving,preserve_actual_input=True,source=source)
        return {'policy_id':'document-page-without-tempo-v1','source_sha256':canonical_sha256(source),
            'engraving_sha256':canonical_sha256(engraving),'control_id':None,'tempo':None,
            'systems':[_translation(index,node,0.,row['dy_px']) for node,row in zip(systems,shifts,strict=True)],
            'resolved_presentation':presentation, **sectional_rows}
    control=controls[0]
    clearance = _grouped_harmony_clearance(index, source, engraving, presentation)
    measured = index
    if clearance:
        measured = _index(ET.tostring(index.root), index.raster_size)
        for node, row in _harmony_clearance_nodes(measured, {"grouped_harmony_clearance": clearance}):
            node.set("transform", _transform(row))
        measured = _index(ET.tostring(measured.root), index.raster_size)
    from score_data_generator.notation.part_silence import selection
    multiple=source.get('tempo_timeline') is not None or selection(source) is not None
    result = _proposal_for_control(measured, source, engraving, TextLanes(), control,
        allow_hidden_harmony=not presentation["harmony_display"],reserve_systems=not multiple)
    if multiple:
        from score_data_generator.notation.document_presentation import binding
        from score_data_generator.notation.text_lanes import source_controls
        from .compact_text_lanes import (_systems, _staff_metrics, _capacity,
            _bar_tempo_selected, _tempo_collision_limits)
        binding(source,engraving)
        controls=_controls(index,source,engraving)
        changes=[_proposal_for_control(measured,source,engraving,TextLanes(),later,
            allow_hidden_harmony=not presentation['harmony_display'],reserve_systems=False) for later in controls[1:]]
        proposals=[result,*changes]
        systems=_systems(measured,engraving,source=source);rows=[]
        for system,layout in zip(systems,_layouts(measured,engraving,source=source)):
            _,_,space=_staff_metrics(measured,system,layout['measure_numbers'][0],
                source=source,measure_numbers=layout['measure_numbers'])
            rows.append({'harmonies':[],'dy_px':0.,'staff_space_px':space})
        if _bar_tempo_selected(engraving):
            static = [{'control_id': r['control_id'], 'native_system_number': r['native_system_number'],
                'original_bbox_px': r['original_bbox_px'], 'dx_px': r['tempo']['dx'],
                'dy_px': r['tempo']['dy']} for r in proposals]
            limits = _tempo_collision_limits(static, [r['staff_space_px'] for r in rows],
                max_shift_spaces=CompactTextLanes().max_tempo_shift_spaces)
            for proposal, limit in zip(proposals, limits, strict=True):
                node = next(n for n in measured.source_instances(proposal['control_id'])
                    if n.get('class') == 'tempo')
                proposal['tempo'] = _translation(measured, node, proposal['tempo']['dx'], limit['dy_px'])
                proposal['collision_constraints'] = {key: value for key, value in limit.items() if key != 'dy_px'}
        placements=[{'control_id':r['control_id'],'dx_px':r['tempo']['dx'],'dy_px':r['tempo']['dy']} for r in proposals]
        shifts=_capacity(measured,systems,rows,placements,engraving,preserve_actual_input=True,source=source)
        result['systems']=[_translation(measured,node,0.,row['dy_px']) for node,row in zip(systems,shifts)]
        result['tempo_changes']=[{k:v for k,v in r.items() if k!='systems'} for r in changes]
        if any(abs(r['tempo']['dy'])>CompactTextLanes().max_tempo_shift_spaces*r['staff_space_px']+1e-6 for r in proposals):
            raise ValueError('COMPOSABLE_PRESENTATION_TEMPO_SHIFT_CAPACITY')
    # Retain the existing compact movement limit for the common tempo stage.
    # Its page-capacity reservation remains the shared source/carrier math.
    if abs(result["tempo"]["dy"]) > CompactTextLanes().max_tempo_shift_spaces * result["staff_space_px"] + 1e-6:
        raise ValueError("COMPOSABLE_PRESENTATION_TEMPO_SHIFT_CAPACITY")
    return {**result, "resolved_presentation": presentation, **sectional_rows,
        "chord_row_gap_status": ("REQUIRED" if presentation["harmony_display"]
            else "NOT_APPLICABLE_NO_DISPLAYED_HARMONY"),
        **({"grouped_harmony_clearance": clearance} if clearance else {})}


def _harmony_clearance_nodes(index, receipt, *, applied=False):
    """Resolve optional whole carriers; absence keeps old receipts byte exact."""
    rows = receipt.get("grouped_harmony_clearance", ())
    result, seen = [], set()
    for row in rows:
        identity = row["harmony_id"]
        nodes = [node for node in index.source_instances(identity)
            if "harm" in node.get("class", "").split()
            and not index.hidden[node] and not index.in_defs[node]]
        if identity in seen or len(nodes) != 1:
            raise ValueError("COMPOSABLE_PRESENTATION_HARMONY_CLEARANCE_OWNER")
        seen.add(identity)
        result.append((nodes[0], row))
    if applied:
        marked = [node for node in index.elements if node.get(GROUPED_HARMONY_CARRIER) is not None]
        if (set(marked) != {node for node, _ in result}
                or any(node.get(GROUPED_HARMONY_CARRIER) != row["harmony_id"] for node, row in result)):
            raise ValueError("COMPOSABLE_PRESENTATION_HARMONY_CLEARANCE_RECEIPT")
    return result


def _grouped_harmony_clearance(index, source, engraving, presentation):
    """Lift an actually colliding default row within existing compact bounds.

    The native chord positions remain exact when their primitive envelopes are
    already clear. No source event, font outline, notation or quality gate moves.
    """
    from math import isfinite
    from score_data_generator.geometry.text_envelopes import positive_envelope_overlap
    from score_data_generator.notation.meter_timeline import selected
    from score_data_generator.notation.text_lanes import CompactTextLanes, POLICY
    from .compact_text_lanes import (_systems, _staff_metrics, _harmony_nodes, _layouts,
        _obstacles, _limiting_obstacle)
    if (not selected(source) or not presentation["harmony_display"]
            or presentation["policy_id"] != POLICY):
        return []
    policy = CompactTextLanes()
    rows = []
    for system, layout in zip(_systems(index, engraving, source=source), _layouts(index,engraving,source=source)):
        _, _, space = _staff_metrics(index, system, layout["measure_numbers"][0],
            source=source,measure_numbers=layout["measure_numbers"])
        harmonies = _harmony_nodes(index, system, source, layout,
            require_row=not section_owned_harmony_rows(source))
        boxes = [_box(index, node) for _, node in harmonies]
        moving = {node for _, node in harmonies}
        moving.update(node for node in system.iter() if "tempo" in node.get("class", "").split())
        obstacles = _obstacles(index, system, moving)
        # The explicit chart context also owns printed guitar instructions.
        # Their actual outlined text may collide with the native chord row;
        # omission retains the historical notation-only movement trigger.
        chart = source.get('tablature', {}).get('harmony_chart') is not None
        if not any(positive_envelope_overlap(box, obstacle["bbox_px"]) > 0
                for box in boxes for obstacle in obstacles
                if chart or obstacle["owner_class"] != "omr-text-outline"):
            continue
        dy = 0.
        for box in boxes:
            obstacle = _limiting_obstacle(box, obstacles,
                policy.obstacle_horizontal_padding_per_mille * space / 1000)
            if obstacle is not None:
                dy = min(dy, obstacle["bbox_px"][1]
                    - policy.minimum_music_gap_per_mille * space / 1000 - box[3])
        if (not isfinite(dy) or dy >= 0
                or dy < -policy.max_harmony_shift_spaces * space - 1e-6):
            raise ValueError("COMPOSABLE_PRESENTATION_HARMONY_SHIFT_CAPACITY")
        for (harmony, node), box in zip(harmonies, boxes):
            rows.append({"harmony_id": harmony["harmony_id"],
                "engraving_system_id": layout["system_id"],
                "staff_space_px": space, "original_bbox_px": box,
                "source_shape_numbers": [shape.shape_number for shape in index.descendant_shapes(node)],
                **_translation(index, node, 0., dy)})
    return rows


def _assert_composable_final(index, source, engraving, presentation, *, text_stage=False):
    """Every displayed chord stays above its actual source-owned staff."""
    from .compact_text_lanes import (_systems, _staff_metrics, _harmony_nodes, _layouts, _controls,
        _bar_tempo_selected, _assert_tempo_pair_clearance)
    systems = _systems(index, engraving, source=source)
    measures={n for s in _layouts(index,engraving,source=source) for n in s['measure_numbers']}
    expected = {h["harmony_id"] for h in source.get("harmonies",()) if h["display"] and h['anchor']['measure_index'] in measures}
    actual = [n for n in index.elements if "harm" in n.get("class", "").split()
        and not index.hidden[n] and not index.in_defs[n]]
    if len(actual) != len(expected) or {n.get("data-id") for n in actual} != expected:
        raise ValueError("COMPOSABLE_PRESENTATION_HARMONY_MEMBERSHIP")
    from score_data_generator.notation.text_lanes import source_controls
    tempos=[]
    for control in _controls(index,source,engraving):
        actual_tempo=[n for n in index.source_instances(control["control_id"])
            if "tempo" in n.get("class", "").split() and not index.hidden[n]]
        if len(actual_tempo)!=1:raise ValueError("COMPOSABLE_PRESENTATION_COMPLETE_TEMPO_REQUIRED")
        tempos.extend(actual_tempo)
    if {n for n in index.elements if n.get('class')=='tempo' and not index.hidden[n]}!=set(tempos):
        raise ValueError('COMPOSABLE_PRESENTATION_COMPLETE_TEMPO_REQUIRED')
    margin = engraving["page_layout"]["margin_mm"] * index.raster_size[1] / 297
    width, height = index.raster_size
    for system, layout in zip(systems, _layouts(index,engraving,source=source)):
        _, top, space = _staff_metrics(index, system, layout["measure_numbers"][0],
            source=source,measure_numbers=layout["measure_numbers"])
        if presentation["harmony_display"]:
            for _, node in _harmony_nodes(index, system, source, layout,
                    require_row=not section_owned_harmony_rows(source)):
                if _box(index, node)[3] > top - .75 * space + 1e-6:
                    raise ValueError("COMPOSABLE_PRESENTATION_HARMONY_ABOVE_STAFF")
        if any(_box(index,t)[3]>top-.75*space+1e-6 for t in tempos if index.ancestor(t,'system') is system):
            raise ValueError("COMPOSABLE_PRESENTATION_TEMPO_ABOVE_STAFF")
        if _bar_tempo_selected(engraving):
            _assert_tempo_pair_clearance([_box(index, node) for node in tempos
                if index.ancestor(node, 'system') is system], space)
        box = _box(index, system)
        from .adaptive_staff_gap import pending_system_pack
        if (box[0] < -1e-6 or box[2] > width + 1e-6 or box[1] < margin - 1e-6
                or (box[3] > height - margin + 1e-6
                    and not (text_stage and pending_system_pack(index, source, engraving)))):
            raise ValueError("COMPOSABLE_PRESENTATION_PAGE_CAPACITY")


def _validate_composable_presentation(index, source, engraving, presentation):
    from score_data_generator.notation.text_lanes import COMPACT_V2_POLICY
    _composable_control(source, engraving, presentation)
    if index.root.get(HARMONY_ORDER_RECEIPT) is not None or index.root.get(RECEIPT) is not None:
        raise ValueError("COMPOSABLE_PRESENTATION_LEGACY_RECEIPT_CONFLICT")
    if presentation["harmony_display"] and presentation["policy_id"] == COMPACT_V2_POLICY:
        if index.root.get(COMPOSABLE_RECEIPT) is not None:
            raise ValueError("COMPOSABLE_PRESENTATION_DUPLICATE_STAGE")
        from .compact_text_lanes import validate_compact_text_lanes
        result = validate_compact_text_lanes(index, source, engraving)
        _assert_composable_final(index, source, engraving, presentation)
        return result
    if index.root.get("data-omr-compact-text-lanes") is not None:
        raise ValueError("COMPOSABLE_PRESENTATION_DUPLICATE_STAGE")
    raw = index.root.get(COMPOSABLE_RECEIPT)
    if raw is None:
        raise ValueError("COMPOSABLE_PRESENTATION_RECEIPT_REQUIRED")
    try:
        receipt = json.loads(raw)
        restored = _index(ET.tostring(index.root), index.raster_size)
        restored.root.attrib.pop(COMPOSABLE_RECEIPT)
        placements=[p for p in [receipt,*receipt.get('tempo_changes',[])] if p.get('control_id') is not None]
        tempos=[next(n for n in restored.source_instances(p['control_id']) if n.get('class')=='tempo') for p in placements]
        nodes = [*tempos, *[n for n in restored.elements if n.get("class") == "system" and not restored.hidden[n]]]
        rows = [*[p['tempo'] for p in placements], *receipt["systems"]]
        for node, row in _harmony_clearance_nodes(restored, receipt, applied=True):
            node.attrib.pop(GROUPED_HARMONY_CARRIER)
            nodes.append(node)
            rows.append(row)
        if len(nodes) != len(rows):
            raise ValueError("COMPOSABLE_PRESENTATION_RECEIPT_SYSTEMS")
        for ordinal, (node, row) in enumerate(zip(nodes, rows)):
            applied = _transform(row) if ordinal < len(tempos) or row["dy"] else row["original_transform"]
            if node.get("transform") != applied:
                raise ValueError("COMPOSABLE_PRESENTATION_CARRIER_TRANSFORM")
            if row["original_transform"] is None:
                node.attrib.pop("transform", None)
            else:
                node.set("transform", row["original_transform"])
        actual = _composable_proposal(_index(ET.tostring(restored.root), index.raster_size), source, engraving, presentation)
        if canonical_sha256(receipt) != canonical_sha256(actual):
            raise ValueError("COMPOSABLE_PRESENTATION_RECEIPT_RECOMPUTATION")
        _assert_composable_final(index, source, engraving, presentation, text_stage=True)
        return None  # SVG-only receipt; existing public text-lanes wire stays exact.
    except (KeyError, TypeError, StopIteration, ValueError, OverflowError) as exc:
        raise ValueError("COMPOSABLE_PRESENTATION_INVALID_RECEIPT") from exc


def _finalize_composable_presentation(payload, source, engraving, presentation, raster_size):
    from score_data_generator.notation.text_lanes import COMPACT_V2_POLICY
    _composable_control(source, engraving, presentation)
    index = _index(payload, raster_size)
    if presentation["harmony_display"] and presentation["policy_id"] == COMPACT_V2_POLICY:
        if any(index.root.get(key) is not None for key in (COMPOSABLE_RECEIPT, RECEIPT, HARMONY_ORDER_RECEIPT)):
            raise ValueError("COMPOSABLE_PRESENTATION_DUPLICATE_STAGE")
        from .compact_text_lanes import finalize_compact_text_lanes
        result = finalize_compact_text_lanes(payload, source, engraving, raster_size)
        _validate_composable_presentation(_index(result, index.raster_size), source, engraving, presentation)
        return result
    if index.root.get(COMPOSABLE_RECEIPT) is not None:
        _validate_composable_presentation(index, source, engraving, presentation)
        return payload
    if any(index.root.get(key) is not None for key in (RECEIPT, HARMONY_ORDER_RECEIPT, "data-omr-compact-text-lanes")):
        raise ValueError("COMPOSABLE_PRESENTATION_DUPLICATE_STAGE")
    _apply(index, _composable_proposal(index, source, engraving, presentation), receipt_attribute=COMPOSABLE_RECEIPT)
    result = ET.tostring(index.root, encoding="utf-8", xml_declaration=True)
    _validate_composable_presentation(_index(result, index.raster_size), source, engraving, presentation)
    return result
