"""Selected TAB carrier sizing through ordinary finalization, before truth.

Pinned native TAB ignores note/control fontsize. Keep its six physical lines
and event anchors; use the qualified text owner for the selected ordinary-size
carriers. Subsequent layout, collision checks and raw replay remain mandatory.
"""
from fractions import Fraction
import re
from xml.etree import ElementTree as ET

SVG = '{http://www.w3.org/2000/svg}'
RECEIPT = 'data-omr-tab-presentation'


def _selection(score, engraving):
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    value = (mapping or {}).get('page_layout', {}).get('tab_presentation')
    if value is None:
        return None
    from score_data_generator.core.tablature import is_tab_view
    from score_data_generator.notation.tab_presentation import TabPresentation
    if not is_tab_view(score):
        raise ValueError('TAB_PRESENTATION_REQUIRES_TAB_VIEW')
    return TabPresentation.from_mapping(value), mapping


def prepare(root, score, engraving, *, text_outliner=None, text_qualification=None):
    selected = _selection(score, engraving)
    if selected is None:
        return
    policy, layout = selected
    if root.get(RECEIPT) is not None:
        raise ValueError('TAB_PRESENTATION_RAW_INPUT_REQUIRED')
    definition = next((n for n in root if n.get('class') == 'definition-scale'), None)
    if definition is None:
        raise ValueError('TAB_PRESENTATION_NATIVE_FRAME')
    box = tuple(map(float, definition.get('viewBox', '').split()))
    if len(box) != 4 or box[:2] != (0, 0) or box[2] <= 0:
        raise ValueError('TAB_PRESENTATION_NATIVE_FRAME')
    unit = 18 * box[2] / layout['page_width']
    # Preserved native size is 324/180 ordinary spaces. Round upward one
    # native unit so the measured outline also meets the selected 8.56px
    # minimum (the unrounded baseline minimum is 8.555625px at 7.2px/space).
    # This sets a font size, not a claim about actual glyph height.
    fret_size = unit * (325 / 180)
    assignments = {a.note_id: a for a in score.musical.tablature.assignments}
    controls = {c.control_id for c in (*score.time_controls, *score.notation_controls)}
    parents = {c: p for p in root.iter() for c in p}
    from score_data_generator.notation.tab_presentation import COMPACT_POLICIES
    if policy.policy_id in COMPACT_POLICIES:
        fret_size = _qualified_fret_size(root, assignments, parents, unit, fret_size,
            text_outliner, text_qualification)
    def ancestor(node, cls):
        while node is not None:
            if node.get('class') == cls:
                return node
            node = parents.get(node)
    for node in root.iter():
        cls = node.get('class')
        identity = node.get('data-id')
        if cls == 'note' and identity in assignments:
            if node.get('data-tab.fret') != str(assignments[identity].fret):
                raise ValueError('TAB_PRESENTATION_NATIVE_FRET_BINDING')
            texts = list(node.iter(SVG+'text'))
            if len(texts) != 1:
                raise ValueError('TAB_PRESENTATION_NATIVE_FRET_TEXT')
            for span in texts[0].iter():
                if span.get('font-size') and span.get('font-size') != '0px':
                    span.set('font-size', format(fret_size, '.12g')+'px')
            node.set('data-tab-fret-size', format(fret_size, '.12g'))
        elif cls in ('tempo', 'dynam') and identity in controls:
            staff = ancestor(node, 'staff')
            if staff is None:
                measure = ancestor(node, 'measure')
                staff = next((n for n in (() if measure is None else measure) if n.get('class') == 'staff'), None)
            if staff is None:
                raise ValueError('TAB_PRESENTATION_CONTROL_STAFF')
            ys = sorted({float(m[2]) for n in staff if n.tag == SVG+'path'
                and (m := re.fullmatch(r'M([-+.\d]+) ([-+.\d]+) L([-+.\d]+) ([-+.\d]+)', n.get('d','')))
                and m[2] == m[4]})
            if len(ys) != 6 or ys[1] <= ys[0]:
                raise ValueError('TAB_PRESENTATION_CONTROL_LINES')
            factor = unit / (ys[1]-ys[0])
            for child in node.iter():
                size = child.get('font-size')
                if size and size != '0px':
                    child.set('font-size', format(float(size.removesuffix('px'))*factor, '.12g')+'px')
                if child.tag == SVG+'use':
                    transform = child.get('transform', '')
                    match = re.fullmatch(r'(translate\([^)]+\) )scale\(([-+.\d]+), ([-+.\d]+)\)', transform)
                    if match is None or match[2] != match[3]:
                        raise ValueError('TAB_PRESENTATION_NATIVE_CONTROL_TRANSFORM')
                    scale = float(match[2])*factor
                    child.set('transform', f'{match[1]}scale({scale:.12g}, {scale:.12g})')
    root.set(RECEIPT, policy.policy_id)



