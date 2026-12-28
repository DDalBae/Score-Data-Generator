"""Score-local requirements and qualification over the existing verified bundle."""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET

from .font_audit import glyph_fingerprint
from .general_options import FONT_FAMILIES
from score_data_generator.notation.registry import control_spec


def score_glyph_requirements(score: dict, engraving=None) -> dict:
    required = set()
    # Printed sustain durations can differ from the retained source leaves.
    # Qualify their real heads/flags before native, in addition to source ink.
    from score_data_generator.notation.sustain_carriers import allocate
    for carrier in allocate(score, engraving or {})['carriers']:
        if carrier['mode'] == 'whole_measure_rest':
            # A complete 6/8 or 3/4 bar still uses the contextual rest glyph.
            # It has no duration override, flag, or dot on its MEI carrier.
            required.add('E4E3')
            continue
        notation = carrier['notated_duration']
        base = notation['base']
        required.add({1: 'E0A2', 2: 'E0A3'}.get(base, 'E0A4'))
        if base >= 8:
            required.update(f'E{0x240 + 2 * (base.bit_length() - 4) + d:03X}' for d in (0, 1))
        if notation['dots']:
            required.add('E1E7')
    if "measure_repeats" in score:
        # Pinned 6.2.1 DrawMRpt prints repeat1Bar plus the isolated bar's
        # automatic count 2 (IntToTupletFigures); these are one carrier.
        required.update(("E500", "E882"))
        if score['measure_repeats']['policy']['policy_id'] in {'previous-measure-repeat-v2', 'previous-measure-repeat-v3'}:
            from score_data_generator.notation.repeat_display import expected_native_glyphs
            for row in score['measure_repeats']['repeats']:
                required.update(expected_native_glyphs(row))
    if "beat_repeats" in score:
        # Conservatively qualify the bundle's beat-repeat dot/slash candidates
        # before rendering. Actual beatRpt use and primitive count are checked
        # from the native SVG, never inferred from this support inventory.
        required.update(("E503", "E504", "E505"))
    if (len(score["parts"]) > 1 or score.get('ensemble_context') is not None
            and any(g['symbol'] == 'bracket' for g in score['staff_groups'])):
        # A projected section is one part with multiple subgroup staves.
        # Its declared bracket still needs both actual native cap glyphs.
        required.update(("E003", "E004"))
    for state in score["state_timeline"]:
        if "temporal_domain" in score:
            bar = next(b for b in score["temporal_domain"]["local_bars"] if b["local_bar_id"] == state["anchor"]["local_bar_id"])
            state = {**state, "meter_count": bar["meter_count"], "meter_unit": bar["meter_unit"], "beat_groups": bar["beat_groups"]}
        required.add({"G": "E050", "F": "E062", "C": "E05C", "perc": "E069"}[state["clef_shape"]])
        display = state.get("meter_display", "numeric")
        if display in {"common", "cut"}:
            required.add("E08A" if display == "common" else "E08B")
        else:
            digits = "".join(map(str, state["beat_groups"])) if display == "additive" else str(state["meter_count"])
            required.update(f"E08{int(digit):X}" for digit in digits + str(state["meter_unit"]))
            if display == "additive":
                required.add("E08D")
        if state.get("onset", {}).get("numerator", 0):
            required.add({"G": "E07A", "F": "E07C", "C": "E07B"}[state["clef_shape"]])
        if state["key_fifths"]:
            required.add("E262" if state["key_fifths"] > 0 else "E260")
        if state.get("measure_index", 1) > 1:
            required.add("E261")  # Key changes can engrave cancellation naturals.
    if score.get("instrument_techniques", {}).get("harmonics"):
        required.update({"E0D9","E0DB","E0DD"})
    cue = (score.get('view_projection') or {}).get('cue_overlay')
    references = ([] if cue is None else [dict(event, beam_group_id=event['cue_beam_id'])
        for window in cue['windows'] for event in window['events']])
    from score_data_generator.notation.ossia import printed_windows
    for row in printed_windows(score):
        references.extend(row['alternative']['events'])
        # An auxiliary staff entering inside a system uses native change-size
        # clefs, independently of its 70% staff scale.
        host_ids={s['host_staff_id'] for s in row['staves']}
        required.update({'G':'E07A','F':'E07C','C':'E07B'}[state['clef_shape']]
            for state in score['state_timeline'] if state['staff_id'] in host_ids)
    for event in [*score["events"], *references]:
        notation = event["notated_duration"]
        base = notation["base"]
        if event["kind"] == "space":
            continue
        if event["kind"] in {"rest", "mrest"}:
            required.add(f"E{0x4E3 + (base.bit_length() - 1):03X}")
        else:
            required.add(({1: "E102", 2: "E103"}.get(base, "E101")
                if event["kind"] == "rhythm" else {1: "E0A2", 2: "E0A3"}.get(base, "E0A4")))
            if base >= 8 and not event.get("beam_group_id"):
                for direction in (0, 1):
                    required.add(f"E{0x240 + 2 * (base.bit_length() - 4) + direction:03X}")
            for note in event["notes"]:
                if note.get("sound_kind") == "unpitched":
                    if note["notehead_kind"] == "x":
                        required.add("E0A9")
                    continue
                alter = note["written_pitch"]["alter"]
                required.add({-2: "E264", -1: "E260", 0: "E261", 1: "E262", 2: "E263"}[alter])
                if alter == 2:
                    required.add("E269")  # Pinned MEI accid=ss is sharp-sharp; x is E263.
                if note.get("accidental_display") == "cautionary":
                    required.update(("E26A", "E26B"))
        if notation["dots"]:
            required.add("E1E7")
        for articulation in event.get("articulations", ()):
            if articulation != "stacc":
                raise ValueError(f"UNSUPPORTED_REQUIRED_ARTICULATION:{articulation}")
            required.update(("E4A2", "E4A3"))
        ratio = notation.get("tuplet_ratio")
        from score_data_generator.core.nested_tuplets import has_nested_tuplets
        if ratio and not has_nested_tuplets(score):
            required.update(f"E88{int(digit):X}" for digit in str(ratio[0]))
            if (score.get("grammar_plan") or {}).get("policy", {}).get("tuplet_presentation", {}).get("number_format") == "ratio":
                required.add("E88A")
                required.update(f"E88{int(digit):X}" for digit in str(ratio[1]))
    for relation in score["relations"]:
        if relation["kind"] == "tuplet" and has_nested_tuplets(score):
            required.update(f"E88{int(digit):X}" for digit in str(relation["ratio"][0]))
            if score["grammar_plan"]["policy"]["tuplet_presentation"]["number_format"] == "ratio":
                required.add("E88A")
                required.update(f"E88{int(digit):X}" for digit in str(relation["ratio"][1]))
        if relation["kind"] == "ottava":
            required.update(("E510", "E51A", "E51B"))
        if relation["kind"] == "dynamic":
            required.update(control_spec("dynamic", relation["value"]).glyphs())
    for control in score.get("notation_controls", ()):
        if control.get('occurrence'):
            from score_data_generator.notation.occurrences import required_glyphs
            required.update(required_glyphs(control))
        required.update(control_spec(control["kind"], control["value"]).glyphs(
            control["placement"], control.get("strokes")))
        if control.get("span") or control.get('occurrence'):
            ornament = control.get('span') or control['occurrence']
            required.update({"natural": "E261", "sharp": "E262", "flat": "E260"}[value]
                for key in ("auxiliary_upper", "auxiliary_lower")
                if (value := ornament[key]) is not None)
        if control["kind"] == "tremolo_pair":
            events = {event["event_id"]: event for event in score["events"]}
            base = events[control["event_ids"][0]]["notated_duration"]["base"] // 2
            required.add({1: "E0A2", 2: "E0A3"}.get(base, "E0A4"))
    for group in score.get("grace_groups", ()):
        for note in group["notes"]:
            required.add("E0A4")
            base = note["notated_duration"]["base"]
            required.update(f"E{0x240 + 2 * (base.bit_length() - 4) + direction:03X}" for direction in (0, 1))
            if note.get('sound_kind')=='unpitched':
                if note['notehead_kind']=='x':required.add('E0A9')
                continue
            required.add({-2: "E264", -1: "E260", 0: "E261", 1: "E262", 2: "E263"}[note["written_pitch"]["alter"]])
            if note["written_pitch"]["alter"] == 2:
                required.add("E269")
    navigation = score.get("navigation", {})
    from score_data_generator.notation.metronome import all_glyphs_for as glyphs_for
    if "temporal_domain" in score:
        required.update(glyphs_for({"beat_unit": 4, "beat_dots": score['temporal_domain'].get('tempo_beat_dots',0)}))
    for control in score.get("time_controls", ()):
        if control.get("metronome_bpm") is not None:
            required.update(glyphs_for(control))
    for token in (score.get("view_projection") or {}).get("printed_tokens", ()):
        if token["kind"] == "multi_rest":
            required.update(f"E08{int(digit):X}" for digit in str(len(token["source_measure_ids"])))
    if navigation.get("repeats"):
        required.add("E044")
    for mark in navigation.get("marks", ()):
        if mark["kind"] in {"segno", "coda"}:
            required.add("E047" if mark["kind"] == "segno" else "E048")
    return {"schema_version": "omr-score-glyph-requirements-v1",
            "music_glyphs": sorted(required),
            "text_roles": ["instrument_label", "measure_number"],
            "renderer_primitives": ["staff", "barline", "stem", "beam", "slur", "tie",
                                    "hairpin", "tuplet_bracket", "ottava_line", "brace", "bracket"],
            "requirement_scope": "score_local_conservative_engraving_alternatives"}


