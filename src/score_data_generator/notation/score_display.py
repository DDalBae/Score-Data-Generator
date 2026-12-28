"""Explicit score-view display topology; semantic part ownership is unchanged.

This module accepts wire mappings and uses only the standard library, so the
same declared projection is visible to rendering and portable readers.
"""
from copy import deepcopy


def compact(graph):
    return (graph.get("view_projection") or {}).get("kind") == "compact_satb"


def staff_aliases(graph):
    if not compact(graph):
        return {s["staff_id"]: s["staff_id"] for s in graph["staves"]}
    return {identity: row["staff_id"] for row in graph["view_projection"]["display_staves"]
        for identity in row["semantic_staff_ids"]}


def compact_voice_staves(graph):
    """Only four original SATB owners may share these two display surfaces."""
    if not compact(graph):
        return None
    parts, staves, voices = graph['parts'], graph['staves'], graph['voices']
    if (graph['family'] != 'choir_satb_open'
            or [p['instrument_id'] for p in parts] != ['voice_soprano', 'voice_alto', 'voice_tenor', 'voice_bass']
            or len(staves) != 4 or len(voices) != 4):
        raise ValueError('COMPACT_SATB_SEMANTIC_TOPOLOGY')
    expected = {voice['voice_id']: staves[i // 2 * 2]['staff_id'] for i, voice in enumerate(voices)}
    if any(voice['semantic_staff_id'] != staff['staff_id'] or voice['part_id'] != staff['part_id']
           or staff['part_id'] != part['part_id']
           for voice, staff, part in zip(voices, staves, parts, strict=True)):
        raise ValueError('COMPACT_SATB_SOURCE_VOICE_PARTS')
    if {i: v['display_staff_id'] for i, v in voice_bindings(graph).items()} != expected:
        raise ValueError('COMPACT_SATB_EXACT_DISPLAY_BINDINGS')
    return expected


def cross_staff_event_ids(graph):
    """Return routed events relative to the voice's home display staff in this view."""
    homes = compact_voice_staves(graph)
    if homes is not None:
        if any(e['voice_id'] not in homes or e['display_staff_id'] != homes[e['voice_id']]
               for e in graph['events']):
            raise ValueError('COMPACT_SATB_EVENT_DISPLAY_BINDING')
        return []
    return [e['event_id'] for e in graph['events'] if e['display_staff_id'] != e['semantic_staff_id']]


def display_part_matches(event, staves, compact_staves):
    if compact_staves is not None:
        return compact_staves.get(event['voice_id']) == event['display_staff_id']
    return staves[event['display_staff_id']]['part_id'] == staves[event['semantic_staff_id']]['part_id']


def compact_attachment_plan(graph, resolver):
    """Select on the original four voices before projecting the resulting carriers."""
    from score_data_generator.dataset.compact_satb import validate_compact_source
    source = validate_compact_source(graph)
    result = resolver(source)
    aliases = staff_aliases(graph)
    return {**result, 'controls': [dict(c, staff_id=aliases[c['staff_id']]) for c in result['controls']]}


def display_staves(graph):
    if not compact(graph):
        return graph["staves"]
    sources = {s["staff_id"]: s for s in graph["staves"]}
    return [{**sources[r["staff_id"]], "number": r["number"]}
        for r in graph["view_projection"]["display_staves"]]


def staff_numbers(graph):
    numbers = {s["staff_id"]: s["number"] for s in display_staves(graph)}
    return {identity: numbers[display] for identity, display in staff_aliases(graph).items()}


def voice_bindings(graph):
    if compact(graph):
        return {r["voice_id"]: r for r in graph["view_projection"]["voice_bindings"]}
    return {v["voice_id"]: {"voice_id": v["voice_id"], "display_staff_id": v["semantic_staff_id"],
        "layer_number": v["number"], "stem_direction": v["stem_direction"]}
        for v in graph["voices"]}


def piano_rest_lines(graph):
    """Place rests of the reversed pair on opposite staff lines, keeping layer IDs.

    MEI numbers a five-line staff from 0 at the bottom to 8 at the top.
    Lower piano bass is layer one with stems down. Native default lanes
    assume layer one points up and put layer two rests in the bass flags.
    """
    from .phrase_texture import has_inner_staff_pair
    if not has_inner_staff_pair((graph.get('polyphony') or {}).get('policy')):
        return {}
    paired = {v['role']: v for v in graph['voices'] if v['role'] in {'support', 'bass'}}
    if set(paired) != {'bass', 'support'}:
        raise ValueError('PIANO_INNER_REST_VOICES')
    bass, inner = paired['bass'], paired['support']
    staff_id = bass['semantic_staff_id']
    if (inner['semantic_staff_id'] != staff_id or
            (bass['number'], bass['stem_direction'], inner['number'], inner['stem_direction'])
            != (1, 'down', 2, 'up')):
        raise ValueError('PIANO_INNER_REST_VOICES')
    staff = next(s for s in graph['staves'] if s['staff_id'] == staff_id)
    return {bass['voice_id']: 0, inner['voice_id']: 2 * (staff['line_count'] - 1)}


def compact_staff_labels(graph):
    """Pair the four source parts on their two declared physical staff surfaces."""
    if not compact(graph):
        return {}
    compact_voice_staves(graph)
    root = next(g for g in graph["staff_groups"] if g["parent_group_id"] is None)
    groups = {g["staff_ids"][0]: g for g in graph["staff_groups"]
              if len(g["staff_ids"]) == 1 and not g["child_group_ids"]}
    surfaces = graph["view_projection"]["display_staves"]
    if len(surfaces) != 2:
        raise ValueError("COMPACT_SATB_LABEL_SURFACES")
    result = {}
    for i, surface in enumerate(surfaces):
        indices = range(2*i, 2*i+2)
        staff_ids = [graph["staves"][j]["staff_id"] for j in indices]
        if (surface["staff_id"] != staff_ids[0] or surface["number"] != i+1
                or surface["semantic_staff_ids"] != staff_ids or any(s not in groups for s in staff_ids)):
            raise ValueError("COMPACT_SATB_LABEL_SURFACES")
        members = [groups[s] for s in staff_ids]
        key = root["group_id"] + "_display_" + surface["staff_id"]
        result[key] = {
            "label": " / ".join(g["label"] for g in members),
            "abbreviation": " / ".join(g["abbreviation"] for g in members),
            "owners": {"display_staff_id": surface["staff_id"], "semantic_staff_ids": staff_ids,
                       "part_ids": [graph["parts"][j]["part_id"] for j in indices],
                       "voice_ids": [graph["voices"][j]["voice_id"] for j in indices],
                       "group_ids": [g["group_id"] for g in members]}}
    return result


def display_groups(graph, *, part_label_display=None):
    if (part_label_display is not None and graph.get('percussion_groove') is not None
            and not graph.get('staff_groups')):
        # Solo kit scores have no semantic group. The enclosing staffGrp
        # already required by MEI is their sole display-level label owner.
        parts, staves = graph['parts'], graph['staves']
        if (len(parts) != 1 or len(staves) != 1
                or staves[0]['part_id'] != parts[0]['part_id']):
            raise ValueError('GROOVE_LABEL_DISPLAY_OWNERSHIP')
        part = parts[0]
        return [dict(group_id=f"staffgrp_{graph['score_id']}_{part['part_id']}",
                     parent_group_id=None, staff_ids=[staves[0]['staff_id']],
                     child_group_ids=[], symbol='none', bar_thru=False, role='part',
                     label=part['label'], abbreviation=part['abbreviation'])]
    if not compact(graph):
        return graph["staff_groups"]
    root = next(g for g in graph["staff_groups"] if g["parent_group_id"] is None)
    if part_label_display is not None:
        pairs = compact_staff_labels(graph)
        projected = {**root, "staff_ids": [], "child_group_ids": list(pairs),
                     "symbol": "bracket", "bar_thru": False}
        leaves = [{"group_id": key, "parent_group_id": root["group_id"],
                   "staff_ids": [pair["owners"]["display_staff_id"]], "child_group_ids": [],
                   "label": pair["label"], "abbreviation": pair["abbreviation"],
                   "role": "compact_staff", "symbol": "none", "bar_thru": False}
                  for key, pair in pairs.items()]
        return [projected, *leaves]
    return [{**deepcopy(root), "staff_ids": [s["staff_id"] for s in display_staves(graph)],
        "child_group_ids": [], "symbol": "bracket", "bar_thru": False}]
