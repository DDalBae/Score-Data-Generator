"""Actual extension-harmony MEI carriers bound without producer imports."""
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from xml.etree import ElementTree as ET

from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY, TIMELINE_POLICY, text_for
from .contract import canonical_digest, digest, require

NAMESPACE = "http://www.music-encoding.org/ns/mei"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
MAX_MEI_BYTES = 32 * 1024 * 1024


def _tag(name):
    return "{" + NAMESPACE + "}" + name


def _grouped_meter_definitions(semantic, score):
    """Bind numeric declarations to independently selected source states.

    Group-only changes are real states but have no numeric scoreDef. The
    ordinary H3 reader contract never enters this explicit v2 branch.
    """
    staves = semantic["staves"]
    states = semantic["state_timeline"]
    by_staff, previous = {}, {}
    for state in states:
        staff, number = state["staff_id"], state["measure_index"]
        meter = (state["meter_count"], state["meter_unit"])
        if previous.get(staff) != meter:
            by_staff.setdefault(staff, []).append(state)
        previous[staff] = meter
    require(set(by_staff) == {s["staff_id"] for s in staves}
        and len({tuple(s["measure_index"] for s in rows) for rows in by_staff.values()}) == 1,
        "HARMONY_MEI_METER_STAFF_STATES")
    numbers = [s["measure_index"] for s in by_staff[staves[0]["staff_id"]]]
    definitions = list(score.iter(_tag("scoreDef")))
    require(len(definitions) == len(numbers), "HARMONY_MEI_NUMERIC_DEFINITION_COUNT")
    parents = {child: parent for parent in score.iter() for child in parent}
    measure_nodes = {int(node.get("n", "0")): node for node in score.iter(_tag("measure"))}
    expected_staff_nodes = []
    for ordinal, (number, definition) in enumerate(zip(numbers, definitions, strict=True)):
        selected_states = [by_staff[s["staff_id"]][ordinal] for s in staves]
        first = selected_states[0]
        identity = ("scoredef_" + semantic["score_id"] if number == 1 else
            f"change_{semantic['score_id']}_{number}")
        require(definition.attrib == {XML_ID: identity, "meter.count": str(first["meter_count"]),
                "meter.unit": str(first["meter_unit"])}, "HARMONY_MEI_NUMERIC_DEFINITION")
        if number == 1:
            require(parents.get(definition) is score, "HARMONY_MEI_NUMERIC_DEFINITION_POSITION")
        else:
            parent = parents.get(definition)
            require(number in measure_nodes and parent is parents.get(measure_nodes[number]),
                "HARMONY_MEI_NUMERIC_DEFINITION_POSITION")
            siblings = list(parent)
            following = [n for n in siblings[siblings.index(definition)+1:] if n.tag == _tag("measure")]
            require(following and following[0] is measure_nodes[number],
                "HARMONY_MEI_NUMERIC_DEFINITION_POSITION")
        actual = list(definition.iter(_tag("staffDef")))
        require(len(actual) == len(staves), "HARMONY_MEI_STAFF_DEFINITIONS")
        for node, state, staff in zip(actual, selected_states, staves, strict=True):
            fifths = state["key_fifths"]
            key = str(abs(fifths)) + ("s" if fifths > 0 else "f") if fifths else "0"
            expected = {XML_ID: state["state_id"], "n": str(staff["number"]), "lines": str(staff["line_count"]),
                "clef.shape": state["clef_shape"], "clef.line": str(state["clef_line"]),
                "key.sig": key, "key.mode": state["key_mode"],
                "trans.semi": str(state["transposition_semitones"]),
                "trans.diat": str(state["transposition_diatonic"])}
            require(node.attrib == expected, "HARMONY_MEI_STAFF_DEFINITION_STATE")
        expected_staff_nodes.extend(actual)
    require(list(score.iter(_tag("staffDef"))) == expected_staff_nodes, "HARMONY_MEI_STAFF_DEFINITIONS")
    return numbers


