"""Reference-only MEI carriers over actual local bars and shared pulses.

The irregular native measure is an output window, never a source measure.
Native inline barLine elements carry the part's actual local bar identities.
"""
from xml.etree import ElementTree as ET
from score_data_generator.core.temporal import (validate_document, FreeEvent, FreeRegionAnchor,
    event_region, event_part, region_notation_length, is_free, is_part_clock, bar_display_id)


def write(score, engraving):
    from .general import _node, _key, _EventWriter
    score.validate();validate_document(score, engraving)
    domain, doc = score.temporal_domain, engraving.temporal_document
    root = ET.Element("mei", {"xmlns": "http://www.music-encoding.org/ns/mei", "meiversion": "5.0"})
    description = _node(_node(root, "meiHead"), "fileDesc")
    _node(_node(description, "titleStmt"), "title", text="Synthetic independent local bars")
    _node(_node(description, "pubStmt"), "p", text="Single source with referenced temporal render windows")
    document = _node(_node(_node(_node(root, "music"), "body"), "mdiv", "mdiv_" + score.score_id), "score", "score_" + score.score_id)
    definition = _node(document, "scoreDef", "scoredef_" + score.score_id)
    group = _node(definition, "staffGrp", "staffgrp_" + score.score_id, {"symbol": "brace" if len(score.parts)==1 else "bracket", "bar.thru": "false"})
    selected = [s for s in score.staves if s.part_id in doc.selected_part_ids]
    # Verovio's timestamp resolver uses the carrier's last staff-definition
    # denominator even when a control has a staff attribute. This is a print
    # carrier unit, not an additional musical meter or time authority.
    carrier_unit = next(b.meter_unit for b in domain.local_bars if b.part_id == selected[-1].part_id)
    for staff in selected:
        state = next(s for s in score.state_timeline if s.staff_id == staff.staff_id)
        bar = next(b for b in domain.local_bars if b.part_id == staff.part_id)
        part = next(p for p in score.parts if p.part_id == staff.part_id)
        sd = _node(group, "staffDef", state.state_id, {"n": staff.number, "lines": staff.line_count,
            "clef.shape": state.clef_shape, "clef.line": state.clef_line,
            "key.sig": _key(state.key_fifths), "meter.count": bar.meter_count, "meter.unit": bar.meter_unit,
            "trans.semi": part.transposition_semitones, "trans.diat": part.transposition_diatonic})
        if staff==next(s for s in selected if s.part_id==part.part_id):
            _node(sd, "label", "label_" + part.part_id, text=part.label)
            _node(sd, "labelAbbr", "abbr_" + part.part_id, text=part.abbreviation)
    section = _node(document, "section", "section_" + score.score_id)
    writer = _EventWriter(score)
    by_bar = {b.local_bar_id: sorted((e for e in score.events if not isinstance(e,FreeEvent)
        and e.anchor.local_bar_id == b.local_bar_id), key=lambda e:e.anchor.onset) for b in domain.local_bars}
    events = {e.event_id:e for e in score.events}
    prior_page = 1
    for window, region in zip(doc.windows, domain.regions):
        if window.system_number > 1:
            _node(section, "pb" if window.page_number != prior_page else "sb", window.window_id + "_break")
        prior_page = window.page_number
        if is_free(score) and window.system_number>1:
            change=_node(section,'scoreDef',window.window_id+'_meter_visibility')
            definitions=_node(change,'staffGrp')
            for staff in selected:
                bar=next(b for b in domain.local_bars if b.part_id==staff.part_id)
                changed=_node(definitions,'staffDef',window.window_id+'_meter_'+staff.staff_id,{'n':staff.number})
                _node(changed,'meterSig',window.window_id+'_meter_sig_'+staff.staff_id,
                    {'count':bar.meter_count,'unit':bar.meter_unit,'visible':'false' if region.kind=='free' else 'true'})
        carrier = _node(section, "measure", window.window_id, {"metcon": "false", "n": window.system_number,
            "label": "", "type": "LAYOUT_ONLY_render_window", "corresp": "#" + region.region_id})
        # Suppress the native carrier ordinal. Actual musical local numbers
        # below each staff remain explicit source-owned directions.
        _node(carrier,"mNum",window.window_id+"_nonmusical_number",text=" ")
        selected_events = set()
        for staff in selected:
            staff_node=_node(carrier,"staff",window.window_id+"_"+staff.staff_id,{'n':staff.number})
            staff_voices=[v for v in score.voices if v.semantic_staff_id==staff.staff_id]
            bars = [b for b in domain.local_bars if b.region_id == region.region_id and b.part_id == staff.part_id]
            for vi,voice in enumerate(staff_voices):
                layer=_node(staff_node,'layer',window.window_id+'_'+voice.voice_id,{'n':voice.number})
                if region.kind=='free':
                    local=[e for e in score.events if isinstance(e,FreeEvent) and e.voice_id==voice.voice_id]
                    if local:
                        writer.sequence(layer,local);selected_events.update(e.event_id for e in local)
                    else:
                        from score_data_generator.core.music_types import binary_durations
                        for j,duration in enumerate(binary_durations(region_notation_length(score,region))):
                            _node(layer,'space',f'{window.window_id}_{voice.voice_id}_space{j}',
                                {'dur':duration.base,'dots':duration.dots or None,'type':'LAYOUT_ONLY_wait_carrier'})
                        wait=next(w for w in domain.waits if w.voice_id==voice.voice_id)
                        _node(carrier,'dir',wait.instruction_id,{'tstamp':1,'staff':staff.number,'place':'below',
                            'type':'wait_until_sync','corresp':'#'+wait.end_sync_id},'wait until S2')
                    continue
                for n,bar in enumerate(bars):
                    local=[e for e in by_bar[bar.local_bar_id] if e.voice_id==voice.voice_id]
                    if n and vi==0:
                        _node(layer,"barLine",bar_display_id(score,bar,staff)+"_start",{'form':'single','corresp':'#'+bar.local_bar_id})
                    writer.sequence(layer,local);selected_events.update(e.event_id for e in local)
            for bar in bars:
                local=[e for e in by_bar[bar.local_bar_id] if e.voice_id==staff_voices[0].voice_id]
                _node(carrier, "dir", bar_display_id(score,bar,staff) + "_number", {"startid":"#" + local[0].event_id,
                    "staff":staff.number, "place":"below", "type":"local_bar_number", "corresp":"#" + bar.local_bar_id}, str(bar.local_number))
            if region.kind=='free':
                first=next((e for e in score.events if isinstance(e,FreeEvent) and e.display_staff_id==staff.staff_id),None)
                anchor={'startid':'#'+first.event_id} if first else {'tstamp':1}
                _node(carrier,'dir',region.region_id+'_instruction_'+staff.staff_id,
                    {**anchor,'staff':staff.number,'place':'above','corresp':'#'+region.region_id},'Cadenza (senza misura)')
            else:
                first=next(e for e in by_bar[bars[0].local_bar_id] if e.voice_id==staff_voices[0].voice_id)
                anchor={'startid':'#'+first.event_id}
            _node(carrier, "reh", region.start_sync_id + "_" + staff.staff_id, {**anchor,
                "staff":staff.number, "place":"above", "corresp":"#" + region.start_sync_id}, "S" + str(window.system_number - 1))
            if is_part_clock(score):
                from score_data_generator.notation.part_tempo import print_controls
                from score_data_generator.notation.metronome import glyphs_for
                _node(carrier,'dir',window.window_id+'_sync_only_'+staff.staff_id,
                    {**anchor,'staff':staff.number,'place':'above','corresp':'#'+region.region_id},'Sync points only')
                for row in print_controls(score,staff.part_id,region.region_id):
                    target=next((e for e in score.events if not isinstance(e,FreeEvent) and e.display_staff_id==staff.staff_id
                        and event_region(score,e).region_id==region.region_id
                        and next(b for b in domain.local_bars if b.local_bar_id==e.anchor.local_bar_id).start+e.anchor.onset==row['quarter_offset']/4),None)
                    at={'startid':'#'+target.event_id} if target else {'tstamp':str(row['quarter_offset']/4*carrier_unit+1)}
                    tempo=_node(carrier,'tempo',row['control_id'],{**at,'staff':staff.number,'place':'above',
                        'mm':row['bpm'],'mm.unit':4,'corresp':' '.join('#'+x for x in row['references'])},row['prefix'])
                    for n,glyph in enumerate(glyphs_for({'beat_unit':4,'beat_dots':0})):
                        beat=_node(tempo,'symbol',row['control_id']+'_beat'+str(n),{'glyph.auth':'smufl','glyph.num':'U+'+glyph})
                    beat.tail=row['suffix']
            elif window.system_number == 1:
                dots=getattr(domain,'tempo_beat_dots',0)
                bpm=domain.quarter_bpm*2//3 if dots else domain.quarter_bpm
                tempo = _node(carrier, "tempo", "tempo_" + staff.staff_id, {"startid":"#" + first.event_id,
                    "staff":staff.number, "place":"above", "mm":bpm, "mm.unit":4,
                    **({'mm.dots':1} if dots else {}), "midi.bpm":domain.quarter_bpm}, "Moderato ")
                from score_data_generator.notation.metronome import glyphs_for
                for n, glyph in enumerate(glyphs_for({"beat_unit": 4, "beat_dots": dots})):
                    beat = _node(tempo, "symbol", "tempo_" + staff.staff_id + "_beat" + str(n),
                        {"glyph.auth":"smufl", "glyph.num":"U+" + glyph})
                beat.tail = " = " + str(bpm)
            if window.system_number == len(doc.windows):
                _node(carrier, "reh", region.end_sync_id + "_" + staff.staff_id, {"tstamp": str(region.duration * carrier_unit + 1),
                    "staff":staff.number,"place":"above","corresp":"#" + region.end_sync_id}, "S"+str(len(domain.regions)))
        for relation in score.relations:
            if relation.kind in ("tie","slur") and set(relation.event_ids) <= selected_events:
                staff = next(s for s in selected if s.staff_id == relation.staff_id)
                _node(carrier, relation.kind, relation.relation_id, {"startid":"#" + relation.note_ids[0],
                    "endid":"#" + relation.note_ids[-1], "staff":staff.number})
    ET.indent(root, space="  ")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root,encoding="unicode") + "\n").encode()
