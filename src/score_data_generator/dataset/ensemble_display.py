"""Portable independent replay of a bounded ensemble print allocation."""
from copy import deepcopy
from .contract import require, canonical_digest
from score_data_generator.notation.ensemble_display import allocate, view_id


def control_expectation(graph, control):
    """Reconstruct source membership and physical owner of a control carrier."""
    from score_data_generator.notation.ensemble_display import control_binding
    binding = control_binding(graph, control)
    if binding is None:
        return None
    controls = {c['control_id']: c for c in graph.get('notation_controls', ())}
    events = {e['event_id']: e for e in graph['events']}
    members = [controls[i] for i in binding['source_control_ids']]
    primary = events[controls[binding['carrier_id']]['event_ids'][0]]
    ids = sorted({i for c in members for i in c['event_ids']})
    notes = sorted({i for c in members for i in c['note_ids']})
    return {**binding, 'semantic_event_ids': ids, 'tone_ids': notes,
        'owner': {**{k: primary[k] for k in ('semantic_staff_id', 'voice_id')},
            'display_staff_id': binding['display_staff_id']},
        'source_owner_bindings': [{k: events[i][k] for k in
            ('event_id', 'voice_id', 'semantic_staff_id', 'display_staff_id')} for i in ids]}


def fragment_expectation(graph, source):
    """Exact shared carrier membership for a source relation or control."""
    if 'control_id' in source:
        binding = control_expectation(graph, source)
        return None if binding is None else {
            'carrier_id':binding['carrier_id'], 'source_ids':binding['source_control_ids'],
            'display_staff_id':binding['display_staff_id']}
    from score_data_generator.notation.ensemble_display import carrier_maps, bindings_at
    alias = carrier_maps(graph)[2].get(source['relation_id'])
    if alias is None:
        return None
    event = next(e for e in graph['events'] if e['event_id'] == source['event_ids'][0])
    staff = bindings_at(graph,event['measure_index'])[event['voice_id']]['display_staff_id']
    return {**alias, 'display_staff_id':staff}


def validate_projection(graph,source=None):
    p=graph.get('view_projection')
    fields={'view_id','source_score_id','source_semantic_sha256','source_part_ids','selected_part_ids',
        'source_staff_numbers','printed_tokens','inherited_control_ids','page_count','kind','written_policy',
        'multi_rest_policy','harmony_policy','ensemble_display'}
    require(type(p) is dict and set(p)==fields and p['kind']=='ensemble_display'
        and p['written_policy']=='written' and p['multi_rest_policy']=='disabled'
        and p['harmony_policy']=='concert_symbols_hidden_on_transposing_written_part'
        and p['inherited_control_ids']==[] and type(p['page_count']) is int and 1<=p['page_count']<=4,
        'ENSEMBLE_DISPLAY_PROJECTION_FIELDS')
    original=deepcopy(graph);original['view_projection']=None
    require(p['source_semantic_sha256']==canonical_digest(original)
        and p['source_score_id']==graph['score_id']
        and p['source_part_ids']==p['selected_part_ids']==[r['part_id'] for r in graph['parts']]
        and p['source_staff_numbers']==[[s['staff_id'],s['number']] for s in graph['staves']],
        'ENSEMBLE_DISPLAY_UNCHANGED_SOURCE')
    if source is not None:require(source==original,'ENSEMBLE_DISPLAY_EXACT_PARENT')
    from .ensemble_context import validate_source
    validate_source(original)
    expected=allocate(original,p['ensemble_display']['selection'])
    require(p['ensemble_display']==expected and p['view_id']==view_id(expected['selection']),
        'ENSEMBLE_DISPLAY_EXACT_PLAN')
    tokens=[{'token_id':f"print_{graph['score_id']}_{p['view_id']}_{m['number']:03d}", 'kind':'measure',
        'source_measure_ids':[m['measure_id']],'source_measure_numbers':[m['number']],
        'source_measure_durations':[m['duration']],
        'source_event_ids':[e['event_id'] for e in graph['events'] if e['measure_index']==m['number']],
        'staff_ids':[s['staff_id'] for s in graph['staves']],'duration':m['duration']} for m in graph['measures']]
    require(p['printed_tokens']==tokens,'ENSEMBLE_DISPLAY_PRINT_TOKENS')
    return p