def _tonal_grouped_definitions(semantic, score):
    """Replay selected state declarations and native cancellation ownership.

    A mode/key/clef declaration can share an unchanged numeric meter. Such a
    declaration must survive MEI emission but is not a new numeric signature.
    This reader derives both sets from source states, without the MEI producer.
    """
    from .tonal_context import validate_tonal_source
    validate_tonal_source(semantic)
    staves = semantic['staves']
    axes = ('meter_count', 'meter_unit', 'key_fifths', 'key_mode', 'minor_policy',
        'clef_shape', 'clef_line')
    printed, numeric, preceding = {}, set(), {}
    for staff in staves:
        rows = sorted((s for s in semantic['state_timeline'] if s['staff_id'] == staff['staff_id']),
            key=lambda s: (s['measure_index'], Fraction(s['onset']['numerator'], s['onset']['denominator'])))
        previous = None
        for state in rows:
            preceding[state['state_id']] = previous
            if not state['onset']['numerator']:
                number = state['measure_index']
                if previous is None or any(state[k] != previous[k] for k in axes):
                    printed.setdefault(number, []).append((staff, state))
                if previous is None or any(state[k] != previous[k] for k in axes[:2]):
                    numeric.add(number)
            previous = state
    numbers = sorted(printed)
    definitions = list(score.iter(_tag('scoreDef')))
    require(len(definitions) == len(numbers), 'HARMONY_MEI_TONAL_DEFINITION_COUNT')
    parents = {child: parent for parent in score.iter() for child in parent}
    measures = {int(node.get('n', '0')): node for node in score.iter(_tag('measure'))}
    expected_staff_nodes, expected_key_nodes = [], []
    windows = {('G', 1): (31, 33), ('G', 2): (31, 33), ('G', 3): (28, 28),
        ('G', 4): (26, 28), ('G', 5): (24, 26), ('C', 1): (28, 28),
        ('C', 2): (26, 28), ('C', 3): (24, 26), ('C', 4): (24, 24),
        ('C', 5): (21, 21), ('F', 1): (19, 19), ('F', 2): (19, 19),
        ('F', 3): (21, 21), ('F', 4): (17, 19), ('F', 5): (19, 19)}
    for number, definition in zip(numbers, definitions, strict=True):
        rows = printed[number]
        first = rows[0][1]
        identity = ('scoredef_' + semantic['score_id'] if number == 1 else
            f"change_{semantic['score_id']}_{number}")
        expected_definition = {XML_ID: identity}
        if number in numeric:
            expected_definition.update({'meter.count': str(first['meter_count']),
                'meter.unit': str(first['meter_unit'])})
        require(definition.attrib == expected_definition, 'HARMONY_MEI_TONAL_DEFINITION')
        if number == 1:
            require(parents.get(definition) is score, 'HARMONY_MEI_TONAL_DEFINITION_POSITION')
        else:
            parent = parents.get(definition)
            require(number in measures and parent is parents.get(measures[number]),
                'HARMONY_MEI_TONAL_DEFINITION_POSITION')
            siblings = list(parent)
            following = [n for n in siblings[siblings.index(definition)+1:] if n.tag == _tag('measure')]
            require(following and following[0] is measures[number], 'HARMONY_MEI_TONAL_DEFINITION_POSITION')
        actual = list(definition.iter(_tag('staffDef')))
        require(len(actual) == len(rows), 'HARMONY_MEI_TONAL_STAFF_MEMBERSHIP')
        expected_staff_nodes.extend(actual)
        for node, (staff, state) in zip(actual, rows, strict=True):
            fifths, prior = state['key_fifths'], preceding[state['state_id']]
            key = str(abs(fifths)) + ('s' if fifths > 0 else 'f') if fifths else '0'
            old = prior['key_fifths'] if prior is not None else 0
            # Remove only accidentals belonging to the preceding signature.
            order = 'fcgdaeb' if old > 0 else 'beadgcf'
            retained = abs(fifths) if old * fifths > 0 else 0
            steps = order[retained:abs(old)] if old and (old * fifths <= 0 or abs(fifths) < abs(old)) else ''
            expected = {XML_ID: state['state_id'], 'n': str(staff['number']), 'lines': str(staff['line_count']),
                'clef.shape': state['clef_shape'], 'clef.line': str(state['clef_line']),
                'trans.semi': str(state['transposition_semitones']),
                'trans.diat': str(state['transposition_diatonic'])}
            if not steps:
                expected.update({'key.sig': key, 'key.mode': state['key_mode']})
                require(not list(node), 'HARMONY_MEI_TONAL_UNEXPECTED_KEY_CARRIER')
            else:
                children = list(node)
                require(len(children) == 1 and children[0].tag == _tag('keySig')
                    and children[0].attrib == {XML_ID: state['state_id'] + '_automatic_key_suppressed',
                        'sig': key, 'mode': state['key_mode'], 'visible': 'false'}
                    and not list(children[0]), 'HARMONY_MEI_TONAL_SUPPRESSED_KEY')
                expected_key_nodes.extend(children)
                voices = sorted((v for v in semantic['voices'] if v['semantic_staff_id'] == staff['staff_id']),
                    key=lambda v: v['number'])
                require(voices, 'HARMONY_MEI_TONAL_CANCELLATION_OWNER')
                staff_nodes = [n for n in measures[number] if n.tag == _tag('staff')
                    and n.get('n') == str(staff['number'])]
                require(len(staff_nodes) == 1, 'HARMONY_MEI_TONAL_CANCELLATION_OWNER')
                layers = [n for n in staff_nodes[0] if n.tag == _tag('layer')
                    and n.get('n') == str(voices[0]['number'])]
                layer_id = f"layer_{semantic['score_id']}_m{number:03d}_{voices[0]['voice_id']}"
                require(len(layers) == 1 and layers[0].get(XML_ID) == layer_id,
                    'HARMONY_MEI_TONAL_CANCELLATION_OWNER')
                leading = list(layers[0])[:2]
                cancellation_id = state['state_id'] + '_cancellation'
                require(len(leading) == 2 and all(n.tag == _tag('keySig') for n in leading)
                    and leading[0].attrib == {XML_ID: cancellation_id}
                    and leading[1].attrib == {XML_ID: state['state_id'] + '_cancellation_restore',
                        'sig': key, 'mode': state['key_mode'], 'visible': 'true' if fifths else 'false'}
                    and not list(leading[1]), 'HARMONY_MEI_TONAL_CANCELLATION_RESTORE')
                require((state['clef_shape'], state['clef_line']) in windows,
                    'HARMONY_MEI_TONAL_CANCELLATION_CLEF')
                lower = windows[state['clef_shape'], state['clef_line']][int(old > 0)]
                accidentals = list(leading[0])
                require(len(accidentals) == len(steps), 'HARMONY_MEI_TONAL_CANCELLATION_PITCHES')
                for accidental, step in zip(accidentals, steps, strict=True):
                    octave = (lower + ('cdefgab'.index(step) - lower) % 7) // 7
                    require(accidental.tag == _tag('keyAccid') and accidental.attrib == {
                        XML_ID: cancellation_id + '_' + step, 'pname': step, 'oct': str(octave), 'accid': 'n'}
                        and not list(accidental), 'HARMONY_MEI_TONAL_CANCELLATION_PITCHES')
                expected_key_nodes.extend(leading)
            require(node.attrib == expected, 'HARMONY_MEI_TONAL_STAFF_STATE')
    require(list(score.iter(_tag('staffDef'))) == expected_staff_nodes, 'HARMONY_MEI_TONAL_STAFF_MEMBERSHIP')
    require(set(score.iter(_tag('keySig'))) == set(expected_key_nodes), 'HARMONY_MEI_TONAL_KEY_CARRIER_MEMBERSHIP')
    return sorted(numeric), numbers


