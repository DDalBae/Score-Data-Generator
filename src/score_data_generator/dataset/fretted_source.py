"""Immutable public TAB selection and portable MEI reference authority."""
from xml.etree import ElementTree as ET
from .contract import require, digest, canonical_digest, portable_text

POLICY = 'modern-string-tab-v2'


def source_descriptor(payload, ids):
    from .harmony_source_authority import source_descriptor as descriptor
    return {**descriptor(payload, ids), 'policy_id': 'fretted-source-authority-v1'}


def validate_origin_authority(identity, parents):
    from score_data_generator.contracts.json_codec import parse_json_strict
    from .harmony_source_authority import MAX_OWNER_BYTES
    selected = [p for p in parents if 'source_fretted_request' in p]
    value = identity.get('fretted_source_authority')
    algorithms = identity.get('algorithms', {})
    # Common dispatch keeps component selections on each immutable parent.
    # It deliberately does not copy all component algorithms into one global
    # last-writer slot. The same sealed owner/request proof below is required.
    composable = algorithms.get('dispatch') == 'composable-music-v1'
    active = algorithms.get('fretted_source') == POLICY or composable and bool(selected)
    require((value is not None) == active and (active or not selected), 'FRETTED_ORIGIN_REQUIRED')
    if not active:
        return
    require(type(value) is dict and set(value) == {'policy_id','run_owner_payload_utf8','selected_parent_ids'}
        and value['policy_id'] == 'fretted-source-authority-v1'
        and value['selected_parent_ids'] == [p['parent_id'] for p in selected], 'FRETTED_ORIGIN_SCHEMA')
    raw = value['run_owner_payload_utf8']
    require(type(raw) is str and len(raw.encode('utf8')) <= MAX_OWNER_BYTES
        and digest(raw.encode('utf8')) == identity.get('run_owner_sha256'), 'FRETTED_ORIGIN_HASH')
    portable_text(raw)
    owner = parse_json_strict(raw.encode('utf8')); plan = owner['plan']
    require(owner['schema_version'] == 'omr_active_run_owner_v1'
        and plan['plan_id'] == identity['plan_id'] == 'factory-plan-sha256-' + canonical_digest(
            {k:v for k,v in plan.items() if k not in {'plan_id','execution_binding'}})
        and identity['algorithms'] == plan['algorithms'] and identity['resource_binding'] == plan['resource_binding']
        and identity['execution_binding_sha256'] == canonical_digest(plan['execution_binding']), 'FRETTED_ORIGIN_PLAN')
    request = plan['generation_request']
    require(plan['generation_request_id'] == 'generation-request-sha256-' + canonical_digest(request),
        'FRETTED_ORIGIN_REQUEST_ID')
    frozen = {p['score_id']:p for p in plan['parents']}
    for parent in parents:
        require(parent['parent_id'] in frozen, 'FRETTED_ORIGIN_PARENT')
        p = frozen[parent['parent_id']]; chosen = p['intent'].get('tablature')
        chosen = chosen if chosen and chosen.get('policy_id') == POLICY else None
        require(parent.get('source_fretted_request') == chosen, 'FRETTED_ORIGIN_SELECTION')
        if chosen is not None:
            require(not composable or p.get('composition', {}).get('policy_id') == 'composable-music-v1',
                'FRETTED_ORIGIN_COMPOSABLE_PARENT')
            require(chosen in [f['music'].get('tablature') for f in request['families'] if f['family']==p['family']]
                and parent['family']==p['family'] and parent['split']==p['split'], 'FRETTED_ORIGIN_PUBLIC_REQUEST')


def validate_requested(source, request):
    tab = source.get('tablature') or {}
    require((tab.get('policy_id') == POLICY) == (request is not None), 'FRETTED_REQUEST_REQUIRED')
    if request is None:
        return
    require(tab.get('instruction_plan') == request.get('instructions'), 'FRETTED_REQUEST_INSTRUCTIONS')
    from score_data_generator.notation.guitar_chart import validate_requested as validate_chart
    validate_chart(source,source,request.get('harmony_chart'))
    from score_data_generator.notation.guitar_instructions import validate
    from score_data_generator.notation.string_positions import validate as validate_strings
    validate(source); validate_strings(source)
    require([{k:r[k] for k in ('part_id','open_midi','capo_fret','max_fret')} for r in tab['setups']]
        == request['parts'], 'FRETTED_REQUEST_SETUP')
    selected = request.get('bends')
    if selected and selected.get('policy_id') == 'fretted-tie-chain-bend-v2':
        from score_data_generator.notation.fretted_bends import resolve
        require(tab.get('bends') == resolve(source, selected, tab['assignments']), 'FRETTED_REQUEST_BENDS')
    elif not selected:
        require(not tab.get('bends'), 'FRETTED_UNREQUESTED_BENDS')


from score_data_generator.notation.guitar_instructions import references


def validate_mei(source, payload, *, represented=()):
    rows = references(source)
    chart=(source.get('tablature') or {}).get('harmony_chart')
    tab_view = (source.get('tablature') or {}).get('view_kind') == 'tablature'
    marker = 'breaksec' if isinstance(payload, str) else b'breaksec'
    check_beams = tab_view and (any(r.get('breaks') for r in source.get('relations', ())) or marker in payload)
    if not rows and chart is None and not check_beams:
        return
    root = ET.fromstring(payload); key = '{http://www.w3.org/XML/1998/namespace}id'
    if check_beams:
        from .tab_beams import validate_mei_breaks
        validate_mei_breaks(source, root, represented)
    nodes = {n.get(key):n for n in root.iter() if n.get(key)}
    if chart is not None:
        for d in chart['diagrams']:
            node=nodes.get(d['diagram_id']+'_reference')
            require(node is not None and node.tag.endswith('}annot') and node.get('type')=='guitar-harmony-chart-v1'
                and node.get('corresp')=='#'+d['harmony_id'] and node.get('plist')=='#'+d['part_id'],'GUITAR_CHART_MEI_HARMONY_REFERENCE')
    for identity,kind,events,notes in rows:
        node = nodes.get(identity+'_reference')
        require(node is not None and node.tag.endswith('}annot') and node.get('type') == kind
            and node.get('plist') == ' '.join('#'+i for i in notes)
            and node.get('corresp') == ' '.join('#'+i for i in events), 'FRETTED_MEI_REFERENCE')
        require(all(n in nodes for n in notes), 'FRETTED_MEI_ACTUAL_LEAVES')