def _qualified_fret_size(root, assignments, parents, unit, baseline, outliner, qualification):
    """One minimum sufficient size for actual selected fret strings only."""
    from math import isfinite
    from .text_outline import _style

    if (outliner is None or not isinstance(qualification, dict)
            or not qualification.get('requirements', {}).get('tablature_digits')):
        raise ValueError('TAB_PRESENTATION_QUALIFIED_FRET_METRICS_REQUIRED')
    if not isfinite(unit) or unit <= 0 or not isfinite(baseline) or baseline <= 0:
        raise ValueError('TAB_PRESENTATION_FINITE_FRET_METRICS')
    required = Fraction(str(baseline))
    minimum = Fraction(str(unit)) * Fraction(107, 90)
    selected = set()
    for node in root.iter():
        identity = node.get('data-id')
        if node.get('class') != 'note' or identity not in assignments:
            continue
        if identity in selected or node.get('data-tab.fret') != str(assignments[identity].fret):
            raise ValueError('TAB_PRESENTATION_NATIVE_FRET_BINDING')
        selected.add(identity)
        texts = list(node.iter(SVG+'text'))
        if len(texts) != 1:
            raise ValueError('TAB_PRESENTATION_NATIVE_FRET_TEXT')
        text = texts[0]
        runs = [n for n in text.iter() if n.text and n.text.strip()]
        if (not runs or any(n.tag not in (SVG+'text', SVG+'tspan') for n in text.iter())
                or any(n.tail and n.tail.strip() for n in text.iter())
                or ''.join(n.text.strip() for n in runs) != str(assignments[identity].fret)):
            raise ValueError('TAB_PRESENTATION_NATIVE_FRET_TEXT')
        faces = set()
        for run in runs:
            chain=[]; cursor=run
            while cursor is not None:
                chain.append(cursor);cursor=parents.get(cursor)
            style={'font-size':'0','font-weight':'normal','font-style':'normal','font-family':'Liberation'}
            for ancestor in reversed(chain):
                style=_style(ancestor,style)
            if style['font-family'].strip("\"'") not in ('Liberation','Liberation, serif'):
                raise ValueError('TAB_PRESENTATION_QUALIFIED_FRET_FAMILY')
            faces.add(style['font-weight']+'-'+style['font-style'])
        if len(faces) != 1:
            raise ValueError('TAB_PRESENTATION_UNIFORM_FRET_FACE')
        ratio=outliner.text_height_ratio(str(assignments[identity].fret),faces.pop(),qualification)
        if not isinstance(ratio,Fraction) or ratio <= 0:
            raise ValueError('TAB_PRESENTATION_FINITE_FRET_METRICS')
        required=max(required,minimum/ratio)
    if not selected:
        raise ValueError('TAB_PRESENTATION_REQUIRED_FRET_UNOBSERVED')
    if required <= Fraction(str(baseline)):
        return baseline  # Preserve exact historical bytes when the size suffices.
    # The preserved 325/180 size already uses whole canonical native units.
    # Round the actual requirement upward on that same scale, never the gate.
    canonical=required * 180 / Fraction(str(unit))
    native_units=(canonical.numerator+canonical.denominator-1)//canonical.denominator
    sized=unit*(native_units/180)
    if not isfinite(sized) or not 0 < sized <= 1000:
        raise ValueError('TAB_PRESENTATION_FRET_SIZE_OUTSIDE_QUALIFIED_TEXT')
    return sized