def validate_harmony_mei(semantic, mei_bytes, *, engraving=None):
    """Read actual renderer input; old policies gain no new wire requirement.

    The scalar joins run in metadata mode as well as decoded mode. This does
    not claim native rendering, provider qualification or visual isolation.
    """
    from .state_display import validate_state_display_mei
    state_display = validate_state_display_mei(semantic, mei_bytes, engraving)
    plan = semantic.get("structured_harmony")
    from .harmony_response import response_selection
    response = response_selection(semantic)
    if not (type(plan) is dict and type(plan.get("policy")) is dict
            and (plan["policy"].get("policy_id") in {EXTENSIONS_POLICY, TIMELINE_POLICY} or response or 'harmony_bass' in semantic)):
        return None
    from .structured_harmony import validate_structured_source
    validate_structured_source(semantic)
    require(type(mei_bytes) is bytes and 0 < len(mei_bytes) <= MAX_MEI_BYTES, "HARMONY_MEI_BYTES_BOUND")
    upper = mei_bytes.upper()
    require(b"<!DOCTYPE" not in upper and b"<!ENTITY" not in upper, "HARMONY_MEI_EXTERNAL_DECLARATION")
    # MEI emission uses UTF-8. Reject UTF-16/32 encodings before XML parsing so
    # declaration detection cannot be bypassed with interleaved zero bytes.
    require(b"\x00" not in mei_bytes, "HARMONY_MEI_ENCODING")
    try:
        mei_bytes.decode("utf8")
        root = ET.fromstring(mei_bytes)
    except (UnicodeError, ET.ParseError) as exc:
        raise ValueError("DATASET_HARMONY_MEI_XML") from exc
    require(root.tag == _tag("mei") and root.get("meiversion") == "5.0"
        and all(type(node.tag) is str and node.tag.startswith("{" + NAMESPACE + "}") for node in root.iter()),
        "HARMONY_MEI_NAMESPACE")
    nodes = list(root.iter())
    ids = [node.get(XML_ID) for node in nodes if node.get(XML_ID) is not None]
    require(all(type(i) is str and i for i in ids) and len(ids) == len(set(ids)), "HARMONY_MEI_DUPLICATE_ID")
    scores = list(root.iter(_tag("score")))
    require(len(scores) == 1 and scores[0].get(XML_ID) == "score_" + semantic["score_id"],
            "HARMONY_MEI_SOURCE_BINDING")
    score = scores[0]
    actual_measures = list(score.iter(_tag("measure")))
    source_measures = semantic["measures"]
    require(len(actual_measures) == len(source_measures)
        and [(m.get(XML_ID), m.get("n")) for m in actual_measures]
            == [(m["measure_id"], str(m["number"])) for m in source_measures],
        "HARMONY_MEI_MEASURE_BINDING")
    measure_nodes = {m["number"]: node for m, node in zip(source_measures, actual_measures, strict=True)}
    staves = {s["staff_id"]: s for s in semantic["staves"]}
    definitions = list(score.iter(_tag("staffDef")))
    from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
    grouped = grouped_meter_selected(semantic)
    tonal_destinations = None
    numeric_destinations = None
    tab_state = (state_display or {}).get('status') == 'TAB_EXISTING_DISPLAY_AUTHORITY'
    if tab_state:
        # TAB has its own staff/state carrier authority. Its meter is retained
        # semantically, without claiming a numeric glyph on a five-line staff.
        require((semantic.get('tablature') or {}).get('view_kind') == 'tablature',
                'HARMONY_MEI_TAB_STATE_AUTHORITY')
    elif state_display is not None:
        numeric_destinations = state_display['actual_numeric_measure_indices']
        tonal_destinations = state_display['definition_measure_indices']
    elif grouped or plan['policy']['policy_id'] == TIMELINE_POLICY:
        from .tonal_context import selected as tonal_selected
        if tonal_selected(semantic):
            numeric_destinations, tonal_destinations = _tonal_grouped_definitions(semantic, score)
        else:
            numeric_destinations = _grouped_meter_definitions(semantic, score)
    else:
        require([node.get("n") for node in definitions] == [str(s["number"]) for s in semantic["staves"]],
            "HARMONY_MEI_STAFF_DEFINITIONS")
    parents = {child: node for node in nodes for child in node}
    carriers = list(root.iter(_tag("harm")))
    from .harmony_display import validate_displays
    overlays = validate_displays(semantic)
    expected = [h for h in semantic["harmonies"]
                if overlays.get(h["harmony_id"], h)["display"]]
    require(len(carriers) == len(expected) and [node.get(XML_ID) for node in carriers]
        == [h["harmony_id"] for h in expected], "HARMONY_MEI_LABEL_MEMBERSHIP")
    witnesses = []
    for node, harmony in zip(carriers, expected, strict=True):
        anchor = harmony["anchor"]
        owner = measure_nodes[anchor["measure_index"]]
        staff = staves[anchor["staff_id"]]
        require(parents.get(node) is owner and staff["part_id"] == anchor["part_id"]
            and node.get("staff") == str(staff["number"]) and node.get("place") == "above"
            and node.get("type") == "chord-symbol" and node.get("vo") == "2vu"
            and set(node.attrib) == {XML_ID, "tstamp", "staff", "place", "type", "vo"},
            "HARMONY_MEI_TIME_OWNER")
        onset = anchor["onset"]
        require(type(onset) is dict and set(onset) == {"numerator", "denominator"}
            and all(type(onset[k]) is int for k in onset) and onset["denominator"] > 0,
            "HARMONY_MEI_TIME_OWNER")
        try:
            actual_time = Decimal(node.get("tstamp", ""))
        except InvalidOperation as exc:
            raise ValueError("DATASET_HARMONY_MEI_TIMESTAMP") from exc
        unit = 4
        if grouped:
            states = [s for s in semantic["state_timeline"] if s["staff_id"] == anchor["staff_id"]
                and s["measure_index"] <= anchor["measure_index"]]
            require(states, "HARMONY_MEI_TIMESTAMP_STATE")
            unit = max(states, key=lambda s: s["measure_index"])["meter_unit"]
        require(actual_time.is_finite() and Fraction(actual_time) == Fraction(onset["numerator"], onset["denominator"]) * unit + 1,
                "HARMONY_MEI_TIMESTAMP")
        label = text_for(harmony, overlays.get(harmony["harmony_id"]),
                         policy_id=plan['policy']['policy_id'])
        require(len(node) == 0 and node.text == label, "HARMONY_MEI_LABEL_TEXT")
        witnesses.append({"harmony_id": harmony["harmony_id"], "displayed_text": label,
            "measure_id": owner.get(XML_ID), "measure_index": anchor["measure_index"],
            "staff_id": anchor["staff_id"], "part_id": anchor["part_id"],
            "staff_number": staff["number"], "tstamp": node.get("tstamp")})
    return {"policy_id": plan['policy']['policy_id'], "status": "ACTUAL_MEI_SOURCE_LABELS_RECOMPUTED",
        "source_score_id": semantic["score_id"], "source_semantic_sha256": canonical_digest(semantic),
        "mei_sha256": digest(mei_bytes), "actual_harmony_label_count": len(witnesses),
        **({"numeric_signature_destinations": numeric_destinations} if grouped and numeric_destinations is not None else {}),
        **({'state_display_authority': 'TAB_EXISTING_DISPLAY_AUTHORITY'} if tab_state else {}),
        **({'tonal_state_definition_destinations': tonal_destinations} if tonal_destinations is not None else {}),
        "labels": witnesses, "native_render_status": "NOT_COMPUTED",
        "native_provider_status": "NOT_COMPUTED", "visual_envelope_overlap": "NOT_COMPUTED"}
