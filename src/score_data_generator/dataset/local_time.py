"""Independent local-time source and carrier checks; no composer/native imports."""
from fractions import Fraction
from score_data_generator.core.temporal_codec import decode
from score_data_generator.core.temporal import LocalEvent, FreeEvent, FreeRegionAnchor, is_free, is_part_clock, notation_position, event_region, event_part


def validate_source(value):
    score = decode(value, validate=False)
    domain = score.temporal_domain
    free = is_free(score)
    region_count = 3 if free else 2
    if (domain.policy_id not in ("shared-pulse-local-bars-v1", "metrical-free-metrical-v1", 'part-clock-local-bars-v1') or not is_part_clock(score) and domain.quarter_bpm != 96
            or len(domain.regions) != region_count or len(domain.sync_ids) != region_count+1 or len(set(domain.sync_ids)) != region_count+1
            or any(not x for x in domain.sync_ids) or score.accidental_policy != "per_voice_display_staff_octave_bar_v1"
            or score.family not in (("chamber_score", "piano_grand_staff") if free else ("chamber_score",)) or score.split not in {"train", "validation", "test"}
            or not 0 <= score.seed < 2**63 or not 1 <= len(score.events) <= 4096):
        raise ValueError("LOCAL_TIME_SOURCE_POLICY")
    def unique(rows, field):
        result = {getattr(r, field): r for r in rows}
        if len(result) != len(rows) or any(not k for k in result):
            raise ValueError("LOCAL_TIME_DUPLICATE_ID:" + field)
        return result
    parts, staves, voices = (unique(rows, name) for rows, name in (
        (score.parts, "part_id"), (score.staves, "staff_id"), (score.voices, "voice_id")))
    piano = free and score.family == 'piano_grand_staff'
    if (tuple(p.instrument_id for p in score.parts) != (("piano",) if piano else ("flute", "clarinet_bb", "cello"))
            or len(staves) != (2 if piano else 3) or len(voices) != 3
            or tuple(s.number for s in score.staves) != ((1,2) if piano else (1,2,3))):
        raise ValueError("LOCAL_TIME_TOPOLOGY")
    for staff in score.staves:
        if staff.part_id not in parts:raise ValueError('LOCAL_TIME_STAFF_OWNER')
        part=parts[staff.part_id]
        trans = (-2, -1) if part.instrument_id == "clarinet_bb" else (0, 0)
        if (staff.line_count != 5 or (part.transposition_semitones, part.transposition_diatonic) != trans):
            raise ValueError("LOCAL_TIME_PART_TRANSPOSE")
    if [(v.semantic_staff_id,v.number) for v in score.voices] != (
            [(score.staves[0].staff_id,1),(score.staves[0].staff_id,2),(score.staves[1].staff_id,1)] if piano
            else [(s.staff_id,1) for s in score.staves]):raise ValueError('LOCAL_TIME_VOICE_TOPOLOGY')
    regions = unique(domain.regions, "region_id")
    starts, cursor = {}, Fraction(0)
    for n, region in enumerate(domain.regions):
        if ((region.start_sync_id, region.end_sync_id) != domain.sync_ids[n:n+2]
                or region.kind != ('free' if free and n==1 else 'metrical')
                or region.kind=='metrical' and not 0<region.duration<=8):
            raise ValueError("LOCAL_TIME_SYNC_CLOSURE")
        starts[region.region_id] = cursor
        if region.kind=='metrical':cursor += region.duration
    bars = unique(domain.local_bars, "local_bar_id")
    if any(b.part_id not in parts or b.region_id not in regions or regions[b.region_id].kind!='metrical' for b in bars.values()):
        raise ValueError("LOCAL_TIME_BAR_OWNER")
    for part in parts:
        own = [b for b in domain.local_bars if b.part_id == part]
        if not 1 <= len(own) <= 32 or tuple(b.local_number for b in own) != tuple(range(1, len(own)+1)):
            raise ValueError("LOCAL_TIME_BAR_NUMBERS")
        meter = None
        for region in regions.values():
            if region.kind=='free':continue
            cursor = Fraction(0)
            for bar in [b for b in own if b.region_id == region.region_id]:
                current = (bar.meter_count, bar.meter_unit, bar.beat_groups)
                if (bar.meter_count < 1 or bar.meter_unit not in (2, 4, 8) or not bar.beat_groups
                        or any(x <= 0 for x in bar.beat_groups) or sum(bar.beat_groups) != bar.meter_count
                        or bar.start != cursor or bar.duration != Fraction(bar.meter_count, bar.meter_unit)
                        or meter is not None and current != meter):
                    raise ValueError("LOCAL_TIME_BAR_CLOSURE")
                meter = current;cursor += bar.duration
            if cursor != region.duration:
                raise ValueError("LOCAL_TIME_PART_SYNC_DURATION")
            if free and (len([b for b in own if b.region_id==region.region_id])!=4
                    or meter != ((4,4,(1,1,1,1)) if piano else (6,8,(3,3)))):
                raise ValueError('CADENZA_METRICAL_CONTEXT')
    if free:
        region=domain.regions[1]
        solo=score.voices[0] if piano else score.voices[1]
        if (region.solo_voice_id!=solo.voice_id or region.accidental_context!='reset_entry_sequence_memory_reset_reentry_v1'
                or (domain.tempo_beat_unit,domain.tempo_beat_dots)!=(4,0 if piano else 1)):
            raise ValueError('CADENZA_FREE_CONTEXT')
        waits=unique(domain.waits,'instruction_id')
        if len(waits)!=2 or {w.voice_id for w in waits.values()}!=set(voices)-{solo.voice_id}:
            raise ValueError('CADENZA_WAIT_COVERAGE')
        for w in waits.values():
            if (w.kind!='wait_until_sync' or w.region_id!=region.region_id or w.end_sync_id!=region.end_sync_id
                    or w.staff_id!=voices[w.voice_id].semantic_staff_id):raise ValueError('CADENZA_WAIT_OWNER')
        sequence=[e for e in score.events if isinstance(e,FreeEvent)]
        if (not 12<=len(sequence)<=24 or [e.anchor.sequence_index for e in sequence]!=list(range(len(sequence)))
                or not any(e.kind=='rest' for e in sequence)
                or any(e.voice_id!=solo.voice_id or e.anchor.region_id!=region.region_id
                    or e.anchor.kind!='free_region_sequence' or e.tuplet_group_id or e.notated_duration.tuplet_ratio for e in sequence)):
            raise ValueError('CADENZA_SEQUENCE_CONTEXT')
    states = unique(score.state_timeline, "state_id")
    if len(states) != len(staves):
        raise ValueError("LOCAL_TIME_INITIAL_STATES")
    for staff in staves.values():
        own = [s for s in states.values() if s.staff_id == staff.staff_id]
        first = next(b for b in bars.values() if b.part_id == staff.part_id)
        part = parts[staff.part_id]
        if len(own) != 1:
            raise ValueError("LOCAL_TIME_INITIAL_STATE_OWNER")
        state = own[0]
        if (state.anchor.kind != "local_bar_onset" or state.anchor.local_bar_id != first.local_bar_id or state.anchor.onset != 0
                or (state.clef_shape, state.clef_line) != (("F", 4) if part.instrument_id == "cello" or piano and staff.number==2 else ("G", 2))
                or state.key_fifths != (2 if part.instrument_id == "clarinet_bb" else 0)
                or (state.transposition_semitones, state.transposition_diatonic) != (part.transposition_semitones, part.transposition_diatonic)):
            raise ValueError("LOCAL_TIME_INITIAL_STATE_VALUE")
    events = unique(score.events, "event_id")
    unique(score.events, "source_event_id")
    notes = unique([n for e in score.events for n in e.notes], "note_id")
    positions = {}
    for event in score.events:
        nominal=isinstance(event,FreeEvent)
        if (event.voice_id not in voices or nominal and not free
                or not nominal and (event.anchor.kind != "local_bar_onset" or event.anchor.local_bar_id not in bars)):
            raise ValueError("LOCAL_TIME_EVENT_ANCHOR")
        bar = next(b for b in bars.values() if b.part_id==event_part(score,event)) if nominal else bars[event.anchor.local_bar_id]
        voice = voices[event.voice_id]
        if (event.semantic_staff_id != voice.semantic_staff_id or event.display_staff_id != voice.semantic_staff_id
                or staves[voice.semantic_staff_id].part_id != bar.part_id
                or event.kind not in ("note", "rest") or len(event.notes) != (1 if event.kind == "note" else 0)
                or event.notated_duration.base not in (1, 2, 4, 8, 16, 32, 64) or event.notated_duration.dots not in (0, 1, 2)
                or event.notated_duration.tuplet_ratio not in (None, (3, 2))
                or event.duration != event.notated_duration.effective or event.duration <= 0
                or not nominal and (event.anchor.onset < 0 or event.anchor.onset + event.duration > bar.duration) or event.articulations):
            raise ValueError("LOCAL_TIME_EVENT_VALUE")
        positions[event.event_id] = notation_position(score,event) if free else starts[bar.region_id] + bar.start + event.anchor.onset
        for note in event.notes:
            pitch = note.written_pitch
            from score_data_generator.core.instruments import INSTRUMENT_RANGES
            bounds=INSTRUMENT_RANGES[parts[bar.part_id].instrument_id]
            if (pitch.step not in "cdefgab" or len(pitch.step) != 1 or not 0 <= pitch.octave <= 8 or not -2 <= pitch.alter <= 2
                    or note.accidental_display not in ("auto", "force", "cautionary")
                    or note.sounding_midi != pitch.midi + parts[bar.part_id].transposition_semitones
                    or not bounds[0] <= pitch.midi <= bounds[1]
                    or not bounds[2] <= note.sounding_midi <= bounds[3]):
                raise ValueError("LOCAL_TIME_NOTE_PITCH")
    for bar in bars.values():
        for voice in (v for v in voices.values() if staves[v.semantic_staff_id].part_id==bar.part_id):
            local = sorted((e for e in score.events if isinstance(e,LocalEvent) and e.anchor.local_bar_id == bar.local_bar_id
                and e.voice_id==voice.voice_id), key=lambda e: e.anchor.onset)
            cursor = Fraction(0)
            for event in local:
                if event.anchor.onset != cursor:raise ValueError("LOCAL_TIME_EVENT_GAP_OVERLAP")
                cursor += event.duration
            if cursor != bar.duration:raise ValueError("LOCAL_TIME_INCOMPLETE_BAR")
    relations = unique(score.relations, "relation_id")
    for row in relations.values():
        if row.kind not in (("tie","beam","tuplet","slur") if free else ("tie", "beam", "tuplet")) or len(row.event_ids) < 2 or any(e not in events for e in row.event_ids):
            raise ValueError("LOCAL_TIME_RELATION_MEMBERSHIP")
        members = [events[e] for e in row.event_ids]
        if any(e.voice_id != row.voice_id or e.display_staff_id != row.staff_id for e in members):
            raise ValueError("LOCAL_TIME_RELATION_OWNER")
        if any(event_region(score,a)!=event_region(score,b) or
                (notation_position(score,a)[1]+a.duration!=notation_position(score,b)[1] if row.kind!='slur'
                    else notation_position(score,a)[1]>=notation_position(score,b)[1]) for a,b in zip(members,members[1:])):
            raise ValueError("LOCAL_TIME_RELATION_CONTIGUITY")
        if row.kind == "tie":
            if (len(members) != 2 or any(len(e.notes) != 1 for e in members)
                    or row.note_ids != tuple(e.notes[0].note_id for e in members)
                    or members[0].notes[0].written_pitch != members[1].notes[0].written_pitch
                    or members[0].notes[0].sounding_midi != members[1].notes[0].sounding_midi
                    or isinstance(members[0],FreeEvent) or isinstance(members[1],FreeEvent)):
                raise ValueError("LOCAL_TIME_TIE_PITCH_TIME")
        elif row.kind=='slur':
            if len(members)!=2 or any(not e.notes for e in members) or row.note_ids!=tuple(e.notes[0].note_id for e in members):
                raise ValueError('CADENZA_SLUR_ENDPOINTS')
        else:
            if len({e.anchor.region_id if isinstance(e,FreeEvent) else e.anchor.local_bar_id for e in members}) != 1 or any(getattr(e, row.kind + "_group_id") != row.relation_id for e in members):
                raise ValueError("LOCAL_TIME_STRUCTURAL_RELATION")
            if row.kind == "tuplet" and (row.ratio != (3, 2) or any(e.notated_duration.tuplet_ratio != row.ratio for e in members)):
                raise ValueError("LOCAL_TIME_TUPLET_RATIO")
            if row.kind == "beam" and row.beam_levels != tuple(e.notated_duration.beam_level for e in members):
                raise ValueError("LOCAL_TIME_BEAM_LEVELS")
    for event in events.values():
        for kind in ("beam", "tuplet"):
            identity = getattr(event, kind + "_group_id")
            if identity and (identity not in relations or event.event_id not in relations[identity].event_ids):
                raise ValueError("LOCAL_TIME_ORPHAN_GROUP")
    if is_part_clock(score):
        from .part_clock import validate
        validate(score)
    return {"events": len(events), "notes": len(notes), "local_bars": len(bars), "sync_spans": len(regions),
        "part_bar_counts": {p: sum(b.part_id == p for b in bars.values()) for p in parts},
        "positions": positions, "duration": 'UNRESOLVED_FREE_TIME' if free else sum((r.duration for r in regions.values()), Fraction(0))}
