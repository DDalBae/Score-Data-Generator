"""Portable source, printed pitch and final staff joins for piano display plans."""
from math import dist, isfinite
from fractions import Fraction
from xml.etree import ElementTree as ET

from .contract import canonical_digest, require
from .grouped_graph import _ratio

POLICY = 'piano-register-notation-v1'
NS = 'http://www.music-encoding.org/ns/mei'
XML_ID = '{http://www.w3.org/XML/1998/namespace}id'


def music_source(source):
    """Only the selected exact inverse may enter historical music validators."""
    if type(source) is dict and 'piano_display_plan' in source:
        from score_data_generator.notation.piano_display import origin_source
        from .validation_session import source_validation_result
        # Many independent owners ask for the same inverse. Key by every
        # current input byte, never by the digest claimed in a display plan.
        return source_validation_result("keyboard_display_inverse",
            "staff_routes_clefs_octaves", source, origin_source)
    require('piano_display' not in source.get('composition', {}).get('resolved_presentation', {}),
        'PIANO_DISPLAY_MISSING_PLAN')
    return source


def _position(row):
    return row['measure_index'], _ratio(row['onset'])


def _active(source, staff, position):
    rows = [r for r in source['state_timeline'] if r['staff_id'] == staff and _position(r) <= position]
    require(bool(rows), 'PIANO_DISPLAY_STATE_REQUIRED')
    return max(rows, key=_position)


def _displacement(source, event):
    events = {e['event_id']: e for e in source['events']}
    return sum(int(r['value']) for r in source['relations'] if r['kind'] == 'ottava'
        and r['staff_id'] == event['display_staff_id']
        and _position(events[r['event_ids'][0]]) <= _position(event) <= _position(events[r['event_ids'][-1]]))


def _midi(pitch):
    require(type(pitch) is dict and set(pitch) == {'step', 'octave', 'alter'}
        and pitch['step'] in tuple('cdefgab') and type(pitch['octave']) is int
        and type(pitch['alter']) is int, 'PIANO_DISPLAY_WRITTEN_PITCH')
    return 12 * (pitch['octave'] + 1) + (0, 2, 4, 5, 7, 9, 11)['cdefgab'.index(pitch['step'])] + pitch['alter']


def _expected_step(pitch, state):
    require((state['clef_shape'], state['clef_line']) in {('G', 2), ('F', 4)},
        'PIANO_DISPLAY_CLEF_DOMAIN')
    center = {'G': 32, 'F': 24}[state['clef_shape']] + 4 - 2 * (state['clef_line'] - 1)
    return pitch['octave'] * 7 + 'cdefgab'.index(pitch['step']) - center


