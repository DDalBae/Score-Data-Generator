"""Modern string/fret notation attached to the same pitched source notes."""
from dataclasses import dataclass
from .tablature_techniques import TabTechnique
from .tab_bends import TabBend
from score_data_generator.notation.guitar_instructions import GuitarInstructionPlan, GuitarInstruction
from score_data_generator.notation.guitar_chart import GuitarChart

POLICY = "modern-string-tab-v1"
POLICY_V2 = "modern-string-tab-v2"
TUNINGS = {"guitar": (64, 59, 55, 50, 45, 40), "electric_bass": (43, 38, 33, 28)}


@dataclass(frozen=True, slots=True)
class StringSetup:
    part_id: str
    instrument_id: str
    open_midi: tuple[int, ...]
    capo_fret: int = 0
    max_fret: int = 12
    string_numbering: str = "highest_string_is_1"
    course_numbering: str = "same_as_string"
    line_numbering: str = "top_line_is_1"
    rhythm_policy: str = "native_tab_group_duration_stems_rests_v1"


@dataclass(frozen=True, slots=True)
class TabAssignment:
    note_id: str
    event_id: str
    part_id: str
    string_number: int
    fret: int


@dataclass(frozen=True, slots=True)
class ChordDiagram:
    diagram_id: str
    event_id: str
    part_id: str
    string_frets: tuple[int | None, ...]
    first_fret: int
    barres: tuple[tuple[int, int, int], ...] = ()


@dataclass(frozen=True, slots=True)
class TabFeatures:
    policy_id: str
    setups: tuple[StringSetup, ...]
    assignments: tuple[TabAssignment, ...]
    diagrams: tuple[ChordDiagram, ...] = ()
    view_kind: str = "standard"
    techniques: tuple[TabTechnique, ...] = ()
    bends: tuple[TabBend, ...] = ()
    instruction_plan: GuitarInstructionPlan | None = None
    instructions: tuple[GuitarInstruction, ...] = ()
    harmony_chart: GuitarChart | None = None


def normalize_tablature(value, instrumentation):
    from .wire import json_value
    if type(value) is not dict or set(value) - {"policy_id", "parts", "chord_diagrams", "techniques", "bends", "instructions", "harmony_chart"} or value.get("policy_id") not in {POLICY,POLICY_V2}:
        raise ValueError("TAB_REQUEST_POLICY_OR_FIELDS")
    if 'instructions' in value and value['policy_id'] != POLICY_V2:
        raise ValueError('TAB_INSTRUCTIONS_REQUIRE_V2')
    parts = {p["part_id"]: p for p in instrumentation["parts"]}
    rows = value.get("parts", [{"part_id": p["part_id"]} for p in parts.values() if p["instrument_id"] in TUNINGS])
    if type(rows) is not list or not 1 <= len(rows) <= 2 or type(value.get("chord_diagrams", True)) is not bool:
        raise ValueError("TAB_REQUEST_PART_BUDGET")
    result = []
    for row in rows:
        if type(row) is not dict or set(row) - {"part_id", "open_midi", "capo_fret", "max_fret"} or row.get("part_id") not in parts:
            raise ValueError("TAB_REQUEST_PART_FIELDS")
        part = parts[row["part_id"]]
        if part["instrument_id"] not in TUNINGS:
            raise ValueError("TAB_UNSUPPORTED_INSTRUMENT")
        tuning = row.get("open_midi", TUNINGS[part["instrument_id"]])
        if type(tuning) not in {list, tuple}:
            raise ValueError("TAB_REQUEST_TUNING_TYPE")
        setup = StringSetup(row["part_id"], part["instrument_id"], tuple(tuning),
            row.get("capo_fret", 0), row.get("max_fret", 12))
        validate_setup(setup)
        result.append({k: v for k, v in json_value(setup).items() if k in {"part_id", "open_midi", "capo_fret", "max_fret"}})
    if len({r["part_id"] for r in result}) != len(result):
        raise ValueError("TAB_DUPLICATE_PART")
    from .tab_bends import normalize_bends
    if value.get("bends", {}).get("policy_id") == "fretted-tie-chain-bend-v2" and value["policy_id"] != POLICY_V2:
        raise ValueError("TAB_TIED_BEND_REQUIRES_V2")
    adjacent=type(value.get('techniques')) is dict and value['techniques'].get('policy_id')=='same-string-legato-v2'
    if "bends" in value and ("techniques" in value and not adjacent or not any(parts[r["part_id"]]["instrument_id"] == "guitar" for r in result)):
        raise ValueError("TAB_BEND_GUITAR_OR_LEGATO_COMBINATION_SCOPE")
    from .tablature_techniques import normalize_techniques
    if adjacent:
        selected=normalize_techniques(value['techniques'])
        if bool(selected['bend_measures'])!=('bends' in value):raise ValueError('TAB_ADJACENT_BEND_DECLARATION')
        if len(result)!=1 or parts[result[0]['part_id']]['instrument_id']!='guitar':raise ValueError('TAB_ADJACENT_SOLO_GUITAR')
    from score_data_generator.notation.guitar_instructions import normalize as normalize_instructions
    chart = {}
    if 'harmony_chart' in value:
        from score_data_generator.notation.guitar_chart import normalize
        if value['policy_id'] != POLICY_V2 or value.get('chord_diagrams', True):
            raise ValueError('GUITAR_CHART_REQUIRES_V2_SINGLE_DIAGRAM_AUTHORITY')
        chart = {'harmony_chart': normalize(value['harmony_chart'],parts=instrumentation['parts'])}
    return {"policy_id": value['policy_id'], "parts": result, "chord_diagrams": value.get("chord_diagrams", True),
        **chart,
        **({'instructions':normalize_instructions(value['instructions'])} if 'instructions' in value else {}),
        **({"techniques": normalize_techniques(value["techniques"])} if "techniques" in value else {}),
        **({"bends": normalize_bends(value["bends"])} if "bends" in value else {})}


