"""Portable joins from explicit occurrences to actual glyph and text carriers."""
from collections import Counter
from fractions import Fraction

from .contract import require
from score_data_generator.notation.occurrences import native_attributes, required_glyphs
from score_data_generator.notation.registry import control_spec


def _glyph_objects(actual, fragment):
    """Join current class-coded primitives to their fragment's glyph inventory.

    General visual objects carry ontology classes; some specialized objects also
    carry a codepoint. Neither a fragment claim nor an optional codepoint alone
    is authority. Require the same inventory and reject contradictory or
    ambiguous class/code joins without adding fields to persisted payloads.
    """
    from score_data_generator.contracts.visual_ontology import GLYPHS
    observed = fragment.get('observed_glyphs')
    require(type(observed) is list and all(cp in GLYPHS for cp in observed),
        'OCCURRENCE_GLYPH_FRAGMENT_JOIN')
    by_class = {}
    for cp in observed:
        by_class.setdefault(GLYPHS[cp], set()).add(cp)
    glyph_classes = set(GLYPHS.values())
    resolved = []
    for obj in actual:
        cls = obj['class_key']
        codes = by_class.get(cls, set())
        cp = obj.get('music_glyph_codepoint')
        if cp is not None:
            require(cp in codes and GLYPHS[cp] == cls, 'OCCURRENCE_GLYPH_CLASS')
        elif cls in glyph_classes:
            require(len(codes) == 1, 'OCCURRENCE_GLYPH_CLASS')
            cp = next(iter(codes))
        if cp is not None:
            require(obj.get('ontology_id') == 'omr.visual.v1/' + cls,
                'OCCURRENCE_GLYPH_CLASS')
        resolved.append({**obj, **({'music_glyph_codepoint': cp} if cp is not None else {})})
    require(Counter(o['music_glyph_codepoint'] for o in resolved if o.get('music_glyph_codepoint'))
        == Counter(observed), 'OCCURRENCE_GLYPH_FRAGMENT_JOIN')
    return resolved