def _register_domains(source, staff, surfaces):
    """Replay the finite tube from original ranges and the new display shift."""
    from score_data_generator.notation.ossia import printed_windows
    auxiliary_ids = {s['display_staff_id'] for row in printed_windows(source) for s in row['staves']}
    parts = {p['part_id']: p for p in source['parts']}
    registers = {v['voice_id']: parts[v['part_id']]['declared_range'] for v in source['voices']}
    measures = {m['number']: m['measure_id'] for m in source['measures']}
    shifts = {event_id: span['octaves'] for span in source['piano_display_plan']['ottava_spans']
        for event_id in span['event_ids']}
    expected = []
    for surface in surfaces:
        if surface.display_staff_id in auxiliary_ids:
            # Alternatives have independent pitch/surface checks in ossia_geometry.
            # Their surfaces are not receipts for performed body register ranges.
            continue
        local = [e for e in source['events'] if e['display_staff_id'] == surface.display_staff_id
            and measures[e['measure_index']] in surface.source_measure_ids]
        if not local:
            local = [e for e in source['events'] if e['semantic_staff_id'] == surface.display_staff_id
                and measures[e['measure_index']] in surface.source_measure_ids]
        ranges = []
        for event in local:
            state = _active(source, surface.display_staff_id, _position(event))
            bounds = registers[event['voice_id']]; shift = shifts.get(event['event_id'], 0)
            low, high = bounds['written_min'] - 12 * shift, bounds['written_max'] - 12 * shift
            steps = [_expected_step({'step': step, 'octave': octave}, state)
                for octave in range(10) for step, offset in zip('cdefgab', (0, 2, 4, 5, 7, 9, 11))
                for alter in range(-2, 3) if low <= 12 * (octave + 1) + offset + alter <= high]
            require(bool(steps), 'PIANO_DISPLAY_REGISTER_SPELLINGS')
            row = {'voice_id': event['voice_id'], 'clef_shape': state['clef_shape'],
                'clef_line': state['clef_line'], 'minimum_staff_step': min(steps),
                'maximum_staff_step': max(steps), 'display_octaves': shift}
            if row not in ranges:
                ranges.append(row)
        require(bool(ranges), 'PIANO_DISPLAY_REGISTER_CONTEXT')
        spaces = max(3., max(max(abs(r['minimum_staff_step']), abs(r['maximum_staff_step'])) for r in ranges) / 2 + 1)
        radius = spaces * min(value for _, value in surface.local_spacing_px)
        require(spaces <= 32 and abs(surface.valid_normal_distance_px - radius) <= 1e-7,
            'PIANO_DISPLAY_REGISTER_TUBE')
        expected.append({'surface_id': surface.surface_id, 'max_staff_spaces': spaces,
            'radius_px': radius, 'margin_staff_spaces': 1.,
            'basis': 'planned_original_chromatic_bounds_display_ottava_and_effective_clefs',
            'voice_clef_step_bounds': ranges})
    require(staff.get('register_domains') == expected, 'PIANO_DISPLAY_REGISTER_RECEIPT')
    for event in source['events']:
        bounds = registers[event['voice_id']]; shift = shifts.get(event['event_id'], 0)
        for note in event['notes']:
            require(bounds['written_min'] <= _midi(note['written_pitch']) + 12 * shift <= bounds['written_max']
                and bounds['sounding_min'] <= note['sounding_midi'] <= bounds['sounding_max'],
                'PIANO_DISPLAY_ORIGINAL_REGISTER')


def _preserved_music(source, origin):
    """Literal arithmetic independently checks the inverse's musical meaning."""
    for key in ('seed', 'family', 'split', 'parts', 'voices', 'staves', 'measures',
            'piano_hand_plan', 'fingering_plan'):
        require(source.get(key) == origin.get(key), 'PIANO_DISPLAY_MUSIC_OR_ANNOTATION_CHANGED')
    require(source['composition']['music_content_key'] == origin['composition']['music_content_key']
        and source['composition']['resolved_music'] == origin['composition']['resolved_music'],
        'PIANO_DISPLAY_MUSIC_IDENTITY_CHANGED')
    require([e['event_id'] for e in source['events']] == [e['event_id'] for e in origin['events']],
        'PIANO_DISPLAY_EVENT_MEMBERSHIP')
    for actual, before in zip(source['events'], origin['events'], strict=True):
        require(all(actual.get(k) == before.get(k) for k in ('event_id', 'voice_id', 'semantic_staff_id',
            'measure_index', 'onset', 'duration', 'notated_duration', 'kind', 'beam_group_id', 'tuplet_group_id'))
            and [n['note_id'] for n in actual['notes']] == [n['note_id'] for n in before['notes']],
            'PIANO_DISPLAY_EVENT_MUSIC_CHANGED')
        shift = _displacement(source, actual)
        state = _active(source, actual['semantic_staff_id'], _position(actual))
        for note, original in zip(actual['notes'], before['notes'], strict=True):
            pitch, old = note['written_pitch'], original['written_pitch']
            require(note['sounding_midi'] == original['sounding_midi']
                and (pitch['step'], pitch['alter']) == (old['step'], old['alter'])
                and _midi(pitch) + 12 * shift + state['transposition_semitones'] == note['sounding_midi'],
                'PIANO_DISPLAY_SOUNDING_SPELLING_RECOVERY')
    for staff in source['staves']:
        identity = staff['staff_id']
        positions = {_position(r) for r in (*source['state_timeline'], *origin['state_timeline'])
            if r['staff_id'] == identity}
        for position in positions:
            actual, before = _active(source, identity, position), _active(origin, identity, position)
            ignored = {'state_id', 'measure_index', 'onset', 'clef_shape', 'clef_line'}
            require({k: v for k, v in actual.items() if k not in ignored}
                == {k: v for k, v in before.items() if k not in ignored},
                'PIANO_DISPLAY_NON_CLEF_STATE_CHANGED')