def setups_for_intent(intent):
    if "tablature" not in intent:
        return ()
    parts = {p["part_id"]: p for p in intent["instrumentation"]["parts"]}
    return tuple(StringSetup(row["part_id"], parts[row["part_id"]]["instrument_id"], tuple(row["open_midi"]),
        row["capo_fret"], row["max_fret"]) for row in intent["tablature"]["parts"])


def validate_setup(setup):
    standard = TUNINGS.get(setup.instrument_id)
    if (standard is None or len(setup.open_midi) != len(standard) or any(type(n) is not int for n in setup.open_midi)
            or any(abs(a - b) > 2 for a, b in zip(setup.open_midi, standard))
            or any(a <= b for a, b in zip(setup.open_midi, setup.open_midi[1:]))
            or type(setup.capo_fret) is not int or not 0 <= setup.capo_fret <= 5
            or type(setup.max_fret) is not int or not 5 <= setup.max_fret <= 12
            or setup.string_numbering != "highest_string_is_1" or setup.course_numbering != "same_as_string"
            or setup.line_numbering != "top_line_is_1" or setup.rhythm_policy != "native_tab_group_duration_stems_rests_v1"):
        raise ValueError("TAB_SETUP_TUNING_CAPO_OR_CONVENTION")


def assign_chord(pitches, setup):
    """Finite exact matching; repeated strings in simultaneous notes reject."""
    choices = [sorted(((number, pitch - opened - setup.capo_fret) for number, opened in enumerate(setup.open_midi, 1)
        if 0 <= pitch - opened - setup.capo_fret <= setup.max_fret), key=lambda x: (x[1], x[0])) for pitch in pitches]
    best = None
    def search(index, used, result):
        nonlocal best
        if index == len(choices):
            cost = (sum(fret for _, fret in result), max((fret for _, fret in result), default=0), tuple(result))
            if best is None or cost < best[0]:
                best = cost, tuple(result)
            return
        for number, fret in choices[index]:
            if number not in used:
                search(index + 1, used | {number}, result + [(number, fret)])
    search(0, set(), [])
    if best is None:
        raise ValueError("TAB_CHORD_NO_DISTINCT_PLAYABLE_STRINGS")
    return best[1]


