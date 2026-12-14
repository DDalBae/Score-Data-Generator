"""Compile a typed instrumentation selection into the shared score topology."""
from score_data_generator.core.instrumentation import INSTRUMENTS, typed_instrumentation
from score_data_generator.core.topology import EnsemblePart, PitchRange, TypedStaff, PartVoice, StaffGroup


def declarative_topology(identity, value):
    spec = typed_instrumentation(value)
    parts, staves, voices, groups = [], [], [], []
    root = "staffgrp_" + identity
    sections = []
    # Keep declared part order; consecutive section runs own printed brackets.
    runs = []
    for row in spec.parts:
        if not runs or runs[-1][0] != row.section:
            runs.append((row.section, []))
        runs[-1][1].append(row)
    for ordinal, (section, members) in enumerate(runs, 1):
        section_id = f"{root}_section_{ordinal}"
        sections.append(section_id)
        child_ids = []
        for row in members:
            label, short, *_ = INSTRUMENTS[row.instrument_id]
            bounds = PitchRange(*row.written_range, *row.sounding_range) if row.written_range else None
            sound = "pitched" if bounds else "unpitched"
            part = EnsemblePart(row.part_id, row.instrument_id, label, short, row.section,
                row.chromatic_transposition + 12 * row.octave_transposition,
                row.diatonic_transposition + 7 * row.octave_transposition, sound, bounds, row.role)
            parts.append(part)
            staff_ids = []
            for local in range(2 if row.instrument_id == "piano" else 1):
                n = len(staves) + 1
                staff_id = f"staff_{n}"
                staff_ids.append(staff_id)
                staves.append(TypedStaff(staff_id, row.part_id, n, row.line_count, sound,
                    "clef_diatonic_display_steps" if bounds else "unpitched_display_steps"))
                for voice_number in range(1, row.voice_count + 1):
                    role = ("cymbal_snare" if voice_number == 1 else "kick_rhythm") if row.instrument_id == "drumset" else "bass" if local else row.role
                    stem = ("up" if voice_number == 1 else "down") if row.instrument_id == "drumset" else None
                    if spec.policy_id in ('declarative-string-voices-v1','bounded-instrumental-voices-v1') and row.voice_count==2:
                        role = row.role if voice_number==1 else 'bass'
                        stem = 'up' if voice_number==1 else 'down'
                    voices.append(PartVoice(f"voice_{n}_{voice_number}", staff_id, voice_number, role,
                        stem, row.part_id))
            group_id = f"{root}_{row.part_id}"
            child_ids.append(group_id)
            groups.append(StaffGroup(group_id, section_id, tuple(staff_ids), (),
                "brace" if len(staff_ids) == 2 else "none", len(staff_ids) == 2, label, short, "part"))
        groups.append(StaffGroup(section_id, root, (), tuple(child_ids),
            "bracket" if len(members) > 1 else "none", False, "", "", "instrument_section"))
    groups.insert(0, StaffGroup(root, None, (), tuple(sections), "none", False, "", "", "full_score"))
    return tuple(parts), tuple(staves), tuple(voices), tuple(groups)