def validate_source(source):
    if 'piano_display_plan' not in source:
        return None
    from score_data_generator.notation.piano_display import normalize
    origin = music_source(source)
    plan = source['piano_display_plan']; selection = plan['selection']
    require(plan['policy_id'] == POLICY and selection == normalize(selection)
        and source['composition']['resolved_presentation'].get('piano_display') == selection,
        'PIANO_DISPLAY_SOURCE_SELECTION')
    identity = 'composition-' + canonical_digest({'policy_id': 'piano-display-source-v1',
        'origin_score_id': origin['score_id'], 'selection': selection})[:24]
    require(source['score_id'] == source['document_id'] == identity
        and plan['origin_score_id'] == origin['score_id']
        and plan['origin_document_id'] == origin['document_id']
        and plan['origin_semantic_sha256'] == canonical_digest(origin)
        and plan['origin_music_content_key'] == origin['composition']['music_content_key'],
        'PIANO_DISPLAY_SOURCE_IDENTITY')
    _preserved_music(source, origin)
    if source['family'] == 'piano_vocal':
        # Program staff numbers refer only to the two keyboard staves. Check
        # the untouched singer independently, including the printed spelling.
        singer, = [part['part_id'] for part in source['parts'] if part['family'] == 'vocal']
        staff, = [s['staff_id'] for s in source['staves'] if s['part_id'] == singer]
        other = {e['event_id'] for e in origin['events'] if e['semantic_staff_id'] == staff}
        def outside(row):
            return ([e for e in row['events'] if e['event_id'] in other or e['display_staff_id'] == staff],
                    [q for q in row['state_timeline'] if q['staff_id'] == staff],
                    [q for q in row['relations'] if q.get('staff_id') == staff or other.intersection(q['event_ids'])])
        require(outside(source) == outside(origin), 'PIANO_DISPLAY_VOCAL_STAFF_CHANGED')
    return plan


def validate_requested(source, selected, request):
    require(('piano_display_plan' in source) == (request is not None)
        and ('piano_display_plan' in selected) == (request is not None), 'PIANO_DISPLAY_REQUEST_SELECTION')
    if request is None:
        return None
    from score_data_generator.notation.piano_display import normalize
    require(request == normalize(request), 'PIANO_DISPLAY_REQUEST_CANONICAL')
    plan = validate_source(source)
    require(plan['selection'] == request and selected['piano_display_plan'] == plan,
        'PIANO_DISPLAY_REQUEST_BINDING')
    if selected is not source:
        validate_source(selected)
    return plan