def validate_links(source, visual, alignment):
    if not {'occurrence_plan','symbol_plan'} & set(source.get('musical_notation') or {}):
        return
    from score_data_generator.contracts.visual_ontology import GLYPHS
    controls = {c['control_id']: c for c in source['notation_controls'] if c.get('occurrence')}
    objects = {o['source_shape_number']: o for o in visual['objects']}
    links = {link['visual_id']: link for link in alignment['links']}
    events = {event['event_id']: event for event in source['events']}
    from score_data_generator.notation.score_display import staff_numbers, voice_bindings
    display_numbers, layers = staff_numbers(source), voice_bindings(source)
    _grace_links(source, visual, alignment)
    _priority_links(source, visual)
    for row in visual['relations']:
        if row['relation_id'] not in controls:
            continue
        control = controls[row['relation_id']]
        identity = control['control_id']
        spec = control_spec(control['kind'], control['value'])
        first = events[control['event_ids'][0]]
        selected = control['occurrence']
        for fragment in row['fragments']:
            require(fragment.get('occurrence_attributes') == native_attributes(control), 'OCCURRENCE_ACTUAL_FORM')
            anchors = fragment.get('occurrence_anchor_attributes')
            require(type(anchors) is dict, 'OCCURRENCE_ACTUAL_ANCHOR_REQUIRED')
            if control['kind'] == 'editorial':
                require(fragment.get('occurrence_members') == control['note_ids'], 'OCCURRENCE_EDITORIAL_LEAF_OWNER')
            elif control['kind'] == 'articulation':
                require(fragment.get('occurrence_members') == (control['note_ids'] or control['event_ids']),
                    'OCCURRENCE_ARTICULATION_LEAF_OWNER')
            elif control['kind'].startswith('tremolo_'):
                require(fragment.get('occurrence_members') == control['event_ids'], 'OCCURRENCE_TREMOLO_MEMBERS')
            else:
                layer = str(layers[control['voice_id']]['layer_number'])
                # Rehearsal marks are staff-attached; historical native echo
                # omitted layer. Their exact start-event below still binds
                # the voice. A present, contradictory layer never passes.
                require(anchors.get('staff') == str(display_numbers[control['staff_id']])
                    and anchors.get('layer') in ({None, layer} if control['kind'] == 'rehearsal' else {layer}),
                    'OCCURRENCE_NATIVE_OWNER')
                if selected['attachment'] == 'boundary':
                    position = (first['measure_index'], Fraction(**_ratio(first['onset'])))
                    active = max((s for s in source['state_timeline'] if s['staff_id'] == control['staff_id']
                        and (s['measure_index'], Fraction(**_ratio(s['onset']))) <= position),
                        key=lambda s: (s['measure_index'], Fraction(**_ratio(s['onset']))))
                    expected = 1 + (Fraction(**_ratio(first['onset'])) + Fraction(**_ratio(first['duration']))) * active['meter_unit']
                    require(anchors.get('corresp') == '#' + first['event_id'] and anchors.get('startid') is None
                        and type(anchors.get('tstamp')) is str and Fraction(anchors['tstamp']) == expected,
                        'OCCURRENCE_BOUNDARY_FRACTION')
                else:
                    ids = control['note_ids'] or control['event_ids']
                    require(anchors.get('startid') == '#' + ids[0], 'OCCURRENCE_NATIVE_START')
                    if control['kind'] == 'arpeggio':
                        require(anchors.get('plist') == ' '.join('#' + n for n in control['note_ids']),
                            'OCCURRENCE_ARPEGGIO_ALL_LEAVES')
                    elif len(control['event_ids']) == 2:
                        require(anchors.get('endid') == '#' + ids[-1], 'OCCURRENCE_NATIVE_END')
            numbers = fragment['shape_numbers']
            require(len(numbers) == len(set(numbers)), 'OCCURRENCE_DUPLICATE_PRIMITIVE')
            actual = [objects[n] for n in numbers if n in objects]
            text = [r for r in visual.get('text_regions', ()) if r.get('source_svg_id') == identity
                and r.get('system_id') == fragment['system_id']]
            text_numbers = [n for r in text for n in r['source_shape_numbers']]
            require(set(numbers) == {o['source_shape_number'] for o in actual} | set(text_numbers),
                'OCCURRENCE_ACTUAL_INK_MEMBERSHIP')
            actual = _glyph_objects(actual, fragment)
            glyphs = [o['music_glyph_codepoint'] for o in actual if o.get('music_glyph_codepoint')]
            wanted = required_glyphs(control)
            if spec.geometry_role == 'repeated_glyph':
                require(bool(wanted) and glyphs.count(wanted[0]) >= 1 and set(glyphs) == set(wanted)
                    and all(glyphs.count(cp) == wanted.count(cp) for cp in wanted[1:]), 'OCCURRENCE_ARPEGGIO_GLYPHS')
            else:
                require(Counter(glyphs) == Counter(wanted), 'OCCURRENCE_ACTUAL_GLYPH_INVENTORY')
            require(Counter(fragment.get('observed_glyphs', ())) == Counter(glyphs), 'OCCURRENCE_GLYPH_FRAGMENT_JOIN')
            if control['kind'] == 'editorial':
                _editorial_geometry(control, actual, visual['objects'])
            if control['kind'] == 'arpeggio':
                _arpeggio_geometry(control, fragment['geometry']['bbox_xyxy'], source, visual, links)
            for obj in actual:
                link = links.get(obj['visual_id'], {})
                require(identity in obj['relation_ids'] and identity in link.get('relation_ids', ())
                    and set(control['event_ids']) <= set(obj['semantic_event_ids'])
                    and set(control['event_ids']) <= set(link.get('event_ids', ()))
                    and obj.get('owner_kind') == link.get('owner_kind') == 'event_anchored_notation_control',
                    'OCCURRENCE_PRIMITIVE_SOURCE_OWNER')
                cp = obj.get('music_glyph_codepoint')
                if cp:
                    require(cp in GLYPHS and obj['class_key'] == GLYPHS[cp]
                        and obj['ontology_id'] == 'omr.visual.v1/' + GLYPHS[cp], 'OCCURRENCE_GLYPH_CLASS')
            if spec.geometry_role == 'bracket':
                require(bool(actual) and all(o['class_key'] == 'arpeggiation_bracket' for o in actual),
                    'OCCURRENCE_NONARPEGGIATION_PRIMITIVES')
            if spec.geometry_role == 'directional_gesture':
                from score_data_generator.geometry.directional_gesture import validate_portable
                validate_portable(control,actual,visual)
            expected_text = ([selected['text']] if selected['text'] else
                [' '.join(selected['modifiers'])] if selected['modifiers'] else [])
            require([r['text'].strip() for r in text] == expected_text, 'OCCURRENCE_ACTUAL_TEXT')


