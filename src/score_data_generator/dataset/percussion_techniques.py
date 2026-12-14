"""Independent public technique, native carrier and capture joins for kit hits."""
from collections import Counter
from xml.etree import ElementTree as ET
from .contract import require
from score_data_generator.notation.percussion_techniques import validate_source, expected_hit_map, LEGENDS


def source_descriptor(owner_payload_utf8, selected_parent_ids):
    from .harmony_source_authority import source_descriptor as descriptor
    return {**descriptor(owner_payload_utf8, selected_parent_ids),
        'policy_id':'unpitched-technique-source-authority-v1'}


def validate_origin_authority(identity, parents):
    """Replay selection from the hash-bound public request, never a source claim."""
    from score_data_generator.contracts.json_codec import parse_json_strict
    from score_data_generator.notation.percussion_techniques import POLICY, normalize
    from .contract import digest, canonical_digest, portable_text
    from .harmony_source_authority import MAX_OWNER_BYTES
    selected = [p for p in parents if 'source_percussion_technique_request' in p]
    value = identity.get('percussion_technique_source_authority')
    active = identity.get('algorithms',{}).get('percussion_techniques') == POLICY
    require((value is not None) == active and (active or not selected), 'PERCUSSION_TECHNIQUE_ORIGIN_REQUIRED')
    if not active:
        return
    require(type(value) is dict and set(value) == {'policy_id','run_owner_payload_utf8','selected_parent_ids'}
        and value['policy_id'] == 'unpitched-technique-source-authority-v1'
        and value['selected_parent_ids'] == [p['parent_id'] for p in selected], 'PERCUSSION_TECHNIQUE_ORIGIN_SCHEMA')
    raw = value['run_owner_payload_utf8']
    require(type(raw) is str and len(raw.encode('utf8')) <= MAX_OWNER_BYTES
        and digest(raw.encode('utf8')) == identity.get('run_owner_sha256'), 'PERCUSSION_TECHNIQUE_ORIGIN_HASH')
    portable_text(raw)
    owner = parse_json_strict(raw.encode('utf8')); plan = owner['plan']
    require(owner['schema_version'] == 'omr_active_run_owner_v1'
        and plan['plan_id'] == identity['plan_id'] == 'factory-plan-sha256-' + canonical_digest(
            {k:v for k,v in plan.items() if k not in {'plan_id','execution_binding'}})
        and identity['algorithms'] == plan['algorithms'] and identity['resource_binding'] == plan['resource_binding']
        and identity['execution_binding_sha256'] == canonical_digest(plan['execution_binding']),
        'PERCUSSION_TECHNIQUE_ORIGIN_PLAN')
    request = plan['generation_request']
    require(plan['generation_request_id'] == 'generation-request-sha256-' + canonical_digest(request),
        'PERCUSSION_TECHNIQUE_ORIGIN_PUBLIC_REQUEST')
    frozen = {p['score_id']:p for p in plan['parents']}
    for parent in parents:
        require(parent['parent_id'] in frozen, 'PERCUSSION_TECHNIQUE_ORIGIN_PARENT')
        p = frozen[parent['parent_id']]
        chosen = p['intent'].get('pattern_policy',{}).get('technique_plan')
        require(parent.get('source_percussion_technique_request') == chosen,
            'PERCUSSION_TECHNIQUE_ORIGIN_PARENT_SELECTION')
        if chosen is None:
            continue
        choices = [f['music'].get('percussion',{}).get('technique_plan') for f in request['families']
            if f['family'] == p['family']]
        require(chosen in choices and normalize(chosen) == chosen
            and parent['family'] == p['family'] and parent['split'] == p['split'],
            'PERCUSSION_TECHNIQUE_ORIGIN_REQUEST_BINDING')


def validate_requested(source, request):
    require(source.get('percussion_technique_plan') == request, 'PERCUSSION_TECHNIQUE_REQUEST_SOURCE')
    validate_source(source)


def validate_mei(source, payload):
    if source.get('percussion_technique_plan') is None:
        return
    validate_source(source)
    root=ET.fromstring(payload)
    nodes={n.get('{http://www.w3.org/XML/1998/namespace}id'):n for n in root.iter()
        if n.get('{http://www.w3.org/XML/1998/namespace}id')}
    events={n['note_id']:e for e in source['events'] for n in e['notes']}
    staffs={s['staff_id']:s for s in source['staves']}
    for identity, value in expected_hit_map(source).items():
        node=nodes.get(identity); event=events[identity]
        require(node is not None and node.tag.endswith('}note')
            and node.get('loc')==str(value[0]+staffs[event['display_staff_id']]['line_count']-1)
            and node.get('head.shape')==('x' if value[1]=='x' else None)
            and node.get('head.mod')==('paren' if value[2]=='ghost' else None)
            and all(node.get(k) is None for k in ('pname','oct','accid','accid.ges')), 'PERCUSSION_TECHNIQUE_MEI_HIT')
    for identity, fields in validate_source(source).items():
        if fields['kind']!='percussion_legend':continue
        node=nodes.get(identity)
        require(node is not None and node.tag.endswith('}dir')
            and node.get('startid')=='#'+fields['note_ids'][0]
            and ''.join(node.itertext())==LEGENDS[fields['value']], 'PERCUSSION_TECHNIQUE_MEI_LEGEND')


