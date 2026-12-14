"""Core-v1 global ontology. SMuFL codepoints are names, not legacy class IDs.

Primary mapping: https://smufl.formats.music/latest/tables/ (SMuFL 1.4+).
Numeric IDs are intentionally absent: the namespaced key is globally unique.
"""

ONTOLOGY_VERSION = "omr.visual.v1"
GLYPHS = {
    "E500": "measure_repeat",
    "E501": "measure_repeat",
    "ECA3": "metronome_half_note", "ECA5": "metronome_quarter_note",
    "ECA7": "metronome_eighth_note", "ECB7": "metronome_augmentation_dot",
    "E069": "clef_percussion", "E0A9": "notehead_x",
    "E5E7": "percussion_open", "E5E5": "percussion_closed",
    "E003": "system_bracket_top", "E004": "system_bracket_bottom",
    "E050": "clef_g", "E05C": "clef_c", "E062": "clef_f",
    "E07A": "clef_g_change", "E07B": "clef_c_change", "E07C": "clef_f_change",
    "E0A2": "notehead_whole", "E0A3": "notehead_half", "E0A4": "notehead_black",
    "E101": "rhythm_slash_black", "E102": "rhythm_slash_whole", "E103": "rhythm_slash_half",
    "E1E7": "augmentation_dot", "E260": "accidental_flat",
    "E261": "accidental_natural", "E262": "accidental_sharp",
    "E263": "accidental_double_sharp", "E264": "accidental_double_flat",
    "E269": "accidental_sharp_sharp",
    "E4A2": "articulation_staccato_above", "E4A3": "articulation_staccato_below",
    "E510": "ottava_digit", "E511": "ottava_alta", "E512": "ottava_bassa",
    "E513": "ottava_bassa_ba", "E51A": "octave_parenthesis_left",
    "E51B": "octave_parenthesis_right", "E51C": "ottava_bassa_vb",
    "E520": "dynamic_p", "E521": "dynamic_m", "E522": "dynamic_f",
    "E52B": "dynamic_pp", "E52C": "dynamic_mp", "E52D": "dynamic_mf",
    "E52F": "dynamic_ff", "E52A": "dynamic_ppp", "E530": "dynamic_fff",
    "E539": "dynamic_sfz", "E534": "dynamic_fp",
    "E537": "dynamic_sfp", "E53B": "dynamic_sffz", "E53D": "dynamic_rfz", "E526": "dynamic_niente",
    "E4A0": "articulation_accent_above", "E4A1": "articulation_accent_below",
    "E4A4": "articulation_tenuto_above", "E4A5": "articulation_tenuto_below",
    "E4AC": "articulation_marcato_above", "E4AD": "articulation_marcato_below",
    "E4A8": "articulation_staccatissimo_wedge_above", "E4A9": "articulation_staccatissimo_wedge_below",
    "E4C4": "fermata_angular_above", "E4C5": "fermata_angular_below",
    "E4C6": "fermata_square_above", "E4C7": "fermata_square_below", "E4D1": "caesura",
    "E56C": "ornament_mordent_upper", "E568": "ornament_turn_lower",
    "E4C0": "fermata_above", "E4C1": "fermata_below", "E4CE": "breath_comma",
    "E566": "ornament_trill", "E56D": "ornament_mordent", "E567": "ornament_turn",
    "E650": "pedal_down", "E655": "pedal_up",
    "EAA9": "arpeggio_wave_up", "EAAD": "arpeggio_arrow_up",
    "EAAA": "arpeggio_wave_down", "EAAE": "arpeggio_arrow_down",
    "E043": "repeat_dots", "E044": "repeat_dot", "E047": "navigation_segno",
    "E048": "navigation_coda", "E08A": "meter_common", "E08B": "meter_cut",
    "E08C": "meter_plus", "E08D": "meter_plus_small", "E26A": "accidental_parenthesis_left",
    "E26B": "accidental_parenthesis_right",
    "E0F5": "editorial_head_parenthesis_left", "E0F6": "editorial_head_parenthesis_right",
}
GLYPHS.update({"EAAF": "glissando_wave", "E59D": "trill_extender_wave", "E59E": "trill_extender_end"})
GLYPHS.update({"E0D9":"harmonic_touch", "E0DB":"harmonic_touch", "E0DD":"harmonic_touch"})
GLYPHS.update({"E610": "strings_down_bow", "E612": "strings_up_bow"})
GLYPHS.update({f"E08{i:X}": f"meter_digit_{i}" for i in range(10)})
GLYPHS.update({f"E88{i:X}": f"tuplet_digit_{i}" for i in range(10)})
GLYPHS["E88A"] = "tuplet_colon"
for index, duration in enumerate((8, 16, 32, 64)):
    GLYPHS[f"E{0x240 + index * 2:03X}"] = f"flag_{duration}_up"
    GLYPHS[f"E{0x241 + index * 2:03X}"] = f"flag_{duration}_down"
for strokes in (1, 2, 3):
    GLYPHS[f"E{0x21F + strokes:03X}"] = f"tremolo_single_{strokes}"
for index, duration in enumerate((1, 2, 4, 8, 16, 32, 64)):
    GLYPHS[f"E{0x4E3 + index:03X}"] = f"rest_{duration}"

PRIMITIVES = frozenset({
    "directional_gesture",
    "arpeggiation_bracket",
    "piano_hand_bracket",
    "fingering_subset_bracket",
    "measure_repeat_number",
    "beat_repeat",
    "stem", "beam", "augmentation_dot", "staff_line", "ledger_line",
    "barline", "system_connector", "system_bracket", "system_brace", "system_divider", "slur", "tie",
    "hairpin", "ottava_line", "tuplet_bracket", "tremolo_stroke", "grace_slash",
    "pedal_line", "glissando_line", "ending_line", "lyrics_connector", "multi_rest_bar", "multi_rest_number",
    "tablature_fret", "tablature_chord_diagram",
    "tablature_bend", "tablature_bend_release",
    "tablature_prebend_release", "tablature_tied_bend_release", "guitar_instruction",
    "tablature_slide", "tablature_hammer_on", "tablature_pull_off",
})


def ontology_id(name: str) -> str:
    if name not in GLYPHS.values() and name not in PRIMITIVES:
        raise ValueError(f"UNKNOWN_VISUAL_ONTOLOGY_CLASS:{name}")
    return f"{ONTOLOGY_VERSION}/{name}"