def _ratio(value):
    return {'numerator': value['numerator'], 'denominator': value['denominator']}


def _priority_links(source, visual):
    from score_data_generator.notation.occurrences import priority_groups
    relations = {r['relation_id']: r for r in visual['relations']}
    for group in priority_groups(source.get('notation_controls', ())):
        present = [c for c in group if c['control_id'] in relations]
        if not present:
            continue
        require(len(present) == len(group), 'OCCURRENCE_PRIORITY_COMPLETE_GROUP')
        fragments = [relations[c['control_id']]['fragments'] for c in group]
        require(all(len(rows) == 1 for rows in fragments), 'OCCURRENCE_PRIORITY_POINT_FRAGMENT')
        for i, first in enumerate(group):
            a = fragments[i][0]['geometry']['bbox_xyxy']
            for j, second in enumerate(group[i + 1:], i + 1):
                if first['occurrence']['priority'] == second['occurrence']['priority']:
                    continue
                b = fragments[j][0]['geometry']['bbox_xyxy']
                require(b[3] <= a[1] + 1e-6 if first['placement'] == 'above' else b[1] >= a[3] - 1e-6,
                    'OCCURRENCE_PRIORITY_ACTUAL_ORDER')


def _editorial_geometry(control, actual, objects):
    """Recheck real glyph envelopes against the exact target notehead.

    This verifies declared native layout, not exact-ink readability.
    """
    heads = [o for o in objects if o['class_key'].startswith('notehead_')
        and control['note_ids'][0] in o['tone_ids']]
    require(len(heads) == 1, 'OCCURRENCE_EDITORIAL_HEAD_REQUIRED')
    head = heads[0]['geometry']['bbox_xyxy']
    boxes = {o['music_glyph_codepoint']: o['geometry']['bbox_xyxy'] for o in actual if o.get('music_glyph_codepoint')}
    left, right = boxes['E26A'], boxes['E26B']
    require(left[0] < right[0] and left[2] <= right[0], 'OCCURRENCE_EDITORIAL_PAREN_ORDER')
    if control['value'] == 'notehead_parentheses':
        # Curved glyph envelopes can overlap at empty corners. The medial
        # axes must enclose the head; this is not an exact-ink collision test.
        require((left[0] + left[2]) / 2 < head[0] and head[2] < (right[0] + right[2]) / 2
            and min(left[3], head[3], right[3]) > max(left[1], head[1], right[1]),
            'OCCURRENCE_HEAD_PARENTHESES_ENCLOSURE')
    elif control['value'] == 'editorial_accidental':
        require(max(box[3] for box in boxes.values()) < head[1]
            and left[0] < (head[0] + head[2]) / 2 < right[2],
            'OCCURRENCE_EDITORIAL_ABOVE_HEAD')
    else:
        require(right[2] <= head[0]
            and min(left[3], head[3], right[3]) > max(left[1], head[1], right[1]),
            'OCCURRENCE_CAUTIONARY_BEFORE_HEAD')


