"""Independent source/lineage rejection for source-complete beat abbreviations."""
from copy import deepcopy

import pytest

from score_data_generator.composition.general import compose_general
from score_data_generator.composition.musical import build_musical_intent
from score_data_generator.dataset.beat_repeats import (
    validate_origin_repeats, validate_repeat_source, validate_requested_repeats,
)
from score_data_generator.notation.beat_repeats import ALGORITHM, POLICY


def source(cell="quarter_note"):
    targets = ([{"measure_index": 2, "beat_index": 2, "source_cell": cell},
                {"measure_index": 3, "beat_index": 4, "source_cell": cell}]
        if cell == "quarter_note" else
               [{"measure_index": 2, "beat_index": 4, "source_cell": cell},
                {"measure_index": 3, "beat_index": 2, "source_cell": cell}])
    policy = {"policy_id": POLICY, "targets": targets}
    intent = build_musical_intent("lead_sheet", measure_count=4, rest_plan="none",
        concert_fifths=0 if cell == "quarter_note" else 1, beat_repeats=policy)
    score, _ = compose_general({"score_id": "beat_reader_case", "input_plan_id": "beat_reader_test",
        "seed": 2026092304 if cell == "quarter_note" else 2026092305,
        "engraving_seed": 31, "family": "lead_sheet", "split": "train",
        "page_count": 1, "intent": intent, "complexity": "medium"})
    return score.as_mapping(), policy


@pytest.mark.parametrize("cell", ["quarter_note", "eighth_rest_note"])
def test_reader_recomputes_same_measure_source_and_request(cell):
    wire, policy = source(cell)
    result = validate_repeat_source(wire)
    assert result["repeat_count"] == 2
    assert result["quarter_beats"] == 16
    assert result["printed_playback"] == "NOT_COMPUTED"
    validate_requested_repeats(wire, wire, policy)
    assert all(row["antecedent_measure_id"] == row["target_measure_id"]
        for row in wire["beat_repeats"]["repeats"])
    assert all(len(row["target_event_ids"]) == (1 if cell == "quarter_note" else 2)
        for row in wire["beat_repeats"]["repeats"])


@pytest.mark.parametrize("mutation", ["pitch", "spelling", "rest", "onset", "order",
    "correspondence", "carrier", "harmony", "fake_id", "source_event_id"])
def test_resealed_source_mutation_rejects(mutation):
    wire, _ = source("eighth_rest_note")
    wire = deepcopy(wire)
    row = wire["beat_repeats"]["repeats"][0]
    events = {event["event_id"]: event for event in wire["events"]}
    target = [events[identity] for identity in row["target_event_ids"]]
    note = target[1]["notes"][0]
    if mutation == "pitch": note["sounding_midi"] += 1
    elif mutation == "spelling": note["written_pitch"]["step"] = "f"
    elif mutation == "rest": target[0].update(kind="note", notes=deepcopy(target[1]["notes"]))
    elif mutation == "onset": target[1]["onset"]["numerator"] += 1
    elif mutation == "order": row["target_event_ids"].reverse()
    elif mutation == "correspondence": row["event_correspondence"].reverse()
    elif mutation == "carrier": row["print_representation"] = "notehead"
    elif mutation == "harmony":
        harmony = max((h for h in wire["harmonies"] if h["anchor"]["measure_index"] == 2),
            key=lambda h: h["anchor"]["onset"]["numerator"] / h["anchor"]["onset"]["denominator"])
        harmony["anchor"]["onset"] = {"numerator": 5, "denominator": 8}
    elif mutation == "fake_id": note["note_id"] = wire["events"][0]["notes"][0]["note_id"]
    else: target[1]["source_event_id"] = wire["events"][0]["source_event_id"]
    with pytest.raises(ValueError, match="BEAT_REPEAT"):
        validate_repeat_source(wire)


def test_request_and_algorithm_lineage_are_required():
    wire, policy = source()
    with pytest.raises(ValueError, match="BEAT_REPEAT_REQUEST_REQUIRED"):
        validate_requested_repeats(wire, wire, None)
    removed = {k: v for k, v in wire.items() if k != "beat_repeats"}
    with pytest.raises(ValueError, match="BEAT_REPEAT_REQUEST_REQUIRED"):
        validate_requested_repeats(removed, removed, policy)
    parents = [{"source_beat_repeats": policy}]
    validate_origin_repeats({"algorithms": {"beat_repeats": ALGORITHM}}, parents)
    with pytest.raises(ValueError, match="BEAT_REPEAT_SOURCE_ALGORITHM_BINDING"):
        validate_origin_repeats({"algorithms": {}}, parents)
