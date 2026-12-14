"""Source-owned auxiliary native staves; spacers are print carriers, not rests."""
from dataclasses import replace
from fractions import Fraction

from score_data_generator.core.notation import active_state
from score_data_generator.core.score_features import NotationFeatures
from score_data_generator.notation.ossia import printed_windows


def apply_ossia_staves(root, score, engraving, node):
    rows = printed_windows(score)
    if not rows:
        return
    from .general import _EventWriter, _key
    definition = next(root.iter('scoreDef'))
    body_group = next(c for c in definition if c.tag == 'staffGrp')
    definition.remove(body_group)
    container_id='ossia_auxiliary_container_'+score.score_id
    root_group=node(definition,'staffGrp',container_id,{'bar.thru':'false'})
    node(root_group,'grpSym',container_id+'_symbol',{'symbol':'none','type':container_id})
    root_group.append(body_group)
    measure_nodes = {int(m.get('n')): m for m in root.iter('measure')}
    for row in rows:
        w, a = row['window'], row['alternative']
        typed = next(x for x in score.ossia_plan.windows if x.window_id == w['window_id'])
        alt = next(x for x in typed.alternatives if x.alternative_id == a['alternative_id'])
        # Reuse the ordinary duration, accidental, beam and note serializer.
        # This ephemeral print context is not stored as a new source/player.
        excerpt = replace(score, events=alt.events, relations=alt.relations, ossia_plan=None,
            notation=NotationFeatures(), piano_display_plan=None, piano_hand_plan=None,
            fingering_plan=None)
        writer = _EventWriter(excerpt)
        group_id = f"ossia_{w['window_id']}_{a['alternative_id']}_staffgrp"
        group = node(root_group, 'staffGrp', group_id, {'bar.thru':'false'})
        # A partial alternative does not reserve a full-system brace in bars
        # where its auxiliary staves are absent.
        node(group, 'grpSym', group_id + '_symbol', {'symbol':'none','type':group_id})
        root_group.remove(group)
        host_number = next(s.number for s in score.staves if s.staff_id == row['staves'][0]['host_staff_id'])
        owning = next((g for g in root_group if any(s.tag == 'staffDef' and s.get('n') == str(host_number)
            for s in g.iter())), None)
        offset = list(root_group).index(owning) if owning is not None else 0
        root_group.insert(offset + (row['placement'] == 'below'), group)
        for staff in row['staves']:
            state = active_state(score, staff['host_staff_id'], w['start']['measure'], Fraction(*w['start']['onset']))
            node(group, 'staffDef', staff['display_staff_id'] + '_definition',
                {'n':staff['number'], 'lines':5, 'scale':'70%', 'clef.shape':state.clef_shape,
                 'clef.line':state.clef_line, 'key.sig':_key(state.key_fifths), 'meter.visible':'false',
                 'trans.semi':state.transposition_semitones, 'trans.diat':state.transposition_diatonic})
            writer.staff_numbers[staff['host_staff_id']] = staff['number']
        for measure in score.measures:
            m = measure_nodes[measure.number]
            for staff in row['staves']:
                stem = f"{staff['display_staff_id']}_{a['alternative_id']}_m{measure.number:03d}"
                events = tuple(e for e in alt.events if e.measure_index == measure.number
                    and e.semantic_staff_id == staff['host_staff_id'])
                s = node(m, 'staff', stem, {'n':staff['number'], 'type':'ossia',
                    'visible': None if events else 'false'})
                if not events:
                    layer = node(s, 'layer', stem + '_spacer_layer', {'n':1})
                    node(layer, 'mSpace', stem + '_spacer')
                    continue
                local_voices = [v for v in score.voices if v.voice_id in w['host_voice_ids']
                    and v.semantic_staff_id == staff['host_staff_id']]
                for voice in local_voices:
                    layer = node(s, 'layer', stem + '_' + voice.voice_id, {'n':voice.number})
                    local = tuple(sorted((e for e in events if e.voice_id == voice.voice_id), key=lambda e:e.onset))
                    if local[0].onset:
                        _spaces(layer, local[0].onset, stem + '_before_' + voice.voice_id, node)
                    if (voice == local_voices[0] and measure.number == w['start']['measure']
                            and measure.number not in {system.measure_numbers[0] for system in engraving.systems}):
                        state = active_state(score, staff['host_staff_id'], measure.number, local[0].onset)
                        node(layer, 'clef', stem + '_entry_clef', {'shape':state.clef_shape, 'line':state.clef_line})
                        node(layer, 'keySig', stem + '_entry_key', {'sig':_key(state.key_fifths)})
                    writer.sequence(layer, local)
                    cursor = local[-1].onset + local[-1].duration
                    if cursor < measure.duration:
                        _spaces(layer, measure.duration - cursor, stem + '_after_' + voice.voice_id, node)
        by_id = {e.event_id:e for e in alt.events}
        numbers = {s['host_staff_id']:s['number'] for s in row['staves']}
        for rel in alt.relations:
            if rel.kind not in {'tie','slur'}:
                continue
            first = by_id[rel.event_ids[0]]
            refs = rel.note_ids if rel.kind == 'tie' else rel.event_ids
            node(measure_nodes[first.measure_index], rel.kind, rel.relation_id,
                {'startid':'#'+refs[0], 'endid':'#'+refs[-1], 'staff':numbers[rel.staff_id],
                 'curvedir':rel.value})
        first = min(alt.events, key=lambda e:(e.measure_index,e.onset))
        node(measure_nodes[first.measure_index], 'dir', f"ossia_{w['window_id']}_{a['alternative_id']}_label",
            {'startid':'#'+first.event_id, 'staff':numbers[first.semantic_staff_id], 'place':'above'}, text=alt.label)


def _spaces(layer, duration, prefix, node):
    """Exact binary print spacers; they never enter semantic events."""
    left = duration
    for base in (1,2,4,8,16,32,64):
        while left >= Fraction(1,base):
            node(layer, 'space', prefix + '_' + str(base) + '_' + str(left.numerator),
                {'dur':base, 'type':'ossia-layout-spacer'})
            left -= Fraction(1,base)
    if left:
        raise ValueError('OSSIA_PRINT_SPACER_UNREPRESENTABLE')
