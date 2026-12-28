"""Pinned modern TAB using MEI tab.guitar, with stable source leaf carriers."""


def _spelling(midi):
    step, alter = (("c", 0), ("c", 1), ("d", 0), ("e", -1), ("e", 0), ("f", 0),
        ("f", 1), ("g", 0), ("a", -1), ("a", 0), ("b", -1), ("b", 0))[midi % 12]
    return step, alter, midi // 12 - 1


def tab_staff_definition(parent, score, staff, state, node):
    setup = next(s for s in score.musical.tablature.setups if s.part_id == staff.part_id)
    definition = node(parent, "staffDef", state.state_id,
        {"n": staff.number, "lines": len(setup.open_midi), "notationtype": "tab.guitar"})
    tuning = node(definition, "tuning")
    for number, opened in enumerate(setup.open_midi, 1):
        step, alter, octave = _spelling(opened + setup.capo_fret)
        node(tuning, "course", attrs={"n": number, "pname": step, "oct": octave,
            "accid": {-1: "f", 0: None, 1: "s"}[alter]})
    return definition


def tab_event(parent, score, event, node, *, breaksec):
    if event.kind == "mrest":
        node(parent, "mRest", event.event_id)
        return
    duration = event.notated_duration
    group = node(parent, "tabGrp", event.event_id + "_tab_group",
        {"dur": duration.base, "dots": duration.dots or None, "corresp": "#" + event.event_id,
         "breaksec": breaksec})
    node(group, "tabDurSym", event.event_id + "_tab_duration")
    rows = {r.note_id: r for r in score.musical.tablature.assignments}
    for note in event.notes:
        row = rows[note.note_id]
        node(group, "note", note.note_id, {"tab.course": row.string_number, "tab.fret": row.fret})
    from score_data_generator.notation.harmonics import bindings
    for r in bindings(score):
        if r.event_id==event.event_id:
            node(group,'annot',r.control_id+'_touch',{'type':'harmonic-touch-reference',
                'corresp':'#'+r.note_id,'pname':r.touch_pitch.step,'oct':r.touch_pitch.octave,
                'accid':{-2:'ff',-1:'f',0:'n',1:'s',2:'ss'}[r.touch_pitch.alter]})
    if event.kind == "rest":
        node(group, "rest", event.event_id + "_tab_rest")


def apply_rest_lanes(root, score, engraving):
    from score_data_generator.notation.tab_rest_placement import native_hints, POLICY
    hints = native_hints(score, engraving)
    if not hints:
        return
    nodes = {}
    for node in root.iter():
        identity = node.get('xml:id', node.get('{http://www.w3.org/XML/1998/namespace}id', ''))
        if identity.endswith('_tab_rest') and identity[:-9] in hints:
            key = identity[:-9]
            if key in nodes or node.tag.rsplit('}', 1)[-1] != 'rest':
                raise ValueError('TAB_REST_NATIVE_MEI_OWNER')
            nodes[key] = node
    if set(nodes) != set(hints):
        raise ValueError('TAB_REST_NATIVE_MEI_MISSING')
    for key, loc in hints.items():
        if any(name in nodes[key].attrib for name in ('loc', 'type')):
            raise ValueError('TAB_REST_NATIVE_AUTHORITY_CONFLICT')
        nodes[key].set('loc', str(loc))
        nodes[key].set('type', POLICY)