def validated_omitted_events(graph, pages, engraving=None):
    """Source-only silence, never credited as printed rest or note geometry."""
    from score_data_generator.notation.ensemble_display import selected
    if selected(graph) is None:
        return frozenset()
    omitted = set()
    for page in pages:
        layout = engraving if engraving is not None else page.get('engraving')
        if hasattr(layout, 'as_mapping'):
            layout = layout.as_mapping()
        require(type(layout) is dict, 'ENSEMBLE_OBSERVATION_ENGRAVING_REQUIRED')
        validate_links(graph, page['visual_truth'], page['alignment'], layout)
        omitted.update(page['visual_truth']['ensemble_display']['omitted_empty_staff_event_ids'])
    return frozenset(omitted)


def validate_links(graph,visual,alignment,engraving):
    from score_data_generator.notation.ensemble_display import labels,system_topology,carrier_maps,bindings_at,selected
    from .grouped_graph import _geometry_projection
    if selected(graph) is None:
        require('ensemble_display' not in visual and 'ensemble_display' not in alignment,'ENSEMBLE_UNREQUESTED_PRINT_ALLOCATION')
        return
    validate_projection(graph)
    systems=[s for s in engraving['systems'] if s['page_number']==visual['page_no']]
    numbers={n for s in systems for n in s['measure_numbers']}
    actual=visual.get('ensemble_display');aligned=alignment.get('ensemble_display')
    require(type(actual) is dict and set(actual)=={'labels','omitted_empty_staff_event_ids','omission_policy'}
        and actual['omission_policy']=='source_rests_preserved_without_fabricated_geometry'
        and _geometry_projection(actual,visual['coordinate_space'])==_geometry_projection(aligned,'CLEAN_PX'),
        'ENSEMBLE_PRINT_ALLOCATION_BINDING')
    if visual['coordinate_space']=='CLEAN_PX':require(actual==aligned,'ENSEMBLE_CLEAN_ALLOCATION_BINDING')
    expected=[r for r in labels(graph) if r['measure_index'] in numbers]
    require(len(actual['labels'])==len(expected),'ENSEMBLE_MODE_LABEL_COUNT')
    regions={r['region_id']:r for r in visual['text_regions']}
    for row,want in zip(actual['labels'],expected,strict=True):
        require(all(row.get(k)==v for k,v in want.items()) and row.get('source_alignment')=='PASSED'
            and row.get('source_svg_id')==want['label_id'] and row.get('text_region_id') in regions,
            'ENSEMBLE_MODE_LABEL_SOURCE')
        region=regions[row['text_region_id']]
        staff=next(s['number'] for s in graph['staves'] if s['staff_id']==want['display_staff_id'])
        require(region['text']==want['text'] and region['source_svg_id']==want['label_id']
            and row['native_attributes']=={'type':'ensemble_display_mode','staff':str(staff),'tstamp':'1'}
            and row['shape_numbers']==region['source_shape_numbers'] and row['shape_numbers']
            and row['geometry']['kind']!='NOT_COMPUTED','ENSEMBLE_MODE_LABEL_ACTUAL_CARRIER')
    omitted=[e for s in systems for e in system_topology(graph,s['measure_numbers'])['omitted_event_ids']]
    require(actual['omitted_empty_staff_event_ids']==omitted,'ENSEMBLE_EMPTY_STAFF_SOURCE_REST_INVENTORY')
    emap,nmap,rmap=carrier_maps(graph)
    from .sustain_carriers import expectation as sustain_expectation, validate_links as validate_sustain
    from score_data_generator.notation.sustain_carriers import carrier_maps as sustain_maps
    validate_sustain(graph,engraving,visual,alignment)
    _,sustain_notes=sustain_maps(sustain_expectation(graph,engraving))
    events={e['event_id']:e for e in graph['events']}
    notes={n['note_id']:e for e in graph['events'] for n in e['notes']}
    controls = {c['control_id']: c for c in graph.get('notation_controls', ())}
    relations = {r['relation_id']: r for r in visual['relations']}
    shared_fragments = {}
    for source in graph['relations']:
        want = fragment_expectation(graph, source)
        if want is None:
            continue
        local = [events[i]['measure_index'] for i in source['event_ids']]
        if not any(min(local) <= n <= max(local) for n in numbers):
            continue
        row = relations.get(source['relation_id'])
        require(row is not None and row['fragments'], 'ENSEMBLE_RELATION_SOURCE_COVERAGE')
        for fragment in row['fragments']:
            require(fragment.get('source_svg_id') == want['carrier_id']
                and fragment.get('source_relation_ids') == want['source_ids']
                and fragment.get('display_staff_id') == want['display_staff_id'],
                'ENSEMBLE_RELATION_CARRIER_BINDING')
            key = (want['carrier_id'], fragment['system_id'])
            physical = {k:fragment.get(k) for k in ('shape_numbers','geometry')}
            require(key not in shared_fragments or shared_fragments[key] == physical,
                'ENSEMBLE_RELATION_SHARED_GEOMETRY')
            shared_fragments[key] = physical
    for identity, control in controls.items():
        local = [events[i]['measure_index'] for i in control['event_ids']]
        if not any(min(local) <= n <= max(local) for n in numbers):
            continue
        want = control_expectation(graph, control)
        row = relations.get(identity)
        require(row is not None and row['fragments'], 'ENSEMBLE_CONTROL_SOURCE_COVERAGE')
        aliases = want['source_control_ids'] if len(want['source_control_ids']) > 1 else None
        for fragment in row['fragments']:
            require(fragment.get('source_svg_id') == want['carrier_id']
                and fragment.get('source_relation_ids') == aliases
                and fragment.get('display_staff_id') == want['display_staff_id'],
                'ENSEMBLE_CONTROL_CARRIER_BINDING')
            key = (want['carrier_id'], fragment['system_id'])
            physical = {k: fragment.get(k) for k in ('shape_numbers', 'geometry',
                'observed_glyphs', 'actual_attachment', 'actual_attributes')}
            require(key not in shared_fragments or shared_fragments[key] == physical,
                'ENSEMBLE_CONTROL_SHARED_GEOMETRY')
            shared_fragments[key] = physical
    links = {row['visual_id']: row for row in alignment['links']}
    require(len(links) == len(alignment['links']), 'ENSEMBLE_ALIGNMENT_DUPLICATE_VISUAL_ID')
    present=set();tones=set()
    for obj in visual['objects']:
        ids=obj['semantic_event_ids'];leaves=obj['tone_ids']
        if not ids:continue
        expected_bindings=[{k:events[i][k] for k in ('event_id','voice_id','semantic_staff_id','display_staff_id')} for i in ids]
        require(obj.get('source_owner_bindings')==expected_bindings
            and links.get(obj['visual_id'], {}).get('source_owner_bindings') == expected_bindings,
            'ENSEMBLE_PRINT_PLURAL_OWNER_BINDINGS')
        first=events[ids[0]]
        binding=bindings_at(graph,first['measure_index'])[first['voice_id']]
        require(obj['display_staff_id']==binding['display_staff_id'] and not set(ids)&set(omitted),
            'ENSEMBLE_PRINT_ROUTED_STAFF')
        matched = [controls[i] for i in obj['relation_ids'] if i in controls]
        if matched:
            want = control_expectation(graph, matched[0])
            require({c['control_id'] for c in matched} == set(want['source_control_ids'])
                and ids == want['semantic_event_ids'] and leaves == want['tone_ids']
                and obj['source_owner_bindings'] == want['source_owner_bindings']
                and all(obj.get(k) == v for k, v in want['owner'].items()),
                'ENSEMBLE_CONTROL_PLURAL_SOURCE_OWNERS')
        if obj['class_key'].startswith('notehead_'):
            require(leaves,'ENSEMBLE_PRINT_NOTEHEAD_OWNER')
            expected_notes=_note_members(leaves[0],nmap,sustain_notes)
            require(leaves==expected_notes and ids==list(dict.fromkeys(notes[n]['event_id'] for n in expected_notes)),
                'ENSEMBLE_PRINT_NOTEHEAD_PLURAL_MEMBERSHIP')
            tones.update(leaves);present.update(ids)
        elif obj['class_key'].startswith('rest_'):
            require(ids==(emap[ids[0]]['event_ids'] if ids[0] in emap else [ids[0]]),'ENSEMBLE_PRINT_REST_OWNERS')
            present.update(ids)
    expected_events={e['event_id'] for e in graph['events'] if e['measure_index'] in numbers}
    require(present==expected_events-set(omitted) and tones=={n for n,e in notes.items() if e['measure_index'] in numbers},
        'ENSEMBLE_PRINT_FULL_OWNER_COVERAGE')


def _note_members(identity, simultaneous, sequential):
    """Compose independently checked time-chain and shared-stem ownership."""
    timed=sequential.get(identity,{'note_ids':[identity]})['note_ids']
    return list(dict.fromkeys(n for member in timed
        for n in simultaneous.get(member,{'note_ids':[member]})['note_ids']))