def _clef_anchor_times(source, carriers, by_id, parents):
    """Read the actual metrical stream in each carrier's source voice and bar."""
    tag = lambda name: '{' + NS + '}' + name
    def ancestor(node, name):
        while node in parents:
            node = parents[node]
            if node.tag == tag(name):
                return node
        return None
    anchor_id = lambda event: event['notes'][0]['note_id'] if event['kind'] == 'note' else event['event_id']
    events = {e['event_id']: e for e in source['events']}
    bars = {m['number']: m for m in source['measures']}
    targets = {}
    for _, carrier in carriers:
        event = events[carrier['event_id']]; node = by_id[anchor_id(event)]
        measure, layer = ancestor(node, 'measure'), ancestor(node, 'layer')
        require(measure is not None and measure.get('n') == str(event['measure_index'])
            and measure.get(XML_ID) == bars[event['measure_index']]['measure_id']
            and layer is not None, 'PIANO_DISPLAY_MEI_ANCHOR_MEASURE')
        key = event['measure_index'], event['voice_id']
        require(key not in targets or targets[key] is layer, 'PIANO_DISPLAY_MEI_ANCHOR_LAYER')
        targets[key] = layer
    event_tags = {tag(name) for name in ('note', 'chord', 'rest', 'mRest', 'space', 'mSpace', 'mRpt', 'mRpt2')}
    paired = {e: c for c in source.get('notation_controls', []) if c['kind'] == 'tremolo_pair'
        for e in c['event_ids']}
    for (number, voice), layer in targets.items():
        expected = sorted((e for e in source['events'] if e['measure_index'] == number and e['voice_id'] == voice),
            key=lambda e: (_ratio(e['onset']), e['event_id']))
        actual = [node for node in layer.iter() if node.tag in event_tags
            and ancestor(node, 'chord') is None and ancestor(node, 'graceGrp') is None]
        require([node.get(XML_ID) for node in actual] == [anchor_id(e) for e in expected],
            'PIANO_DISPLAY_MEI_ANCHOR_EVENT_ORDER')
        cursor = Fraction(0)
        for event, node in zip(expected, actual, strict=True):
            require(node.tag == tag('mRest' if event['kind'] == 'mrest' else event['kind'])
                and ancestor(node, 'layer') is layer, 'PIANO_DISPLAY_MEI_ANCHOR_EVENT_KIND')
            require(_ratio(event['onset']) == cursor, 'PIANO_DISPLAY_MEI_ANCHOR_ONSET')
            if event['kind'] == 'mrest':
                require(node.get('dur') is None and node.get('dots') is None,
                    'PIANO_DISPLAY_MEI_ANCHOR_DURATION')
                duration = _ratio(bars[number]['duration'])
            else:
                display = event['notated_duration']; pair = paired.get(event['event_id'])
                base = display['base'] // 2 if pair is not None else display['base']
                require(node.get('dur') == str(base) and node.get('dots', '0') == str(display['dots']),
                    'PIANO_DISPLAY_MEI_ANCHOR_DURATION')
                duration = sum((Fraction(1, base * 2**n) for n in range(display['dots'] + 1)), Fraction(0))
                container = parents[node]
                while container is not layer:
                    if container.tag == tag('tuplet'):
                        numerator, denominator = container.get('num', ''), container.get('numbase', '')
                        require(numerator.isdigit() and denominator.isdigit() and int(numerator) > 0
                            and int(denominator) > 0, 'PIANO_DISPLAY_MEI_ANCHOR_TUPLET')
                        duration *= Fraction(int(denominator), int(numerator))
                    container = parents[container]
                if pair is not None:
                    tremolo = ancestor(node, 'bTrem')
                    require(tremolo is not None and tremolo.get(XML_ID) == pair['control_id'],
                        'PIANO_DISPLAY_MEI_ANCHOR_TREMOLO')
                    duration /= 2
            require(duration == _ratio(event['duration']), 'PIANO_DISPLAY_MEI_ANCHOR_DURATION')
            require([leaf.get(XML_ID) for leaf in node.iter(tag('note'))]
                == [leaf['note_id'] for leaf in event['notes']], 'PIANO_DISPLAY_MEI_ANCHOR_NOTE_MEMBERSHIP')
            cursor += duration


def _display_xml(mei_bytes):
    require(type(mei_bytes) is bytes and 0 < len(mei_bytes) <= 32 * 1024**2
        and b'<!DOCTYPE' not in mei_bytes.upper() and b'<!ENTITY' not in mei_bytes.upper()
        and b'\0' not in mei_bytes, 'PIANO_DISPLAY_MEI_BYTES')
    try:
        root = ET.fromstring(mei_bytes)
    except ET.ParseError as exc:
        raise ValueError('DATASET_PIANO_DISPLAY_MEI_XML') from exc
    nodes = list(root.iter()); ids = [r.get(XML_ID) for r in nodes if r.get(XML_ID)]
    require(len(ids) == len(set(ids)), 'PIANO_DISPLAY_MEI_IDS')
    by_id = {r.get(XML_ID): r for r in nodes if r.get(XML_ID)}
    parents = {child: parent for parent in nodes for child in parent}
    return root, by_id, parents