def tab_features(score, intent):
    setups = setups_for_intent(intent)
    staves = {s.staff_id: s for s in score.staves}
    assignments, diagrams = [], []
    advanced = intent['tablature']['policy_id'] == POLICY_V2
    from score_data_generator.notation.guitar_chart import realization_selected, resolve, realization_assignments
    realized = None
    if realization_selected(intent['tablature'].get('harmony_chart')):
        from .wire import json_value
        source=score.as_mapping()
        source['tablature']={'policy_id':POLICY_V2,'setups':json_value(setups),'diagrams':[]}
        chart=resolve(source,intent['tablature']['harmony_chart'])
        realized={r['note_id']:r for r in realization_assignments(source,chart)}
    for setup in setups:
        if advanced:
            from .wire import json_value
            from score_data_generator.notation.string_positions import assign
            positioned = realized if realized is not None else {r['note_id']:r for r in assign(score.as_mapping(),json_value(setup))}
        first_chord = True
        for event in score.events:
            if staves[event.semantic_staff_id].part_id != setup.part_id or not event.notes:
                continue
            fitted = (tuple((positioned[n.note_id]['string_number'], positioned[n.note_id]['fret']) for n in event.notes)
                if advanced else assign_chord([n.sounding_midi for n in event.notes], setup))
            techniques=intent['tablature'].get('techniques',{})
            bend_here=techniques.get('policy_id')!='same-string-legato-v2' or event.measure_index in techniques['bend_measures']
            if not advanced and intent["tablature"].get("bends") and bend_here and setup.instrument_id == "guitar" and len(event.notes) == 1:
                from score_data_generator.composition.tab_bend_phrase import requested_position
                fitted = (requested_position(intent, setup, event.measure_index),)
            assignments.extend(TabAssignment(note.note_id, event.event_id, setup.part_id, number, fret)
                for note, (number, fret) in zip(event.notes, fitted, strict=True))
            if first_chord and event.kind == "chord" and intent["tablature"]["chord_diagrams"]:
                frets = {number: fret for number, fret in fitted}
                positive = [fret for fret in frets.values() if fret]
                first = max(1, min(positive, default=1))
                if max(positive, default=first) - first > 4:
                    continue  # A later bounded chord may fit the five-fret diagram.
                barres = []
                for fret in sorted(set(positive)):
                    numbers = sorted(n for n, f in frets.items() if f == fret)
                    if len(numbers) >= 2 and numbers == list(range(numbers[0], numbers[-1] + 1)):
                        barres.append((numbers[0], numbers[-1], fret))
                diagrams.append(ChordDiagram("diagram_" + event.event_id, event.event_id, setup.part_id,
                    tuple(frets.get(n) for n in range(1, len(setup.open_midi) + 1)), first, tuple(barres)))
                first_chord = False
    from .tablature_techniques import make_techniques
    from .tab_bends import make_bends
    result = TabFeatures(intent['tablature']['policy_id'], setups, tuple(assignments), tuple(diagrams),
        techniques=make_techniques(score, intent, assignments), bends=make_bends(score, intent, assignments))
    if 'instructions' in intent['tablature']:
        from dataclasses import replace
        from .wire import _wire_value, json_value
        from .tablature_techniques import encode_tablature
        from score_data_generator.notation.guitar_instructions import resolve
        source = score.as_mapping(); source['tablature'] = encode_tablature(result)
        request = intent['tablature']['instructions']
        result = replace(result,instruction_plan=_wire_value(GuitarInstructionPlan,request,'tablature.instructions'),
            instructions=tuple(_wire_value(GuitarInstruction,r,'tablature.instruction') for r in resolve(source,request)))
    if 'harmony_chart' in intent['tablature']:
        from dataclasses import replace
        from .wire import _wire_value
        from .tablature_techniques import encode_tablature
        from score_data_generator.notation.guitar_chart import resolve
        source = score.as_mapping(); source['tablature'] = encode_tablature(result)
        result = replace(result,harmony_chart=_wire_value(GuitarChart,
            resolve(source,intent['tablature']['harmony_chart']),'tablature.harmony_chart'))
    return result


def is_tab_view(score):
    musical = getattr(score, "musical", None)
    return musical is not None and musical.tablature is not None and musical.tablature.view_kind == "tablature"


