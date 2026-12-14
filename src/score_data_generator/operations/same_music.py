"""Read-only old-cohort + same-music repair accounting; no native rendering.

Writes only its JSON stdout. New compositions outside the original cohort
cannot discharge that cohort's debt. Stored report field names stay compatible.
"""
from collections import Counter
from dataclasses import replace
import argparse
import hashlib
from pathlib import Path

from score_data_generator.composition.general import compose_general
from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.core.layout_candidates import musical_projection
from score_data_generator.core.score import Score
from score_data_generator.execution.store import content_inventory
from score_data_generator.filesystem.records import read_json
from score_data_generator.filesystem.safety import IntegrityError, read_regular
from score_data_generator.mei.general import write_general_mei
from score_data_generator.planning.factory import FactoryPlan


def require(condition, message):
    if not condition:
        raise IntegrityError("SAME_MUSIC_REPAIR_REPORT:" + message)


def repair_report(source_plan_path, source_run, repair_plan_path, repair_run):
    tracked = (source_plan_path, source_run / "run_result.json", source_run / "OUTCOMES.json",
        repair_plan_path, repair_run / "run_result.json")
    digests = {str(path): hashlib.sha256(read_regular(path, "repair accounting input")[0]).hexdigest()
        for path in tracked}
    old, new = FactoryPlan.load(source_plan_path), FactoryPlan.load(repair_plan_path)
    old_result, new_result = read_json(source_run / "run_result.json"), read_json(repair_run / "run_result.json")
    require(old_result["plan_id"] == old.plan_id and new_result["plan_id"] == new.plan_id, "PLAN_RESULT_BINDING")
    old_accepted = {p["score_id"] for p in old.parents if old_result["outcomes"][p["score_id"]]["status"] == "PASSED"}
    old_counts = Counter(feature for identity in old_accepted
        for feature in set(old_result["outcomes"][identity]["metadata"]["breadth"]["accepted_feature_keys"]))
    require(dict(sorted(old_counts.items())) == old_result["coverage"]["notation"]["parent_target_counts"],
        "ORIGINAL_ACCEPTED_OBSERVATION_COUNT")
    aggregate, aggregate_ids = old_counts.copy(), set(old_accepted)
    repairs = []
    old_by_id = {p["score_id"]: p for p in old.parents}
    new_by_id = {p["score_id"]: p for p in new.parents}
    for authority in new.content["repair_sources"]:
        identity = authority["source_parent"]["score_id"]
        require(identity in old_by_id and authority["source_plan_id"] == old.plan_id
            and authority["source_run_result_sha256"] == canonical_sha256(old_result), "IMMUTABLE_REPAIR_AUTHORITY")
        old_parent, parent = old_by_id[identity], new_by_id[identity]
        require(authority["source_parent"] == old_parent
            and authority["source_outcome"] == old_result["outcomes"][identity]
            and authority["source_outcome"]["status"] == "REJECTED", "ORIGINAL_REJECTION_PRESERVED")
        require({k: v for k, v in parent.items() if k != "layout_candidates"}
            == {k: v for k, v in old_parent.items() if k != "layout_candidates"},
            "REPAIR_CHANGED_ORIGINAL_PARENT")
        old_request, new_request = old.request(old_parent), new.request(parent)
        require({k: v for k, v in old_request.items() if k != "input_plan_id"}
            == {k: v for k, v in new_request.items() if k != "input_plan_id"}, "REQUEST_CHANGED_BEYOND_EXPLICIT_PLAN_LINK")
        outcome = new_result["outcomes"][identity]
        row = {"score_id": identity, "status": outcome["status"], "reason_code": outcome["reason_code"],
            "original_status": "REJECTED", "counted_as_independent_parent": 0}
        if outcome["status"] == "PASSED":
            require(identity not in aggregate_ids, "REPAIR_WOULD_DOUBLE_COUNT_PARENT")
            folder = repair_run / "samples" / identity
            success = read_json(folder / "SUCCESS.json")
            inventory = content_inventory(folder)
            require(success["files"] == inventory and success["content_sha256"] == canonical_sha256(inventory)
                and success["metadata"] == outcome["metadata"] and success["record_sha256"] == outcome["record_sha256"],
                "ACCEPTED_REPAIR_PAYLOAD_BINDING")
            require(success["record_sha256"] == canonical_sha256({k: v for k, v in success.items() if k != "record_sha256"}),
                "ACCEPTED_REPAIR_RECORD_IDENTITY")
            source_score, source_engraving = compose_general(old_request)
            current_score = Score.from_mapping(read_json(folder / "semantic.json"))
            require(musical_projection(source_score) == musical_projection(current_score), "COMPLETE_MUSICAL_PROJECTION_CHANGED")
            for render in outcome["metadata"]["renders"]:
                font = render["font_id"]
                original_layout = replace(source_engraving, font_id=font,
                    font_family=old.content["resource_binding"]["font_candidates"][font]["family"])
                require((folder / "fonts" / font / "score.mei").read_bytes()
                    == write_general_mei(source_score, original_layout), "ORIGINAL_SOURCE_MEI_CHANGED")
            features = set(outcome["metadata"]["breadth"]["accepted_feature_keys"])
            aggregate.update(features)
            aggregate_ids.add(identity)
            row.update(counted_as_independent_parent=1, complete_musical_projection_equal=True,
                musical_projection_sha256=canonical_sha256(musical_projection(current_score)),
                source_MEI_bytes_unchanged=True, accepted_feature_keys=sorted(features),
                font_layouts={r["font_id"]: r["layout"] for r in outcome["metadata"]["renders"]})
        repairs.append(row)
    debt = {feature: {"required_parents": count, "accepted_parents": aggregate[feature],
        "missing_parents": count - aggregate[feature]} for feature, count in old.content["target_quotas"].items()
        if aggregate[feature] < count}
    require(all(hashlib.sha256(read_regular(Path(path), "unchanged repair accounting input")[0]).hexdigest() == digest
        for path, digest in digests.items()), "INPUT_MUTATED_DURING_READ_ONLY_REPORT")
    return {"schema_version": "omr_same_music_cohort_repair_report_v1", "read_only": True,
        "source_plan_id": old.plan_id, "source_run_result_sha256": canonical_sha256(old_result),
        "repair_plan_id": new.plan_id, "repair_run_result_sha256": canonical_sha256(new_result),
        "input_file_sha256": digests, "original_counts_unchanged": old_result["counts"],
        "original_target_debt_unchanged": old_result["coverage"]["notation"]["coverage_debt"],
        "repairs": repairs, "aggregate_original_cohort": {"unique_accepted_parents": len(aggregate_ids),
            "accepted_parent_ids": sorted(aggregate_ids), "parent_target_counts": dict(sorted(aggregate.items())),
            "coverage_debt": debt, "status": "SATISFIED" if not debt else "DEBT_REMAINING"},
        "other_new_R6_parents_excluded": sorted(set(new_by_id) - {r["score_id"] for r in repairs}),
        "native_invocations": 0, "training_admitted": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-plan", "source-run", "repair-plan", "repair-run"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    print(canonical_json_bytes(repair_report(args.source_plan, args.source_run, args.repair_plan, args.repair_run)).decode())


if __name__ == "__main__":
    main()
