"""One-attack guitar bend meaning, separate from two-note legato techniques."""
from dataclasses import dataclass
from fractions import Fraction

POLICY = "fretted-single-note-bend-v1"
DISPLAY = "source-owned-tab-bend-svg-v1"
KINDS = ("bend", "bend_release")


@dataclass(frozen=True, slots=True)
class BendKnot:
    time: Fraction
    offset_semitones: int


@dataclass(frozen=True, slots=True)
class TabBend:
    bend_id: str
    kind: str
    part_id: str
    voice_id: str
    event_id: str
    note_id: str
    string_number: int
    fret: int
    amount_semitones: int
    knots: tuple[BendKnot, ...]
    policy_id: str = POLICY
    display_policy: str = DISPLAY
    playback: str = "NOT_COMPUTED"
    event_ids: tuple[str, ...] = ()
    note_ids: tuple[str, ...] = ()


def normalize_bends(value):
    from score_data_generator.notation.fretted_bends import POLICY as CHAIN_POLICY, normalize
    if type(value) is dict and value.get('policy_id')==CHAIN_POLICY:
        return normalize(value)
    if type(value) is not dict or set(value)-{"policy_id", "kinds", "amounts", "strings", "frets"}:
        raise ValueError("TAB_BEND_REQUEST_FIELDS")
    row = {"policy_id": POLICY, "kinds": list(KINDS), "amounts": [1, 2], "strings": [1, 2], "frets": [5, 10], **value}
    if row["policy_id"] != POLICY:
        raise ValueError("TAB_BEND_REQUEST_POLICY")
    for name, choices, expected in (("kinds", KINDS, str), ("amounts", (1, 2), int),
            ("strings", range(1, 7), int), ("frets", range(1, 13), int)):
        values = row[name]
        if (type(values) is not list or not 1 <= len(values) <= 6
                or any(type(v) is not expected or v not in choices for v in values)
                or len(set(values)) != len(values)):
            raise ValueError("TAB_BEND_REQUEST_"+name.upper())
    return row


def make_bends(score, intent, assignments):
    request = intent["tablature"].get("bends")
    if request is None:
        return ()
    from score_data_generator.notation.fretted_bends import POLICY as CHAIN_POLICY, resolve
    if request['policy_id']==CHAIN_POLICY:
        from .wire import json_value, _wire_value
        return tuple(_wire_value(TabBend,r,'tablature.bend') for r in resolve(score.as_mapping(),request,json_value(assignments)))
    by_note = {a.note_id: a for a in assignments}
    parts = {p.part_id for p in score.parts if p.instrument_id == "guitar"}
    staves = {s.staff_id: s for s in score.staves}
    result = []
    for part in sorted(parts):
        events = sorted((e for e in score.events if staves[e.semantic_staff_id].part_id == part),
            key=lambda e: (e.measure_index, e.onset))
        for measure in sorted({e.measure_index for e in events}):
            techniques=intent['tablature'].get('techniques',{})
            if techniques.get('policy_id')=='same-string-legato-v2' and measure not in techniques['bend_measures']:continue
            candidates = [e for e in events if e.measure_index == measure and len(e.notes) == 1 and e.duration >= Fraction(1, 8)]
            if not candidates:
                continue
            event = candidates[0]
            assigned = by_note[event.notes[0].note_id]
            ordinal = len(result)
            kind = request["kinds"][ordinal % len(request["kinds"])]
            amount = request["amounts"][(ordinal//len(request["kinds"])) % len(request["amounts"])]
            d = event.duration
            knots = ((BendKnot(Fraction(0), 0), BendKnot(d/3, amount), BendKnot(2*d/3, amount), BendKnot(d, 0))
                if kind == "bend_release" else (BendKnot(Fraction(0), 0), BendKnot(d/2, amount), BendKnot(d, amount)))
            result.append(TabBend("bend_"+event.event_id, kind, part, event.voice_id, event.event_id,
                event.notes[0].note_id, assigned.string_number, assigned.fret, amount, knots))
    if not result or not set(request["kinds"]) <= {r.kind for r in result} or not set(request["amounts"]) <= {r.amount_semitones for r in result}:
        raise ValueError("TAB_BEND_ACTIVE_PHRASE_BUDGET")
    return tuple(result)
