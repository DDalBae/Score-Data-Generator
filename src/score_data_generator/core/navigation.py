"""Bounded printed-order navigation, separate from native MIDI realization.

Repeat/ending owners are score-level measure boundaries, never note controls.
The supported grammar has disjoint nonnested repeat regions, two endings,
and at most one D.C./D.S. jump. Repeats after a jump are explicitly skipped;
the last ending is then selected. Traversal visits do not duplicate print truth.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class RepeatRegion:
    repeat_id: str
    start_measure: int
    end_measure: int
    times: int = 2


@dataclass(frozen=True, slots=True)
class EndingSpan:
    ending_id: str
    repeat_id: str
    start_measure: int
    end_measure: int
    passes: tuple[int, ...]
    closed: bool = True


@dataclass(frozen=True, slots=True)
class NavigationMark:
    mark_id: str
    kind: str
    measure_index: int
    target_id: str | None = None


@dataclass(frozen=True, slots=True)
class RepeatNavigation:
    repeats: tuple[RepeatRegion, ...] = ()
    endings: tuple[EndingSpan, ...] = ()
    marks: tuple[NavigationMark, ...] = ()
    after_jump_repeats: str = "skip"
    max_steps: int = 128
    max_visits_per_measure: int = 8
    policy_id: str | None = field(default=None, metadata={"omit_none": True})


def navigation_ids(nav: RepeatNavigation) -> tuple[str, ...]:
    return tuple(r.repeat_id for r in nav.repeats) + tuple(e.ending_id for e in nav.endings) + tuple(m.mark_id for m in nav.marks)


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError("NAVIGATION_" + reason)


def validate_navigation(nav: RepeatNavigation, measure_numbers: tuple[int, ...]) -> None:
    _require(isinstance(nav, RepeatNavigation), "TYPE")
    if nav.policy_id is not None:
        from .navigation_plan import validate
        validate(nav, measure_numbers)
        return
    _require(bool(measure_numbers) and measure_numbers == tuple(range(1, len(measure_numbers) + 1)), "PRINTED_ORDER")
    _require(nav.after_jump_repeats == "skip", "UNSUPPORTED_AFTER_JUMP_REPEAT_POLICY")
    _require(type(nav.max_steps) is int and 1 <= nav.max_steps <= 256, "STEP_BUDGET")
    _require(type(nav.max_visits_per_measure) is int and 1 <= nav.max_visits_per_measure <= 16, "VISIT_BUDGET")
    identities = navigation_ids(nav)
    _require(all(isinstance(i, str) and i for i in identities) and len(set(identities)) == len(identities), "DUPLICATE_OR_EMPTY_ID")
    numbers = set(measure_numbers)
    repeats = {r.repeat_id: r for r in nav.repeats}
    footprints = []
    for repeat in nav.repeats:
        _require(type(repeat.start_measure) is int and type(repeat.end_measure) is int
            and repeat.start_measure in numbers and repeat.end_measure in numbers, "REPEAT_TARGET_MISSING")
        _require(repeat.start_measure < repeat.end_measure, "REPEAT_ORDER")
        _require(type(repeat.times) is int and repeat.times in {2, 3}, "REPEAT_TIMES")
        endings = sorted((e for e in nav.endings if e.repeat_id == repeat.repeat_id), key=lambda e: e.start_measure)
        if endings:
            _require(repeat.times == 2 and len(endings) == 2, "UNSUPPORTED_ENDING_PASSES")
            first, last = endings
            _require(first.passes == (1,) and last.passes == (2,), "ENDING_PASS_SELECTION")
            _require(repeat.start_measure < first.start_measure <= first.end_measure == repeat.end_measure,
                "FIRST_ENDING_REPEAT_BOUNDARY")
            _require(last.start_measure == repeat.end_measure + 1, "LAST_ENDING_REPEAT_BOUNDARY")
        footprints.append((repeat.start_measure, max([repeat.end_measure] + [e.end_measure for e in endings])))
    for ending in nav.endings:
        _require(ending.repeat_id in repeats, "ENDING_REPEAT_MISSING")
        _require(type(ending.start_measure) is int and type(ending.end_measure) is int
            and ending.start_measure in numbers and ending.end_measure in numbers
            and ending.start_measure <= ending.end_measure, "ENDING_TARGET_OR_ORDER")
        _require(type(ending.closed) is bool and type(ending.passes) is tuple
            and all(type(p) is int for p in ending.passes), "ENDING_TYPE")
    ordered = sorted(footprints)
    _require(all(left[1] < right[0] for left, right in zip(ordered, ordered[1:])), "NESTED_OR_OVERLAPPING_REPEATS")
    marks = {m.mark_id: m for m in nav.marks}
    allowed = {"segno", "coda", "fine", "to_coda", "dc_al_fine", "ds_al_coda"}
    by_kind = {}
    for mark in nav.marks:
        _require(mark.kind in allowed, "UNSUPPORTED_MARK")
        _require(type(mark.measure_index) is int and mark.measure_index in numbers, "MARK_MEASURE_MISSING")
        _require(mark.kind not in by_kind, "AMBIGUOUS_MARK")
        by_kind[mark.kind] = mark
        if mark.kind in {"segno", "coda", "fine", "dc_al_fine"}:
            _require(mark.target_id is None, "UNEXPECTED_MARK_TARGET")
        else:
            _require(mark.target_id in marks, "JUMP_TARGET_MISSING")
    jumps = [m for m in nav.marks if m.kind in {"dc_al_fine", "ds_al_coda"}]
    _require(len(jumps) <= 1, "MULTIPLE_JUMPS")
    if "dc_al_fine" in by_kind:
        _require("fine" in by_kind and by_kind["fine"].measure_index < by_kind["dc_al_fine"].measure_index,
            "DC_FINE_TARGET_OR_ORDER")
        _require(not ({"to_coda", "coda", "segno"} & set(by_kind)), "AMBIGUOUS_DC_MARKS")
    if "ds_al_coda" in by_kind:
        jump = by_kind["ds_al_coda"]
        _require({"segno", "to_coda", "coda"} <= set(by_kind), "DS_CODA_TARGETS_MISSING")
        segno, to_coda, coda = (by_kind[k] for k in ("segno", "to_coda", "coda"))
        _require(jump.target_id == segno.mark_id and to_coda.target_id == coda.mark_id, "WRONG_JUMP_TARGET_KIND")
        _require(segno.measure_index <= to_coda.measure_index < jump.measure_index < coda.measure_index,
            "DS_CODA_ORDER")
        if "fine" in by_kind:
            _require(by_kind["fine"].measure_index >= coda.measure_index, "DS_FINE_BEFORE_CODA")
    elif "to_coda" in by_kind:
        raise ValueError("NAVIGATION_TO_CODA_WITHOUT_DS")


def playback_traversal(score) -> dict:
    """Derive each finite playback visit from score semantics, not renderer flags."""
    nav = score.navigation
    if nav.policy_id is not None:
        from .navigation_plan import traversal
        return traversal(score)
    measures = {m.number: m for m in score.measures}
    validate_navigation(nav, tuple(measures))
    repeats = {r.repeat_id: r for r in nav.repeats}
    repeat_ends = {r.end_measure: r for r in nav.repeats}
    ending_starts = {e.start_measure: e for e in nav.endings}
    marks_by_id = {m.mark_id: m for m in nav.marks}
    marks = {(m.measure_index, m.kind): m for m in nav.marks}
    passes = {r.repeat_id: 1 for r in nav.repeats}
    visits, counts = [], Counter()
    index, steps, jumped, coda_taken = 1, 0, False, False
    offset = Fraction(0)
    while index <= len(measures):
        steps += 1
        _require(steps <= nav.max_steps, "STEP_LIMIT_EXCEEDED")
        ending = ending_starts.get(index)
        if ending and passes[ending.repeat_id] not in ending.passes:
            index = ending.end_measure + 1
            continue
        counts[index] += 1
        _require(counts[index] <= nav.max_visits_per_measure, "VISIT_LIMIT_EXCEEDED")
        owner = next((r.repeat_id for r in nav.repeats if r.start_measure <= index <= r.end_measure), None)
        owner = owner or next((e.repeat_id for e in nav.endings if e.start_measure <= index <= e.end_measure), None)
        measure = measures[index]
        visits.append({"visit_id": f"visit_{len(visits) + 1:04d}_m{index:03d}",
            "measure_id": measure.measure_id, "measure_index": index,
            "offset": {"numerator": offset.numerator, "denominator": offset.denominator},
            "duration": {"numerator": measure.duration.numerator, "denominator": measure.duration.denominator},
            "repeat_id": owner, "repeat_pass": passes[owner] if owner else None, "after_jump": jumped})
        offset += measure.duration
        if jumped and (index, "fine") in marks:
            break
        to_coda = marks.get((index, "to_coda"))
        if jumped and not coda_taken and to_coda:
            index = marks_by_id[to_coda.target_id].measure_index
            coda_taken = True
            continue
        jump = marks.get((index, "dc_al_fine")) or marks.get((index, "ds_al_coda"))
        if jump and not jumped:
            jumped = True
            passes = {identity: repeat.times for identity, repeat in repeats.items()}
            index = 1 if jump.kind == "dc_al_fine" else marks_by_id[jump.target_id].measure_index
            continue
        repeat = repeat_ends.get(index)
        if repeat and not jumped and passes[repeat.repeat_id] < repeat.times:
            passes[repeat.repeat_id] += 1
            index = repeat.start_measure
            continue
        index += 1
    _require(all(any(v["measure_index"] == mark.measure_index for v in visits) for mark in nav.marks),
        "UNREACHABLE_MARK")
    return {"schema_version": "omr_playback_traversal_core_v2", "policy": "bounded_score_level_skip_repeats_after_jump_v1",
        "printed_order": [m.measure_id for m in score.measures], "visits": visits,
        "printed_measure_count": len(measures), "playback_visit_count": len(visits),
        "jump_taken": jumped, "coda_taken": coda_taken, "steps": steps,
        "performance_realization": "METRICAL_ORDER_ONLY_NOT_HUMAN_ORNAMENT_REALIZATION"}


def navigation_for_profile(profile: str, score_id: str, measure_count: int) -> RepeatNavigation:
    """Allocate structure only; this contains no stored notes or music fixture."""
    prefix = "nav_" + score_id
    if type(profile) is dict:
        from .navigation_plan import from_request
        return from_request(profile, score_id, measure_count)
    if profile == "none":
        return RepeatNavigation()
    if profile == "basic_repeat":
        result = RepeatNavigation(repeats=(RepeatRegion(prefix + "_r1", 1, measure_count, 3),))
    elif profile == "combined_repeat":
        split = measure_count // 2
        result = RepeatNavigation(repeats=(RepeatRegion(prefix + "_r1", 1, split, 2),
            RepeatRegion(prefix + "_r2", split + 1, measure_count, 2)))
    elif profile == "ending":
        _require(measure_count >= 6, "ENDING_NEEDS_SIX_MEASURES")
        repeat = RepeatRegion(prefix + "_r1", 1, 4, 2)
        result = RepeatNavigation(repeats=(repeat,), endings=(EndingSpan(prefix + "_e1", repeat.repeat_id, 3, 4, (1,)),
            EndingSpan(prefix + "_e2", repeat.repeat_id, 5, 6, (2,), False)))
    elif profile == "dc_al_fine":
        result = RepeatNavigation(marks=(NavigationMark(prefix + "_fine", "fine", measure_count // 2),
            NavigationMark(prefix + "_dc", "dc_al_fine", measure_count)))
    elif profile == "ds_al_coda":
        _require(measure_count >= 6, "DS_NEEDS_SIX_MEASURES")
        result = RepeatNavigation(marks=(NavigationMark(prefix + "_segno", "segno", 2),
            NavigationMark(prefix + "_tocoda", "to_coda", 3, prefix + "_coda"),
            NavigationMark(prefix + "_ds", "ds_al_coda", 4, prefix + "_segno"),
            NavigationMark(prefix + "_coda", "coda", 5), NavigationMark(prefix + "_fine", "fine", measure_count)))
    else:
        raise ValueError("NAVIGATION_UNSUPPORTED_PROFILE:" + profile)
    validate_navigation(result, tuple(range(1, measure_count + 1)))
    return result