def center_frets(payload, score, engraving, raster_size):
    selected = _selection(score, engraving)
    if selected is None:
        return payload
    from .svg_index import SvgIndex
    index = SvgIndex(payload, raster_size)
    if index.root.get(RECEIPT) != selected[0].policy_id:
        raise ValueError('TAB_PRESENTATION_PREPARATION_REQUIRED')
    assignments = {a.note_id: a for a in score.musical.tablature.assignments}
    for identity, assignment in assignments.items():
        nodes = index.source_instances(identity)
        if not nodes:
            continue  # This leaf belongs to another document page.
        if len(nodes) != 1:
            raise ValueError('TAB_PRESENTATION_FRET_OWNER')
        note = nodes[0]
        staff = index.ancestor(note, 'staff')
        lines = [s for n in staff if n.tag == SVG+'path' for s in index.descendant_shapes(n)
            if s.visible and s.bbox and abs(s.bbox[3]-s.bbox[1]) < 2]
        ys = sorted({round((s.bbox[1]+s.bbox[3])/2, 8) for s in lines})
        groups = [n for n in note.iter() if n.get('class') == 'omr-text-outline']
        shapes = [s for g in groups for s in index.descendant_shapes(g) if s.visible and s.bbox]
        if len(ys) != 6 or len(groups) != 1 or not shapes:
            raise ValueError('TAB_PRESENTATION_FRET_OUTLINE_REQUIRED')
        low, high = min(s.bbox[1] for s in shapes), max(s.bbox[3] for s in shapes)
        target = ys[assignment.string_number-1]
        matrix = index.matrices[groups[0]]
        if abs(matrix.b)+abs(matrix.c) > 1e-9 or matrix.d <= 0:
            raise ValueError('TAB_PRESENTATION_FRET_FRAME')
        dy = (target-(low+high)/2)/matrix.d
        groups[0].set('transform', (groups[0].get('transform','')+f' translate(0,{dy:.12g})').strip())
    return ET.tostring(index.root, encoding='utf-8', xml_declaration=True)


# SVG-only evidence for the generic TAB caller. This is not another public
# style or musical selection; compact v2 owns this whole-system placement.
SYSTEM_RECEIPT = 'data-omr-compact-tab-systems'


def _compact_systems_selected(source, engraving):
    from score_data_generator.notation.tab_presentation import COMPACT_POLICY, TabPresentation
    value = engraving.get('page_layout', {}).get('tab_presentation')
    if value is None or value.get('policy_id') != COMPACT_POLICY:
        return False
    TabPresentation.from_mapping(value)
    from score_data_generator.notation.tab_presentation import validate_generic_context
    validate_generic_context(source, engraving)
    if (source.get('tablature') or {}).get('view_kind') != 'tablature':
        raise ValueError('TAB_PRESENTATION_REQUIRES_TAB_VIEW')
    return True