def validate_inner_rests(source, mei_bytes):
    """Recover staff, layer and locator independently from the parent voices."""
    from score_data_generator.notation.phrase_texture import has_inner_staff_pair
    if not has_inner_staff_pair((source.get('polyphony') or {}).get('policy')):
        return
    _, index, parents = _display_xml(mei_bytes)
    voices = {v['voice_id']: v for v in source['voices'] if v['role'] in ('bass', 'support')}
    surfaces = {s['staff_id']: s for s in source['staves']}
    require(len(voices) == 2 and {v['role'] for v in voices.values()} == {'bass', 'support'}
            and len({v['semantic_staff_id'] for v in voices.values()}) == 1, 'PIANO_REST_PAIR')
    for event in source['events']:
        voice = voices.get(event['voice_id'])
        if (voice is None or event['kind'] != 'rest'
                or event['display_staff_id'] != voice['semantic_staff_id']):
            continue
        surface = surfaces[voice['semantic_staff_id']]
        up = voice['role'] == 'support'
        rest = index.get(event['event_id'])
        require(rest is not None and rest.tag == f'{{{NS}}}rest'
                and voice['stem_direction'] == ('up' if up else 'down')
                and rest.get('loc') == str(2 * (surface['line_count'] - 1) if up else 0)
                and not any(k in rest.attrib for k in ('ploc', 'oloc', 'staff', 'stem.dir')),
                'PIANO_REST_LINE')
        layer = parents.get(rest)
        while layer is not None and layer.tag != f'{{{NS}}}layer':
            layer = parents.get(layer)
        staff = parents.get(layer)
        measure = parents.get(staff)
        require(layer is not None and layer.get('n') == str(voice['number'])
                and measure is not None and measure.tag == f'{{{NS}}}measure'
                and measure.get('n') == str(event['measure_index'])
                and staff is not None and staff.tag == f'{{{NS}}}staff'
                and staff.get('n') == str(surface['number']), 'PIANO_REST_OWNER')


