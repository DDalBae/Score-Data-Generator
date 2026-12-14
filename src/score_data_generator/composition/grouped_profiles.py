"""Small synthetic instrumentation declarations, not universal performer ranges."""
from score_data_generator.core.topology import EnsemblePart, PitchRange, TypedStaff, PartVoice, StaffGroup

GROUPED_FAMILIES = ("piano_vocal", "choir_satb_open", "ensemble_score_bounded")


def grouped_parts(family, count):
    if family == "piano_vocal":
        rows = [("voice_soprano", "Voice", "V.", "vocal", 60, 81), ("piano", "Piano", "Pno.", "keyboard", 36, 84)]
    elif family == "choir_satb_open":
        rows = [("voice_soprano", "Soprano", "S.", "vocal", 60, 81),
            ("voice_alto", "Alto", "A.", "vocal", 55, 74), ("voice_tenor", "Tenor", "T.", "vocal", 48, 69),
            ("voice_bass", "Bass", "B.", "vocal", 40, 64)]
    else:
        rows = [("flute", "Flute", "Fl.", "woodwind", 67, 86), ("oboe", "Oboe", "Ob.", "woodwind", 60, 81),
            ("clarinet_bb", "Clarinet in B-flat", "Cl.", "woodwind", 60, 81)]
        if count == 8:
            rows.append(("bassoon", "Bassoon", "Bsn.", "woodwind", 40, 62))
        rows += [("violin", "Violin", "Vln.", "strings", 60, 84)]
        if count >= 7:
            rows.append(("viola", "Viola", "Vla.", "strings", 48, 72))
        rows += [("cello", "Violoncello", "Vc.", "strings", 40, 64), ("snare", "Snare drum", "S.D.", "unpitched_percussion", None, None)]
    parts = []
    for i, (instrument, label, short, kind, low, high) in enumerate(rows, 1):
        transpose, diatonic = (-2, -1) if instrument == "clarinet_bb" else (0, 0)
        unpitched = low is None
        bounds = None if unpitched else PitchRange(low, high, low + transpose, high + transpose)
        parts.append(EnsemblePart(f"part_{i}", instrument, label, short, kind, transpose, diatonic,
            "unpitched" if unpitched else "pitched", bounds, "independent_vocal" if kind == "vocal" else "independent_part"))
    return tuple(parts)


def grouped_topology(score_id, family, count):
    parts = grouped_parts(family, count)
    staves, voices, leaves = [], [], []
    root_id = "staffgrp_" + score_id
    for part in parts:
        ids = []
        for local in range(2 if part.instrument_id == "piano" else 1):
            n = len(staves) + 1
            staff_id = f"staff_{n}"
            ids.append(staff_id)
            unpitched = part.sound_kind == "unpitched"
            staves.append(TypedStaff(staff_id, part.part_id, n, 1 if unpitched else 5, part.sound_kind,
                "unpitched_display_steps" if unpitched else "clef_diatonic_display_steps"))
            role = "vocal_melody" if part.family == "vocal" else "bass" if local == 1 else "counterline"
            voices.append(PartVoice(f"voice_{n}_1", staff_id, 1, role, None, part.part_id))
        leaves.append((part, StaffGroup(f"staffgrp_{score_id}_{part.part_id}", None, tuple(ids), (),
            "brace" if len(ids) == 2 else "none", len(ids) == 2, part.label, part.abbreviation, "part")))
    from dataclasses import replace
    groups = []
    if family == "ensemble_score_bounded":
        sections = []
        for category in ("woodwind", "strings", "unpitched_percussion"):
            group_id = f"staffgrp_{score_id}_{category}"
            members = [(p, g) for p, g in leaves if p.family == category]
            sections.append(group_id)
            groups.append(StaffGroup(group_id, root_id, (), tuple(g.group_id for _, g in members),
                "bracket" if len(members) > 1 else "none", False, "", "", "instrument_section"))
            groups.extend(replace(g, parent_group_id=group_id) for _, g in members)
        groups.insert(0, StaffGroup(root_id, None, (), tuple(sections), "none", False, "", "", "full_score"))
    else:
        groups = [StaffGroup(root_id, None, (), tuple(g.group_id for _, g in leaves),
            "bracket", False, "", "", "full_score")]
        groups.extend(replace(g, parent_group_id=root_id) for _, g in leaves)
    return parts, tuple(staves), tuple(voices), tuple(groups)
