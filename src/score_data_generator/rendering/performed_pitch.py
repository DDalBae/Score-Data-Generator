"""Audit native performed pitch without creating another renderer or pipeline.

Verovio's element MIDI-value API reports gestural note pitch before instrument
transposition. The MIDI stream is the performed-pitch authority. Both are
queried from the already loaded worker-owned toolkit, never from expected data.
https://book.verovio.org/toolkit-reference/output-formats.html#midi
https://book.verovio.org/toolkit-reference/toolkit-methods.html#getmidivaluesforelement
"""

from __future__ import annotations
import base64, hashlib, struct
from collections import defaultdict
from fractions import Fraction
from score_data_generator.core.notation import notation_context
from score_data_generator.core.score import Score


def _variable(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    for _ in range(4):
        if offset >= len(data):
            raise ValueError("TRUNCATED_MIDI_VARIABLE_LENGTH")
        byte = data[offset]
        offset += 1
        value = (value << 7) | (byte & 127)
        if not byte & 128:
            return value, offset
    raise ValueError("INVALID_MIDI_VARIABLE_LENGTH")


def midi_note_events(payload: bytes) -> tuple[int, list[dict[str, int]]]:
    """Parse bounded standard MIDI channel note events, preserving track/tick."""
    if len(payload) < 14 or payload[:4] != b"MThd":
        raise ValueError("INVALID_MIDI_HEADER")
    size = int.from_bytes(payload[4:8], "big")
    if size != 6:
        raise ValueError("UNSUPPORTED_MIDI_HEADER_SIZE")
    format_id, track_count, division = struct.unpack(">HHH", payload[8:14])
    if format_id not in {0, 1} or not 1 <= track_count <= 32 or not 0 < division < 32768:
        raise ValueError("UNSUPPORTED_MIDI_FORMAT")
    offset, events = 14, []
    for track in range(track_count):
        if payload[offset:offset + 4] != b"MTrk" or offset + 8 > len(payload):
            raise ValueError("INVALID_MIDI_TRACK")
        length = int.from_bytes(payload[offset + 4:offset + 8], "big")
        offset += 8
        data = payload[offset:offset + length]
        if len(data) != length:
            raise ValueError("TRUNCATED_MIDI_TRACK")
        offset += length
        cursor, tick, running = 0, 0, None
        while cursor < len(data):
            delta, cursor = _variable(data, cursor)
            tick += delta
            if cursor >= len(data):
                raise ValueError("TRUNCATED_MIDI_EVENT")
            status = data[cursor]
            if status & 128:
                cursor += 1
                if status < 240:
                    running = status
            elif running is not None:
                status = running
            else:
                raise ValueError("MIDI_RUNNING_STATUS_WITHOUT_STATUS")
            if status == 255:
                if cursor >= len(data):
                    raise ValueError("TRUNCATED_MIDI_META")
                cursor += 1
                count, cursor = _variable(data, cursor)
                cursor += count
            elif status in {240, 247}:
                count, cursor = _variable(data, cursor)
                cursor += count
                running = None
            elif 128 <= status <= 239:
                kind, channel = status >> 4, status & 15
                count = 1 if kind in {12, 13} else 2
                values = data[cursor:cursor + count]
                if len(values) != count or any(value & 128 for value in values):
                    raise ValueError("INVALID_MIDI_CHANNEL_EVENT")
                cursor += count
                if kind in {8, 9}:
                    events.append({"track": track, "tick": tick, "channel": channel,
                        "pitch": values[0], "on": int(kind == 9 and values[1] > 0)})
            else:
                raise ValueError("UNSUPPORTED_MIDI_SYSTEM_EVENT")
            if cursor > len(data):
                raise ValueError("TRUNCATED_MIDI_EVENT_BODY")
    if offset != len(payload):
        raise ValueError("TRAILING_MIDI_DATA")
    return division, events


def verify_performed_pitch_evidence(score: Score, midi_payload: bytes,
                                    element_values: dict[str, dict[str, int]], *, pitched_staff_scope=None,
                                    printed_ossia=False) -> dict:
    """Compare native stream attacks and element metadata to typed source truth.

    MIDI quantizes rational tuplets to integer ticks. A maximum one-tick onset
    error is explicit; pitch and attack cardinality have no tolerance. Tie
    continuations have source elements but no second performed attack.
    """
    score.validate()
    if type(printed_ossia) is not bool or (printed_ossia and score.ossia_plan is None):
        raise ValueError("INVALID_PRINTED_OSSIA_MIDI_CONTEXT")
    if pitched_staff_scope is not None:
        if (not score.profile.is_grouped or pitched_staff_scope != frozenset(
                staff.staff_id for staff in score.staves if staff.sound_kind == "pitched")):
            raise ValueError("INVALID_GROUPED_PITCHED_LEAF_SCOPE")
    division, actual_events = midi_note_events(midi_payload)
    starts, cumulative = {}, Fraction(0)
    for measure in score.measures:
        starts[measure.number] = cumulative
        cumulative += measure.duration
    tracks = {staff.staff_id: staff.number for staff in score.staves}
    continuation = {relation.note_ids[1] for relation in score.relations if relation.kind == "tie"}
    expected, actual = defaultdict(list), defaultdict(list)
    note_ids, comparisons = set(), []
    for event in score.events:
        if pitched_staff_scope is not None and event.semantic_staff_id not in pitched_staff_scope:
            continue
        context = notation_context(score, event)
        onset = (starts[event.measure_index] + event.onset) * 4 * division
        for note in event.notes:
            note_ids.add(note.note_id)
            row = element_values.get(note.note_id)
            if type(row) is not dict or set(row) != {"pitch", "time", "duration"}:
                raise ValueError("NATIVE_MIDI_ELEMENT_METADATA_MISSING:" + note.note_id)
            if any(type(row[key]) is not int for key in row) or row["time"] < 0 or row["duration"] <= 0:
                raise ValueError("NATIVE_MIDI_ELEMENT_METADATA_INVALID:" + note.note_id)
            from score_data_generator.notation.harmonics import offset as harmonic_offset
            gestural = note.written_pitch.midi + 12 * context["ottava_octaves"] + harmonic_offset(score, note.note_id)
            if row["pitch"] != gestural:
                raise ValueError("NATIVE_MIDI_GESTURAL_PITCH_MISMATCH:" + note.note_id)
            comparisons.append({"note_id": note.note_id,
                "element_api_gestural_pitch": row["pitch"],
                "expected_sounding_midi": note.sounding_midi,
                "instrument_transposition_semitones": context["transposition_semitones"],
                "ottava_octaves": context["ottava_octaves"],
                "tie_continuation": note.note_id in continuation})
            if note.note_id not in continuation:
                expected[(tracks[event.semantic_staff_id], note.sounding_midi)].append(onset)
    if set(element_values) != note_ids:
        raise ValueError("NATIVE_MIDI_ELEMENT_CARDINALITY_MISMATCH")
    auxiliary_tracks, auxiliary_attacks = set(), 0
    if printed_ossia:
        from score_data_generator.notation.ossia import printed_windows, fraction
        # Native print MIDI can include the displayed alternative. Audit its
        # exact source attacks as diagnostic carriers, never as simultaneous
        # intended performance. The ordinary private projection remains the
        # body-only performance authority; cue note-ons are still forbidden.
        for window in printed_windows(score):
            alternative = window['alternative']
            numbers = {s['host_staff_id']: s['number'] for s in window['staves']}
            auxiliary_tracks.update(numbers.values())
            tied = {r['note_ids'][1] for r in alternative['relations'] if r['kind'] == 'tie'}
            for event in alternative['events']:
                onset = (starts[event['measure_index']] + fraction(event['onset'])) * 4 * division
                for note in event['notes']:
                    if note['note_id'] not in tied:
                        expected[(numbers[event['semantic_staff_id']], note['sounding_midi'])].append(onset)
                        auxiliary_attacks += 1
    known_tracks = set(tracks.values()) | auxiliary_tracks
    for event in actual_events:
        if pitched_staff_scope is not None and event["track"] not in known_tracks:
            raise ValueError("GROUPED_NATIVE_MIDI_UNKNOWN_STAFF_TRACK")
        if pitched_staff_scope is not None and event["track"] not in ({tracks[s] for s in pitched_staff_scope} | auxiliary_tracks):
            continue
        if event["on"]:
            actual[(event["track"], event["pitch"])].append(event["tick"])
    if set(expected) != set(actual):
        raise ValueError("NATIVE_MIDI_PERFORMED_PITCH_OR_TRACK_MISMATCH")
    maximum_error = Fraction(0)
    for key, expected_onsets in expected.items():
        actual_onsets = actual[key]
        if len(expected_onsets) != len(actual_onsets):
            raise ValueError(f"NATIVE_MIDI_ATTACK_CARDINALITY_MISMATCH:{key}:"
                f"expected={len(expected_onsets)}:{list(map(str, sorted(expected_onsets)[:16]))}:"
                f"actual={len(actual_onsets)}:{sorted(actual_onsets)[:16]}:ticks_per_quarter={division}")
        for expected_tick, actual_tick in zip(sorted(expected_onsets), sorted(actual_onsets)):
            difference = abs(expected_tick - actual_tick)
            if difference > 1:
                raise ValueError("NATIVE_MIDI_ATTACK_ONSET_MISMATCH:" + str(key))
            maximum_error = max(maximum_error, difference)
    body_events = [e for e in actual_events if e['track'] not in auxiliary_tracks]
    response = (verify_response_intervals(score, division, body_events)
        if 'harmony_response' in score.as_mapping() or 'harmony_bass' in score.as_mapping() else None)
    return {"schema_version": "omr_native_performed_pitch_audit_v1", "passed": True,
        "performed_authority": "actual_standard_midi_note_on_stream",
        "element_api_pitch_semantics": "gestural_pitch_before_instrument_transposition",
        "midi_sha256": hashlib.sha256(midi_payload).hexdigest(),
        "midi_ticks_per_quarter": division, "note_count": len(note_ids),
        "attack_count": sum(map(len, actual.values())), "tie_continuation_count": len(continuation),
        "onset_tolerance_ticks": 1, "maximum_onset_error_ticks": float(maximum_error),
        "note_comparisons": comparisons,
        **({'harmony_response_intervals': response} if response is not None else {}),
        **({'printed_ossia_diagnostic': {'tracks': sorted(auxiliary_tracks), 'attacks': auxiliary_attacks,
            'intended_performance': 'BODY_OR_EXPLICIT_REPLACEMENT_NOT_SIMULTANEOUS_OVERLAY'}} if printed_ossia else {})}


def verify_response_intervals(score: Score, division: int, events: list[dict]) -> dict:
    """Selected N.C. response: audit actual note-offs and held LH silence.

    MIDI tracks identify semantic staves, not individual voices. Source note
    intervals supply voice ownership; no native layer identity is inferred.
    """
    from score_data_generator.notation.harmony_response import no_chord
    starts, cursor = {}, Fraction(0)
    for measure in score.measures:
        starts[measure.number] = cursor
        cursor += measure.duration
    tracks = {s.staff_id: s.number for s in score.staves}
    roles = {v.voice_id: v.role for v in score.voices}
    nc = [(starts[h.anchor.measure_index] + h.anchor.onset,
        starts[h.anchor.measure_index] + h.anchor.onset + h.duration)
        for h in score.harmonies if no_chord(h)]
    balance, actual_on, actual_off = defaultdict(int), defaultdict(list), defaultdict(list)
    for event in events:
        key = (event['track'], event['channel'], event['pitch'])
        if event['on']:
            balance[key] += 1
            actual_on[(event['track'],event['pitch'])].append(Fraction(event['tick']))
        else:
            if balance[key] <= 0:
                raise ValueError('NATIVE_RESPONSE_UNPAIRED_NOTE_OFF')
            balance[key] -= 1
            actual_off[(event['track'],event['pitch'])].append(Fraction(event['tick']))
    if any(balance.values()):
        raise ValueError('NATIVE_RESPONSE_UNCLOSED_NOTE_ON')
    source = {n.note_id: (e, n) for e in score.events for n in e.notes}
    ties = {r.note_ids[0]: r.note_ids[1] for r in score.relations if r.kind == 'tie'}
    continuations = set(ties.values())
    expected, right = defaultdict(list), defaultdict(list)
    for note_id, (event, note) in source.items():
        if note_id in continuations:
            continue
        start = starts[event.measure_index] + event.onset
        last_id, seen = note_id, set()
        while last_id in ties:
            if last_id in seen:
                raise ValueError('NATIVE_RESPONSE_TIE_CYCLE')
            seen.add(last_id);last_id = ties[last_id]
        last, _ = source[last_id]
        end = starts[last.measure_index] + last.onset + last.duration
        key=(tracks[event.semantic_staff_id], note.sounding_midi)
        interval=(start*4*division,end*4*division)
        expected[key].append(interval)
        if roles[event.voice_id]=='melody':right[key].append(interval)
    if set(actual_on) != set(expected) or set(actual_off) != set(expected):
        raise ValueError('NATIVE_RESPONSE_INTERVAL_KEYS')
    maximum = Fraction(0)
    for key, rows in expected.items():
        starts_observed,ends_observed=sorted(actual_on[key]),sorted(actual_off[key])
        if len(rows) != len(starts_observed) or len(rows)!=len(ends_observed):
            raise ValueError('NATIVE_RESPONSE_INTERVAL_CARDINALITY')
        for a,x in zip(sorted(a for a,b in rows),starts_observed,strict=True):
            if abs(a-x)>1:
                raise ValueError('NATIVE_RESPONSE_ATTACK_ONSET')
            maximum=max(maximum,abs(a-x))
        for b,y in zip(sorted(b for a,b in rows),ends_observed,strict=True):
            if abs(b-y)>1:
                raise ValueError('NATIVE_RESPONSE_NOTE_OFF_DURATION')
            maximum=max(maximum,abs(b-y))
        for start,end in nc:
            a,b=start*4*division,end*4*division
            cuts=sorted({a,b,*[t for t in (*starts_observed,*ends_observed) if a<t<b],
                *[t for interval in right[key] for t in interval if a<t<b]})
            for x,y in zip(cuts,cuts[1:]):
                midpoint=(x+y)/2
                count=sum(t<=midpoint for t in starts_observed)-sum(t<=midpoint for t in ends_observed)
                # Mixed staves may retain RH melody. Actual staff/pitch activity
                # cannot exceed the source RH intervals inside exact N.C. time.
                permitted=sum(r0-1<=midpoint<r1+1 for r0,r1 in right[key])
                if count>permitted:
                    raise ValueError('NATIVE_RESPONSE_HELD_LEFT_HAND_IN_NC')
    return {'status': 'ACTUAL_NATIVE_NOTE_ON_OFF_INTERVALS_VERIFIED',
        'staff_track_authority': 'SEMANTIC_STAFF_NUMBER_NOT_VOICE_LAYER',
        'nc_interval_count': len(nc), 'performed_intervals': sum(map(len,actual_on.values())),
        'endpoint_matching': 'STAFF_PITCH_MULTISET_AND_CHANNEL_ACTIVITY_NOT_NOTE_PAIRING',
        'native_individual_voice_ownership': 'NOT_COMPUTED',
        'onset_tolerance_ticks': 1, 'note_off_tolerance_ticks': 1,
        'nc_boundary_for_exclusive_left_hand_staff': 'EXACT_HALF_OPEN_INTERVAL',
        'mixed_staff_rh_endpoint_tolerance_ticks': 1, 'maximum_endpoint_error_ticks': float(maximum),
        'left_hand_nc_overlap': False}


def audit_performed_pitch(toolkit, score_mapping: dict) -> dict:
    """Use the caller's existing native document; never reload or write files."""
    score = Score.from_mapping(score_mapping)
    encoded = toolkit.renderToMIDI()
    if type(encoded) is not str or not encoded:
        raise ValueError("NATIVE_MIDI_RENDER_FAILED")
    payload = base64.b64decode(encoded, validate=True)
    elements = {note.note_id: toolkit.getMIDIValuesForElement(note.note_id)
        for event in score.events for note in event.notes}
    report = verify_performed_pitch_evidence(score, payload, elements)
    # Preserve actual native bytes and queried metadata for read-only re-audit.
    return {**report, "midi_base64": encoded, "element_values": elements}