def _arpeggio_geometry(control, box, source, visual, links):
    wanted = set(control['note_ids'])
    tab = source.get('tablature') or {}
    if tab.get('view_kind') == 'tablature':
        assignments = {a['note_id']: a for a in tab['assignments'] if a['note_id'] in wanted}
        fret_rows = [f for f in visual['tablature']['fret_symbols'] if f['note_id'] in wanted]
        require(set(assignments) == wanted and Counter(f['note_id'] for f in fret_rows) == Counter(wanted),
            'OCCURRENCE_ARPEGGIO_TAB_ASSIGNMENTS')
        objects = {o['visual_id']: o for o in visual['objects'] if o['class_key'] == 'tablature_fret'}
        targets = []
        for row in fret_rows:
            note = row['note_id']
            assignment = assignments[note]
            carrier = objects.get(row['visual_id'])
            link = links.get(row['visual_id'], {})
            require(carrier is not None and carrier.get('ontology_id') == 'omr.visual.v1/tablature_fret'
                and note in carrier['tone_ids'] and link.get('note_ids') == carrier['tone_ids']
                and assignment['event_id'] in control['event_ids'] and assignment['event_id'] in link.get('event_ids', ())
                and link.get('event_ids') == carrier['semantic_event_ids']
                and all(row.get(key) == value for key, value in assignment.items())
                and row.get('actual_text') == str(assignment['fret'])
                and row.get('course_number') == assignment['string_number']
                and row.get('source_shape_numbers') == carrier.get('source_shape_numbers'),
                'OCCURRENCE_ARPEGGIO_TAB_CARRIER')
            targets.append(carrier)
        require(len({o['visual_id'] for o in targets}) == len(wanted), 'OCCURRENCE_ARPEGGIO_ACTUAL_LEAVES')
    else:
        targets = [o for o in visual['objects'] if o['class_key'].startswith('notehead_')
            and wanted.intersection(o['tone_ids'])]
        require({n for o in targets for n in o['tone_ids'] if n in wanted} == wanted
            and len(targets) == len(wanted), 'OCCURRENCE_ARPEGGIO_ACTUAL_LEAVES')
    for carrier in targets:
        target = carrier['geometry']['bbox_xyxy']
        require(box[1] < target[3] and box[3] > target[1]
            and box[2] < (target[0] + target[2]) / 2, 'OCCURRENCE_ARPEGGIO_TARGET_EXTENT')


def _grace_links(source, visual, alignment):
    from score_data_generator.notation.occurrence_grace import validate_source
    from .grouped_graph import _paired_rows, _fragments
    declared = source['musical_notation'].get('occurrence_plan')
    values = validate_source(source, declared) if declared is not None else []
    if source['musical_notation'].get('symbol_plan') is not None:
        from score_data_generator.notation.context_symbols import validate_source as validate_symbols
        values = [*values, *validate_symbols(source)['graces']]
    groups = {g['group_id']: g for g in values}
    wanted = {i for i, g in groups.items() if g['anchor_event_id'] in alignment['event_ids']}
    filtered = lambda doc: {**doc, 'relations': [r for r in doc['relations'] if r['relation_id'] in groups]}
    rows = _paired_rows(filtered(visual), filtered(alignment), 'relations', 'relation_id', wanted)
    all_ids = set()
    for identity, row in rows.items():
        group = groups[identity]
        note_ids = [n['note_id'] for n in group['notes']]
        require(row.get('notation_feature_key') == 'grace:' + group['placement']
            and row.get('event_ids') == [group['anchor_event_id']] and row.get('note_ids') == note_ids
            and row.get('performance_policy') == 'NOT_COMPUTED_PERFORMANCE'
            and row.get('value') == ('slashed' if group['slashed'] else 'unslashed'), 'OCCURRENCE_GRACE_RELATION')
        _fragments(row, visual, all_ids)
        require(len(row['fragments']) == 1, 'OCCURRENCE_GRACE_FRAGMENT')
        f = row['fragments'][0]
        require(f.get('grace_members') == note_ids and f.get('grace_attachment') == {
            'attach': 'pre' if group['placement'] == 'after' else 'post',
            'grace': 'unacc' if group['slashed'] else 'acc',
            'type': 'explicit-grace-' + group['placement'], 'corresp': '#' + group['anchor_event_id']},
            'OCCURRENCE_GRACE_ACTUAL_ATTACHMENT')
        heads = [o for o in visual['objects'] if o['class_key'].startswith('notehead_')
            and set(o['tone_ids']) & set(note_ids)]
        require(len(heads) == len(note_ids) and {n for o in heads for n in o['tone_ids']} == set(note_ids)
            and all(o['source_shape_number'] in f['shape_numbers'] for o in heads), 'OCCURRENCE_GRACE_ACTUAL_HEADS')
        by_note = {o['tone_ids'][0]: o for o in heads}
        x = [sum(by_note[n]['geometry']['bbox_xyxy'][::2]) / 2 for n in note_ids]
        require(all(a < b for a, b in zip(x, x[1:])), 'OCCURRENCE_GRACE_ACTUAL_ORDER')