def validate_mei(source, mei_bytes, engraving):
    """Recover printed spelling and sound without a native provider or Score."""
    root, by_id, parents = _display_xml(mei_bytes)
    tag = lambda name: '{' + NS + '}' + name
    staves = {s['staff_id']: s['number'] for s in source['staves']}
    events = {e['event_id']: e for e in source['events']}
    note_rows = [(e, n) for e in source['events'] for n in e['notes']]
    note_rows += [(events[g['anchor_event_id']], n) for g in source.get('grace_groups', ()) for n in g['notes']]
    # A head may stand for a run of tied leaves. Prove each interval,
    # duration, owner list and boundary tie before projecting its identity.
    from .sustain_carriers import validate_mei as validate_holds
    from score_data_generator.notation.sustain_carriers import carrier_maps
    holds = validate_holds(source, engraving, mei_bytes)
    emap, nmap = carrier_maps(holds) if holds else ({}, {})
    def printed(tone):
        return nmap[tone]['carrier_id'] if tone in nmap else tone
    expected = {printed(n['note_id']) for _, n in note_rows}
    auxiliary_clefs = set()
    if source.get('ossia_plan') is not None:
        from .ossia_geometry import validate_mei as validate_ossia_mei, auxiliary_state_nodes
        from score_data_generator.notation.ossia import printed_windows
        # Auxiliary pitches use their own original state, never body ottava.
        # Their complete time/owner/spelling is checked by the independent owner.
        validate_ossia_mei(source, mei_bytes)
        expected.update(n['note_id'] for row in printed_windows(source)
            for event in row['alternative']['events'] for n in event['notes'])
        auxiliary_clefs = {n.get(XML_ID) for n in auxiliary_state_nodes(source, root)[2]}
    require({n.get(XML_ID) for n in root.iter(tag('note'))} == expected, 'PIANO_DISPLAY_MEI_NOTE_MEMBERSHIP')
    accidentals = {-2: 'ff', -1: 'f', 0: 'n', 1: 's', 2: 'ss'}
    for event, note in note_rows:
        node = by_id[printed(note['note_id'])]; pitch = note['written_pitch']; shift = _displacement(source, event)
        gestural = node.get('accid.ges')
        if gestural is None:
            children = list(node.iter(tag('accid')))
            require(len(children) == 1, 'PIANO_DISPLAY_MEI_ACCIDENTAL')
            gestural = children[0].get('accid.ges')
        require(node.get('pname') == pitch['step'] and node.get('oct') == str(pitch['octave'])
            and gestural == accidentals[pitch['alter']]
            and node.get('oct.ges') == (str(pitch['octave'] + shift) if shift else None),
            'PIANO_DISPLAY_MEI_PITCH_RECOVERY')
        carrier = node
        while carrier.get('staff') is None and carrier.tag != tag('staff') and carrier in parents:
            carrier = parents[carrier]
        actual_staff = carrier.get('n') if carrier.tag == tag('staff') else carrier.get('staff')
        require(actual_staff == str(staves[event['display_staff_id']]), 'PIANO_DISPLAY_MEI_STAFF')
    ottavas = [r for r in source['relations'] if r['kind'] == 'ottava']
    require({r.get(XML_ID) for r in root.iter(tag('octave'))} == {r['relation_id'] for r in ottavas},
        'PIANO_DISPLAY_MEI_OTTAVA_MEMBERSHIP')
    for relation in ottavas:
        node = by_id[relation['relation_id']]
        endpoints = relation['note_ids'] or relation['event_ids']
        require(all(identity in by_id for identity in endpoints)
            and node.get('staff') == str(staves[relation['staff_id']])
            and node.get('dis') == '8' and node.get('dis.place') == ('above' if relation['value'] == '1' else 'below')
            and node.get('startid') == '#' + endpoints[0] and node.get('endid') == '#' + endpoints[-1],
            'PIANO_DISPLAY_MEI_OTTAVA_SCOPE')
    from score_data_generator.notation.piano_display import clef_layer_carriers
    middle = []
    for state in source['state_timeline']:
        prior = [s for s in source['state_timeline'] if s['staff_id'] == state['staff_id']
            and _position(s) < _position(state)]
        if _ratio(state['onset']) and prior:
            before = max(prior, key=_position)
            if (before['clef_shape'], before['clef_line']) != (state['clef_shape'], state['clef_line']):
                middle.append(state)
    carriers = [(state, row) for state in middle for row in clef_layer_carriers(source, state)]
    required = {row['mei_id'] for _, row in carriers}
    require({n.get(XML_ID) for n in root.iter(tag('clef'))} == required | auxiliary_clefs,
        'PIANO_DISPLAY_MEI_MIDBAR_MEMBERSHIP')
    for state, row in carriers:
        node = by_id[row['mei_id']]; event = events[row['event_id']]
        eid = event['event_id']
        owner = by_id[printed(event['notes'][0]['note_id']) if event['kind'] == 'note' else
                      emap[eid]['carrier_id'] if eid in emap else eid]
        expected_attrs = {XML_ID: row['mei_id'], 'shape': state['clef_shape'], 'line': str(state['clef_line'])}
        if not row['visible']:
            expected_attrs.update(visible='false', corresp='#' + state['state_id'] + '_staff_clef')
        require(node.attrib == expected_attrs
            and parents[node] is parents[owner], 'PIANO_DISPLAY_MEI_MIDBAR_OWNER')
        ancestor = node
        while ancestor.tag != tag('layer') and ancestor in parents:
            ancestor = parents[ancestor]
        voice = next(v for v in source['voices'] if v['voice_id'] == event['voice_id'])
        require(ancestor.tag == tag('layer') and ancestor.get('n') == str(voice['number'])
            and parents[ancestor].tag == tag('staff')
            and parents[ancestor].get('n') == str(staves[state['staff_id']]),
            'PIANO_DISPLAY_MEI_MIDBAR_STAFF')
        siblings = list(parents[node]); left, right = siblings.index(node), siblings.index(owner)
        require(left < right and all(r.tag == tag('graceGrp') for r in siblings[left + 1:right]),
            'PIANO_DISPLAY_MEI_MIDBAR_TIME')
    _clef_anchor_times(source, carriers, by_id, parents)
    return {'printed_note_leaves': len(expected), 'ottavas': len(ottavas), 'midbar_clefs': len(middle)}