def _ghost_parentheses(control, fragment, actual, visual):
    from score_data_generator.contracts.visual_ontology import GLYPHS
    codes = ('E26A', 'E26B')
    classes = {GLYPHS[code]: code for code in codes}
    require(len(actual) == len(fragment['shape_numbers']) == 2
        and len(set(fragment['shape_numbers'])) == 2
        and Counter(o.get('class_key') for o in actual) == Counter(classes.keys())
        and Counter(fragment.get('observed_glyphs', ())) == Counter(codes),
        'PERCUSSION_GHOST_ACTUAL_PARENTHESES')
    # Unpitched primitives use the canonical ontology class, not the pitched
    # occurrence-only glyph field. Resolve that exact vocabulary for the
    # common enclosure check; no persisted payload or glyph is manufactured.
    resolved = []
    for obj in actual:
        code = classes[obj['class_key']]
        require('music_glyph_codepoint' not in obj or obj['music_glyph_codepoint'] == code,
            'PERCUSSION_GHOST_GLYPH_CLASS_CONFLICT')
        resolved.append({**obj, 'music_glyph_codepoint': code})
    if visual['coordinate_space'] == 'CLEAN_PX':
        from .notation_occurrences import _editorial_geometry
        _editorial_geometry(control, resolved, visual['objects'])


def validate_links(source, visual, alignment):
    expected=validate_source(source)
    if not expected:return
    expected={i:c for i,c in expected.items() if c['event_ids'][0] in alignment['event_ids']}
    all_ids=set(validate_source(source))
    events={e['event_id']:e for e in source['events']}
    objects={o['source_shape_number']:o for o in visual['objects']}
    rows={r['relation_id']:r for r in visual['relations'] if r['relation_id'] in all_ids}
    aligned={r['relation_id']:r for r in alignment['relations'] if r['relation_id'] in all_ids}
    require(set(rows)==set(aligned)==set(expected),'PERCUSSION_TECHNIQUE_ACTUAL_MEMBERSHIP')
    for identity,control in expected.items():
        event=events[control['event_ids'][0]]
        for row in (rows[identity],aligned[identity]):
            require(all(row.get(k)==control[k] for k in ('kind','value','event_ids','note_ids','voice_id',
                'placement','display_policy','performance_policy')) and len(row.get('fragments',[]))==1,
                'PERCUSSION_TECHNIQUE_ACTUAL_OWNER')
        fragment=rows[identity]['fragments'][0]
        require(fragment['source_svg_id']==(control['note_ids'][0] if control['kind']=='editorial' else identity)
            and fragment['voice_id']==event['voice_id'] and fragment['display_staff_id']==event['display_staff_id']
            and fragment['shape_numbers'] and fragment['geometry']['kind']!='NOT_COMPUTED',
            'PERCUSSION_TECHNIQUE_FRAGMENT_OWNER')
        actual=[objects[n] for n in fragment['shape_numbers'] if n in objects]
        if control['kind']=='editorial':
            _ghost_parentheses(control, fragment, actual, visual)
            for obj in actual:
                require(identity in obj.get('relation_ids',()) and event['event_id'] in obj.get('semantic_event_ids',()),
                    'PERCUSSION_GHOST_PRIMITIVE_OWNER')
        else:
            texts=[t for t in visual.get('text_regions',()) if t.get('source_svg_id')==identity]
            require(len(texts)==1 and texts[0]['text']==LEGENDS[control['value']]
                and set(texts[0]['source_shape_numbers'])==set(fragment['shape_numbers']),
                'PERCUSSION_TECHNIQUE_ACTUAL_LEGEND')


def validate_capture(source, child, clean_payload, transform):
    from .primitive_transport import PrimitiveTransport
    clean=clean_payload.get('visual_truth',clean_payload)
    replay=PrimitiveTransport(transform['transform'],conservative_clean_bbox=True)
    ids=set(validate_source(source))
    for key in ('objects','text_regions'):
        selected=(lambda o:bool(ids.intersection(o.get('relation_ids',())))) if key=='objects' else (
            lambda o:o.get('source_svg_id') in ids)
        identity='visual_id' if key=='objects' else 'region_id'
        before={o[identity]:o for o in clean[key] if selected(o)}
        after={o[identity]:o for o in child[key] if selected(o)}
        require(before.keys()==after.keys(),'PERCUSSION_TECHNIQUE_CAPTURE_MEMBERSHIP')
        for i,original in before.items():
            actual=after[i]
            require(all(actual.get(k)==v for k,v in original.items() if k not in {'geometry','baseline','visibility'}),
                'PERCUSSION_TECHNIQUE_CAPTURE_OWNER')
            replay.validate(original['geometry'],actual['geometry'],prefix='PERCUSSION_TECHNIQUE_CAPTURE')
            if 'baseline' in original and original['baseline']['kind'] != 'NOT_COMPUTED':
                replay.validate(original['baseline'],actual['baseline'],prefix='PERCUSSION_TECHNIQUE_CAPTURE_BASELINE')
