"""Literal native touch glyphs bound to an existing leaf, never a new event."""
from .semantic_join import source_id, codepoint


def validate_carriers(index, source, actual, page_measures):
    rows=source.get("instrument_techniques",{}).get("harmonics",[])
    events={e["event_id"]:e for e in source["events"]}
    result={}
    for r in rows:
        e=events[r["event_id"]]
        if e["measure_index"] not in page_measures:continue
        identity=r["control_id"]+"_touch";node=actual.get(identity)
        if node is None or node.get("data-type")!="harmonic-touch-reference" or node.get("data-corresp")!="#"+r["note_id"]:
            raise ValueError("HARMONIC_ACTUAL_TOUCH_OWNER")
        p=r["touch_pitch"]
        if node.get("data-pname")!=p["step"] or int(node.get("data-oct","-1"))!=p["octave"] or node.get("data-head.shape")!="diamond":
            raise ValueError("HARMONIC_ACTUAL_TOUCH_PITCH")
        if source.get('tablature',{}).get('view_kind')=='tablature':
            if (source_id(index.ancestor(node,'tabGrp'))!=e['event_id']+'_tab_group'
                    or node.get('data-harmonic-backend')!='source-owned-tab-harmonic-reference-v1'):
                raise ValueError('TAB_HARMONIC_ACTUAL_FRET_OWNER')
            shapes=[s for s in index.descendant_shapes(node) if codepoint(s.element)=='E0DB']
            if len(shapes)!=1:raise ValueError('TAB_HARMONIC_ACTUAL_DIAMOND_REQUIRED')
            result[identity]={'source':r,'event':e,'shape_number':shapes[0].shape_number}
            continue
        if source_id(index.ancestor(node,"chord"))!="harmonic_chord_"+e["event_id"]:
            raise ValueError("HARMONIC_ACTUAL_CHORD_OWNER")
        from .semantic_join import _note
        _note(index,node,{"note_id":identity,"written_pitch":p,
            "visible_accidental":{-2:"ff",-1:"f",0:"n",1:"s",2:"ss"}[p["alter"]],"ottava_octaves":0})
        shapes=[s for s in index.descendant_shapes(node) if codepoint(s.element) in {"E0D9","E0DB","E0DD"}]
        if len(shapes)!=1:raise ValueError("HARMONIC_ACTUAL_DIAMOND_REQUIRED")
        result[identity]={"source":r,"event":e,"shape_number":shapes[0].shape_number}
    return result


def event_carrier(index, joined, identity):
    """Return the validated native wrapper for a source note or chord event.

    Touch notes are notation references, not additional relation members.
    Source chord leaves need not share their encompassing event ID.
    """
    rows = [row for row in joined.get("harmonic_join", {}).values()
            if row["event"]["event_id"] == identity]
    if not rows or identity in joined.get("tab_event_carriers", {}):
        return None
    source = rows[0]["event"]
    actual = joined["actual"]
    wrapper = actual.get("harmonic_chord_" + identity)
    if (any(row["event"] != source for row in rows)
            or source.get("kind") not in {"note", "chord"}
            or not source.get("notes")
            or wrapper is None
            or source_id(wrapper) != "harmonic_chord_" + identity
            or "chord" not in wrapper.get("class", "").split()
            or wrapper.get("data-type") != "harmonic-base-and-touch"
            or wrapper.get("data-corresp") != "#" + identity):
        raise ValueError("BEAM_HARMONIC_STEM_OWNER")
    for leaf in source["notes"]:
        node = actual.get(leaf["note_id"])
        if node is None or index.ancestor(node, "chord") is not wrapper:
            raise ValueError("BEAM_HARMONIC_STEM_OWNER")
    return wrapper
