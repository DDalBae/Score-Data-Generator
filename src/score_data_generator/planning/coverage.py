"""Observed music versus render/degradation coverage, with lineage deduplication."""
from __future__ import annotations

from collections import Counter
from typing import Any

from score_data_generator.contracts import canonical_sha256


def semantic_fingerprint(graph: dict[str, Any]) -> str:
    """Exact musical identity excluding seed, file IDs and split/plan provenance."""
    event_indices = {event["event_id"]: i for i, event in enumerate(graph["events"])}
    events = [{key: value for key, value in event.items()
        if key not in {"event_id", "source_event_id", "beam_group_id"}}
        for event in graph["events"]]
    relations = [{"kind": relation["kind"], "value": relation["value"],
        "events": [event_indices[item] for item in relation["event_ids"]],
        "staff": relation["semantic_staff_id"], "voice": relation["voice_id"]}
        for relation in graph["relations"]]
    beams = {}
    for i, event in enumerate(graph["events"]):
        if event["beam_group_id"] is not None:
            beams.setdefault(event["beam_group_id"], []).append(i)
    states = [{key: value for key, value in state.items() if key != "state_id"}
              for state in graph["state_timeline"]]
    return canonical_sha256({"family": graph["family"], "time_unit": graph["time_unit"],
        "events": events, "relations": relations, "beams": list(beams.values()),
        "states": states, "staves": graph["staves"], "parts": graph["parts"],
        "voices": graph["voices"]})


def observed_music(graph: dict[str, Any]) -> dict[str, Any]:
    events = graph["events"]
    return {"family": graph["family"], "event_count": len(events),
        "event_kinds": dict(sorted(Counter(e["kind"] for e in events).items())),
        "durations": sorted({str(e["duration"]["numerator"]) + "/" +
            str(e["duration"]["denominator"]) for e in events}),
        "pitch_steps": sorted({e["written_pitch"]["step"] for e in events if e["written_pitch"]}),
        "relation_kinds": sorted({r["kind"] for r in graph["relations"]}),
        "staff_line_counts": sorted({s["line_count"] for s in graph["staves"]}),
        "staff_count": len(graph["staves"]), "voice_count": len(graph["voices"])}


class CoverageLedger:
    """Only successful parent publication enters musical coverage."""

    def __init__(self):
        self.parents: dict[str, dict] = {}
        self.children: dict[str, dict] = {}
        self.fingerprints: dict[str, str] = {}
        self.rejections: dict[str, str] = {}

    def add_parent(self, parent_id: str, metadata: dict) -> bool:
        required = {"semantic_fingerprint", "split", "music", "render"}
        if not required <= metadata.keys():
            raise ValueError("successful parent coverage metadata missing")
        if parent_id in self.parents:
            if self.parents[parent_id] != metadata:
                raise ValueError("coverage identity collision")
            return False
        fingerprint = metadata["semantic_fingerprint"]
        if fingerprint in self.fingerprints:
            previous = self.parents[self.fingerprints[fingerprint]]
            reason = "CROSS_SPLIT_SEMANTIC_DUPLICATE" if previous["split"] != metadata["split"] else "SEMANTIC_DUPLICATE"
            self.reject(parent_id, reason)
            raise ValueError(reason)
        self.parents[parent_id] = metadata
        self.fingerprints[fingerprint] = parent_id
        return True

    def add_child(self, child_id: str, parent_id: str, split: str, preset: str) -> bool:
        if parent_id not in self.parents or self.parents[parent_id]["split"] != split:
            raise ValueError("child lineage/split ownership differs")
        if preset not in {"mild_scan", "smooth_page_warp"}:
            raise ValueError("unsupported degradation coverage")
        metadata = {"parent_id": parent_id, "split": split, "preset": preset}
        if child_id in self.children:
            if self.children[child_id] != metadata:
                raise ValueError("child coverage identity collision")
            return False
        self.children[child_id] = metadata
        return True

    def reject(self, candidate_id: str, reason: str) -> None:
        if candidate_id in self.parents or candidate_id in self.children:
            raise ValueError("cannot reject previously successful identity")
        self.rejections[candidate_id] = reason

    def as_mapping(self) -> dict:
        clean_count = sum(value["render"].get("page_count", 1) for value in self.parents.values())
        return {"schema_version": "omr_observed_coverage_core_v0",
            "musical_parent_count": len(self.parents), "clean_render_count": clean_count,
            "total_image_count": clean_count + len(self.children),
            "degradation_child_count": len(self.children),
            "musical": {key: value["music"] for key, value in sorted(self.parents.items())},
            "render": dict(sorted(Counter(value["render"]["font"] for value in self.parents.values()).items())),
            "degradation": dict(sorted(Counter(value["preset"] for value in self.children.values()).items())),
            "split_parent_counts": dict(sorted(Counter(value["split"] for value in self.parents.values()).items())),
            "semantic_duplicate_policy": "EXACT_MUSIC_FINGERPRINT_REJECT_CROSS_SPLIT",
            "rejections": dict(sorted(self.rejections.items())),
            "children_inflate_musical_coverage": False}
