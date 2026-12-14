"""Read recorded requests and per-font/view observations using live notation metadata."""
from collections import defaultdict

from score_data_generator.notation.registry import control_vocabulary


def notation_support(result, plan=None):
    parents = {p["score_id"]: p for p in plan.parents} if plan else {}
    requested, actual, outcomes = defaultdict(list), defaultdict(lambda: defaultdict(set)), result.get("outcomes", {})
    for identity, parent in parents.items():
        for target in parent.get("intent", {}).get("targets", ()):
            outcome = outcomes.get(identity, {})
            requested[target].append({"source_id": identity, "family": parent["family"],
                "status": outcome.get("status", "NOT_OBSERVED"), "reason_code": outcome.get("reason_code")})
    for identity, outcome in outcomes.items():
        if outcome["status"] != "PASSED":
            continue
        metadata = outcome["metadata"]
        family = metadata.get("music", {}).get("family", parents.get(identity, {}).get("family", "NOT_RECORDED"))
        products = [("full_score", metadata), *((v["view_id"], v["metadata"]) for v in metadata.get("score_views", ()))]
        for view_id, product in products:
            for font, facts in product.get("breadth", {}).get("fonts", {}).items():
                for target in facts.get("feature_keys", ()):
                    actual[target][(family, font, view_id)].add(identity)
    rows = []
    for spec in control_vocabulary(include_percussion=True, include_piano_marks=True, include_opt_in=True):
        target = spec.feature_key
        observed_ids = set().union(*actual[target].values()) if actual[target] else set()
        requests = requested[target]
        statuses = [{**r, "request_status": "REQUESTED_ACCEPTED_OBSERVED" if r["source_id"] in observed_ids else
            "REQUESTED_REJECTED" if r["status"] == "REJECTED" else "REQUESTED_UNOBSERVED"} for r in requests]
        rows.append({"feature": target, "implementation": "BOUNDED_IMPLEMENTED",
            "common_policy_requestability": "REQUESTABLE" if spec.common_request else "NOT_IMPLEMENTED_IN_COMMON_REQUEST",
            "applicability": spec.request_scope, "attachments": list(spec.attachments),
            "performance": spec.performance_policy, "request_status": "NOT_REQUESTED" if not requests else
                "REQUESTED_ACCEPTED_OBSERVED" if any(r["source_id"] in observed_ids for r in requests) else
                "REQUESTED_REJECTED" if any(r["status"] == "REJECTED" for r in requests) else "REQUESTED_UNOBSERVED",
            "request_outcomes": statuses, "accepted_distinct_sources": len(observed_ids),
            "accepted_source_ids": sorted(observed_ids), "observed_scenes": [
                {"family": family, "font_id": font, "view_id": view, "distinct_sources": len(ids), "source_ids": sorted(ids)}
                for (family, font, view), ids in sorted(actual[target].items())],
            "observation_basis": "accepted per-font/view feature facts; source IDs are deduplicated, no fresh payload verification"})
    return rows


def common_notation_summary(outcomes):
    """Aggregate accepted exact witnesses, retaining source/font/view/page units."""
    features, directions, hands, roles, examples = defaultdict(set), defaultdict(set), defaultdict(set), defaultdict(set), []
    for identity, outcome in outcomes.items():
        if outcome["status"] != "PASSED":
            continue
        metadata = outcome["metadata"]
        products = [("full_score", metadata), *((v["view_id"], v["metadata"]) for v in metadata.get("score_views", ()))]
        for view_id, product in products:
            for font, facts in product.get("breadth", {}).get("fonts", {}).items():
                for witness in facts.get("common_notation_witnesses", ()):
                    feature = witness["feature"]
                    features[feature].add(identity)
                    endpoint = witness.get("endpoint_pitch")
                    if endpoint:
                        directions[feature + ":" + endpoint["written_direction"]].add(identity)
                    hand = witness.get("piano_mark_owner", {}).get("hand")
                    if hand:
                        hands[hand + ":" + feature].add(identity)
                    for fragment in witness["fragments"]:
                        if "boundary_role" in fragment:
                            roles[feature + ":" + fragment["boundary_role"]].add(identity)
                    examples.append({"source_id": identity, "family": metadata["music"]["family"],
                        "font_id": font, "view_id": view_id, **witness})
    return {"unit": "independent accepted source; variants do not add music", "actual_feature_source_ids": {
        k: sorted(v) for k, v in sorted(features.items())}, "gliss_direction_source_ids": {
        k: sorted(v) for k, v in sorted(directions.items())}, "hand_fingering_source_ids": {
        k: sorted(v) for k, v in sorted(hands.items())}, "boundary_role_source_ids": {
        k: sorted(v) for k, v in sorted(roles.items())}, "exact_witnesses": examples}