def validate_tablature(score):
    tab = score.musical.tablature
    from score_data_generator.notation.guitar_chart import validate_source as validate_chart
    validate_chart(score.as_mapping())
    from .tablature_techniques import validate_techniques
    validate_techniques(score)
    from score_data_generator.dataset.tab_bends import validate_source_bends
    validate_source_bends(score.as_mapping())
    if (score.musical.instrumentation is None or tab.policy_id not in {POLICY,POLICY_V2} or tab.view_kind not in {"standard", "tablature"}
            or not 1 <= len(tab.setups) <= 2 or len({s.part_id for s in tab.setups}) != len(tab.setups)):
        raise ValueError("TAB_FEATURE_POLICY")
    setups = {s.part_id: s for s in tab.setups}
    for setup in tab.setups:
        validate_setup(setup)
    parts = {p.part_id: p for p in score.parts}
    staves = {s.staff_id: s for s in score.staves}
    if not set(setups) <= {p.part_id for p in score.musical.instrumentation.parts}:
        raise ValueError("TAB_PART_MEMBERSHIP")
    for part_id, setup in setups.items():
        if part_id in parts and (parts[part_id].instrument_id != setup.instrument_id
                or parts[part_id].transposition_semitones != -12 or parts[part_id].transposition_diatonic != -7):
            raise ValueError("TAB_WRITTEN_OCTAVE_CONVENTION")
    expected = {n.note_id: (e, n, staves[e.semantic_staff_id].part_id) for e in score.events for n in e.notes
        if staves[e.semantic_staff_id].part_id in setups}
    rows = {r.note_id: r for r in tab.assignments if r.part_id in parts}
    if (len({r.note_id for r in tab.assignments}) != len(tab.assignments) or set(rows) != set(expected)
            or any(r.part_id not in setups for r in tab.assignments)):
        raise ValueError("TAB_NOTE_MEMBERSHIP")
    used = set()
    for note_id, row in rows.items():
        event, note, part_id = expected[note_id]
        setup = setups[part_id]
        if (row.event_id != event.event_id or row.part_id != part_id or type(row.string_number) is not int
                or not 1 <= row.string_number <= len(setup.open_midi) or type(row.fret) is not int or not 0 <= row.fret <= setup.max_fret
                or note.sounding_midi != setup.open_midi[row.string_number - 1] + setup.capo_fret + row.fret
                    + (next((h.sounding_midi-h.base_sounding_midi for h in getattr(score.musical.instrument_techniques,'harmonics',()) if h.note_id==note_id),0) if tab.policy_id==POLICY_V2 else 0)
                or (row.event_id, row.string_number) in used):
            raise ValueError("TAB_STRING_FRET_PITCH_OR_SIMULTANEITY")
        used.add((row.event_id, row.string_number))
    if tab.policy_id == POLICY_V2:
        from score_data_generator.notation.string_positions import validate as validate_positions
        from score_data_generator.notation.guitar_instructions import validate as validate_instructions
        validate_positions(score.as_mapping()); validate_instructions(score.as_mapping())
    if (len({d.diagram_id for d in tab.diagrams}) != len(tab.diagrams)
            or any(d.part_id not in setups for d in tab.diagrams)):
        raise ValueError("TAB_CHORD_DIAGRAM_MEMBERSHIP")
    for diagram in tab.diagrams:
        if diagram.part_id not in parts:
            continue
        setup = setups.get(diagram.part_id)
        members = [r for r in rows.values() if r.event_id == diagram.event_id]
        actual = {r.string_number: r.fret for r in members}
        if (setup is None or diagram.diagram_id != "diagram_" + diagram.event_id or len(members) < 2
                or diagram.string_frets != tuple(actual.get(n) for n in range(1, len(setup.open_midi) + 1))
                or not 1 <= diagram.first_fret <= setup.max_fret
                or any(f is not None and f != 0 and not diagram.first_fret <= f <= diagram.first_fret + 4 for f in diagram.string_frets)
                or any(len(bar) != 3 or any(type(n) is not int for n in bar)
                    or not 1 <= bar[0] < bar[1] <= len(setup.open_midi)
                    or not diagram.first_fret <= bar[2] <= diagram.first_fret + 4
                    or any(actual.get(n) != bar[2] for n in range(bar[0], bar[1] + 1)) for bar in diagram.barres)):
            raise ValueError("TAB_CHORD_DIAGRAM_BINDING")
    if is_tab_view(score):
        if len(parts) != 1 or len(staves) != 1 or next(iter(parts)) not in setups:
            raise ValueError("TAB_VIEW_SINGLE_STRING_PART")
        staff = score.staves[0]
        if staff.coordinate_policy != "tablature_string_lines" or staff.line_count != len(setups[staff.part_id].open_midi):
            raise ValueError("TAB_VIEW_STRING_GEOMETRY")