@lru_cache(maxsize=2048)
def glyph_record(payload: bytes, codepoint: str) -> dict:
    """Cache decoded geometry by immutable bytes, never by a mutable path."""
    return {"codepoint": codepoint, "resource_sha256": hashlib.sha256(payload).hexdigest(),
            "outline_sha256": glyph_fingerprint(ET.fromstring(payload))}


def qualify_score_font(resource_root: Path, score: dict, selected_font: str, *, reader=None, engraving=None) -> dict:
    if selected_font not in FONT_FAMILIES:
        raise ValueError(f"UNQUALIFIED_ACTIVE_FONT:{selected_font}")
    family = FONT_FAMILIES[selected_font]
    requirement = score_glyph_requirements(score, engraving)
    rows = []
    if reader is not None:
        reader.check((family + ".xml", "Liberation.css"))
    for codepoint in requirement["music_glyphs"]:
        relative = family + "/" + codepoint + ".xml"
        path = resource_root / relative
        if (reader is not None and not reader.contains(relative)) or (reader is None and not path.is_file()):
            raise ValueError(f"REQUIRED_GLYPH_UNSUPPORTED:{selected_font}:{codepoint}")
        payload = reader.read(relative) if reader is not None else path.read_bytes()
        rows.append(dict(glyph_record(payload, codepoint)))
    return {"schema_version": "omr-score-font-qualification-v1", "selected_font_id": selected_font,
            "disposition": "RESOURCE_QUALIFIED_PENDING_ACTUAL_USE_AUDIT",
            "requirements": requirement, "required_glyph_count": len(rows), "glyphs": rows,
            "policy": "selected_font_must_supply_every_required_and_actual_music_glyph"}