def validate_clean(source, engraving, visual, alignment, staff):
    """Measure all local displayed heads against their actual physical staff."""
    from score_data_generator.geometry.staff import StaffSurface, staff_coordinate
    require(engraving.get('semantic_sha256') == canonical_digest(source)
        and engraving.get('page_layout', {}).get('piano_display') == source['piano_display_plan']['selection']
        and engraving.get('state_display') == {'policy_id': 'changed-axes-state-display-v1'},
        'PIANO_DISPLAY_ENGRAVING_BINDING')
    measures = {n for s in engraving['systems'] if s['page_number'] == visual['page_no'] for n in s['measure_numbers']}
    events = {e['event_id']: e for e in source['events']}
    notes = {n['note_id']: (e, n) for e in source['events'] for n in e['notes'] if e['measure_index'] in measures}
    notes.update({n['note_id']: (events[g['anchor_event_id']], n) for g in source.get('grace_groups', ())
        for n in g['notes'] if events[g['anchor_event_id']]['measure_index'] in measures})
    objects = {o['visual_id']: o for o in visual['objects']}
    from .sustain_carriers import validate_links
    from score_data_generator.notation.sustain_carriers import carrier_maps
    holds = validate_links(source, engraving, visual, alignment)
    emap, nmap = carrier_maps(holds) if holds else ({}, {})
    rows = staff['notehead_staff_alignment']
    require(len(rows) == len(notes) and {r['tone_id'] for r in rows} == set(notes)
        and visual['coordinate_space'] == 'CLEAN_PX' and staff['coordinate_space'] == 'RASTER_PIXEL',
        'PIANO_DISPLAY_ACTUAL_HEADS')
    surfaces = [StaffSurface(**s) for s in staff['surfaces']]
    _register_domains(source, staff, surfaces)
    for row in rows:
        event, note = notes[row['tone_id']]; obj = objects.get(row['visual_id'])
        nid, eid = note['note_id'], event['event_id']
        tone_ids = nmap[nid]['note_ids'] if nid in nmap else [nid]
        event_ids = emap[eid]['event_ids'] if eid in emap else [eid]
        require(obj is not None and obj['class_key'].startswith('notehead_')
            and obj['tone_ids'] == tone_ids and obj['semantic_event_ids'] == event_ids
            and row['event_id'] == event['event_id']
            and all(row.get(k) == obj.get(k) == event[k] for k in ('voice_id', 'semantic_staff_id', 'display_staff_id')),
            'PIANO_DISPLAY_ACTUAL_HEAD_OWNER')
        box = obj['geometry']['bbox_xyxy']; center = [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]
        require(all(isfinite(n) for n in center) and dist(center, row['center_px']) <= 1e-6,
            'PIANO_DISPLAY_ACTUAL_HEAD_CENTER')
        physical = [s for s in surfaces if s.display_staff_id == event['display_staff_id']
            and s.system_id == row['system_id'] and row['measure_id'] in s.source_measure_ids]
        require(len(physical) == 1 and physical[0].line_count == 5, 'PIANO_DISPLAY_PHYSICAL_STAFF')
        coordinate = staff_coordinate(physical[0], center, stationary_endpoints_only=True)
        require(coordinate['status'] == 'VALID', 'PIANO_DISPLAY_STAFF_COORDINATE')
        state = _active(source, event['display_staff_id'], _position(event)); pitch = note['written_pitch']
        expected_step = _expected_step(pitch, state)
        observed = coordinate['continuous_staff_step_above_center']; error = abs(observed - expected_step) / 2
        require(error <= .15, 'PIANO_DISPLAY_ACTUAL_PITCH_GEOMETRY')
        receipt = row['pitch_geometry']; context = receipt['notation_context']
        require(receipt['written_pitch'] == pitch and receipt['expected_staff_step'] == expected_step
            and abs(receipt['observed_staff_step'] - observed) <= 1e-7
            and abs(receipt['error_staff_spaces'] - error) <= 1e-7
            and receipt['tolerance_staff_spaces'] == .15
            and context['display_staff_id'] == event['display_staff_id']
            and context['clef_shape'] == state['clef_shape'] and context['clef_line'] == state['clef_line']
            and all(context[key] == state[key] for key in ('key_fifths', 'meter_count', 'meter_unit'))
            and all(context[key] == _active(source, event['semantic_staff_id'], _position(event))[key]
                for key in ('transposition_semitones', 'transposition_diatonic'))
            and context['ottava_octaves'] == _displacement(source, event)
            and context['written_pitch_is_display_pitch'] is True, 'PIANO_DISPLAY_ACTUAL_PITCH_RECEIPT')
    from .musical_notation import notation_row_matches
    for relation in (r for r in source['relations'] if r['kind'] == 'ottava'):
        relevant = [events[e]['measure_index'] for e in relation['event_ids']]
        if not any(min(relevant) <= n <= max(relevant) for n in measures):
            continue
        observed = [r for r in visual['relations'] if r['relation_id'] == relation['relation_id']]
        require(len(observed) == 1 and notation_row_matches(relation, observed[0]),
            'PIANO_DISPLAY_ACTUAL_OTTAVA')
        require([r for r in alignment['relations'] if r['relation_id'] == relation['relation_id']] == observed,
            'PIANO_DISPLAY_ACTUAL_OTTAVA_ALIGNMENT')
        number = next(s['number'] for s in source['staves'] if s['staff_id'] == relation['staff_id'])
        layer = next((v['number'] for v in source['voices'] if v['voice_id'] == relation['voice_id']), None)
        require(all(f.get('display_staff_id') == relation['staff_id']
            and f.get('display_staff_ownership_basis') == 'native_octave_staff_attribute'
            and f.get('native_staff_number') == number and f.get('native_layer_number') == layer
            for f in observed[0]['fragments']), 'PIANO_DISPLAY_ACTUAL_OTTAVA_STAFF')
    return {'actual_note_leaves': len(rows), 'pitch_tolerance_staff_spaces': .15}