def _compact_systems_proposal(index, source, engraving):
    from score_data_generator.contracts import canonical_sha256
    from score_data_generator.notation.tab_presentation import COMPACT_POLICY
    from score_data_generator.visual.geometry import geometry_for_shape
    from .compact_text_lanes import _capacity, _systems
    if not _compact_systems_selected(source, engraving) or index.root.get(RECEIPT) != COMPACT_POLICY:
        raise ValueError('TAB_PRESENTATION_PREPARATION_REQUIRED')
    systems = _systems(index, engraving, source=source)
    # The common capacity owner overrides this with ordinary-space g0 for
    # compact TAB. Do not ask the routed-tempo helper to infer generic TAB's
    # six strings as a five-line pitched staff, or use string gap as g0.
    unit = 18 * index.raster_size[0] / engraving['page_width']
    rows = [dict(harmonies=[], dy_px=0., staff_space_px=unit) for _ in systems]
    shifts = _capacity(index, systems, rows, [], engraving,
        preserve_actual_input=True, source=source)
    geometry = []
    for shape in index.shapes:
        if not shape.visible:
            continue
        box = geometry_for_shape(index, shape).get('bbox_xyxy')
        if box is None:
            raise ValueError('TAB_COMPACT_SYSTEMS_ACTUAL_GEOMETRY_REQUIRED')
        geometry.append([shape.shape_number, shape.node_number, box])
    return dict(policy_id=COMPACT_POLICY, source_sha256=canonical_sha256(source),
        engraving_sha256=canonical_sha256(engraving), raster_size=list(index.raster_size),
        input_geometry_sha256=canonical_sha256(geometry), systems=shifts)


def validate_generic_compact_systems(index, score, engraving):
    """Restore complete system transforms and recompute the actual proposal."""
    import json
    from score_data_generator.contracts import canonical_sha256
    from .compact_text_lanes import _systems, _transform
    from .page_centering import _index
    source = score.as_mapping() if hasattr(score, 'as_mapping') else score
    raw = index.root.get(SYSTEM_RECEIPT)
    if not _compact_systems_selected(source, engraving):
        if raw is not None:
            raise ValueError('TAB_COMPACT_SYSTEMS_UNREQUESTED_RECEIPT')
        return None
    if raw is None:
        raise ValueError('TAB_COMPACT_SYSTEMS_RECEIPT_REQUIRED')
    try:
        receipt = json.loads(raw)
        restored = _index(ET.tostring(index.root), index.raster_size)
        restored.root.attrib.pop(SYSTEM_RECEIPT)
        nodes = _systems(restored, engraving, source=source)
        if len(nodes) != len(receipt['systems']):
            raise ValueError('TAB_COMPACT_SYSTEMS_COUNT')
        for node, row in zip(nodes, receipt['systems'], strict=True):
            expected = _transform(row) if row['dy_px'] else row['original_transform']
            if node.get('data-id') != row['native_system_id'] or node.get('transform') != expected:
                raise ValueError('TAB_COMPACT_SYSTEMS_CARRIER_TRANSFORM')
            if row['original_transform'] is None:
                node.attrib.pop('transform', None)
            else:
                node.set('transform', row['original_transform'])
        actual = _compact_systems_proposal(
            _index(ET.tostring(restored.root), index.raster_size), source, engraving)
        if canonical_sha256(receipt) != canonical_sha256(actual):
            raise ValueError('TAB_COMPACT_SYSTEMS_RECOMPUTATION')
        return receipt
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError('TAB_COMPACT_SYSTEMS_INVALID_RECEIPT') from exc


def finalize_generic_compact_systems(payload, score, engraving, raster_size=None):
    import json
    from .compact_text_lanes import _systems, _transform
    from .page_centering import _index
    source = score.as_mapping() if hasattr(score, 'as_mapping') else score
    if not _compact_systems_selected(source, engraving):
        return payload
    index = _index(payload, raster_size)
    if index.root.get(SYSTEM_RECEIPT) is not None:
        validate_generic_compact_systems(index, source, engraving)
        return payload
    receipt = _compact_systems_proposal(index, source, engraving)
    for node, row in zip(_systems(index, engraving, source=source), receipt['systems'], strict=True):
        if row['dy_px']:
            node.set('transform', _transform(row))
    index.root.set(SYSTEM_RECEIPT, json.dumps(receipt, sort_keys=True, separators=(',', ':')))
    result = ET.tostring(index.root, encoding='utf-8', xml_declaration=True)
    validate_generic_compact_systems(_index(result, index.raster_size), source, engraving)
    return result