def load(dataset, row, render, source, visual, alignment, transform, read_json, *, capture_map=None):
    if 'piano_display_plan' not in source:
        return None
    validate_source(source)
    engraving = read_json(render['engraving'])
    mei = validate_mei(source, dataset.payload(render['mei']), engraving)
    clean = dataset.by_id[row['clean_parent_id']]
    cv = read_json(clean['roles']['visual']); cv = cv.get('visual_truth', cv)
    cs = read_json(clean['roles']['staff_truth']); cs = cs.get('staff_truth', cs)
    observed = validate_clean(source, engraving, cv, read_json(clean['roles']['alignment']), cs)
    if transform is not None:
        from .primitive_transport import PrimitiveTransport
        transport = PrimitiveTransport(transform['transform'], page_map=capture_map,
            legacy_paper=True, conservative_clean_bbox=True)
        original = {o['visual_id']: o for o in cv['objects'] if o['class_key'].startswith('notehead_')}
        actual = {o['visual_id']: o for o in visual['objects'] if o['class_key'].startswith('notehead_')}
        require(original.keys() == actual.keys(), 'PIANO_DISPLAY_CHILD_HEADS')
        for identity, before in original.items():
            after = actual[identity]
            require(all(after.get(k) == before.get(k) for k in ('class_key', 'voice_id', 'semantic_staff_id',
                'display_staff_id', 'semantic_event_ids', 'tone_ids')), 'PIANO_DISPLAY_CHILD_OWNER')
            transport.validate(before['geometry'], after['geometry'], prefix='PIANO_DISPLAY_CHILD')
    return {'policy_id': POLICY, 'status': 'PIANO_DISPLAY_SOURCE_AND_PRINTED_PITCH_VERIFIED',
        **observed, 'mei': mei, 'child_geometry_replayed': transform is not None,
        'formal_legibility': 'NOT_COMPUTED', 'human_playability': 'NOT_COMPUTED'}
