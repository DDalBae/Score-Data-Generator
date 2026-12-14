"""Read and bind existing run metadata and actual published payloads."""
from pathlib import Path

from score_data_generator.contracts import canonical_sha256
from score_data_generator.execution.store import content_inventory
from score_data_generator.filesystem.records import read_json
from score_data_generator.filesystem.safety import IntegrityError


def require(condition: bool, message: str) -> None:
    if not condition:
        raise IntegrityError("NATIVE_SCHEDULE_ACCEPTANCE:" + message)


def stable_run_result(result: dict) -> dict:
    return {key: result[key] for key in ("plan_id", "execution_binding", "outcomes", "coverage")}


def verified_payload_records(root: Path, plan, result: dict) -> dict:
    """Verify and compare all actual published payloads, not just reported flags."""
    records = {}
    published = root / "samples"
    for parent in plan.parents:
        sample_id = parent["score_id"]
        folder = published / sample_id
        outcome = result["outcomes"][sample_id]
        if outcome["status"] != "PASSED":
            require(not folder.exists(), "REJECTED_CANDIDATE_WAS_PUBLISHED")
            continue
        record = read_json(folder / "SUCCESS.json")
        identity = {key: value for key, value in record.items() if key != "record_sha256"}
        require(record["record_sha256"] == canonical_sha256(identity), "SUCCESS_RECORD_HASH")
        require(record["record_sha256"] == outcome["record_sha256"], "SUCCESS_OUTCOME_BINDING")
        require(record["metadata"] == outcome["metadata"], "SUCCESS_METADATA_BINDING")
        require(record["plan_id"] == plan.plan_id and record["sample_id"] == sample_id,
            "SUCCESS_INPUT_BINDING")
        inventory = content_inventory(folder)
        require(record["files"] == inventory, "ACTUAL_PAYLOAD_INVENTORY")
        require(record["content_sha256"] == canonical_sha256(inventory), "ACTUAL_PAYLOAD_HASH")
        records[sample_id] = record
    require({path.name for path in published.iterdir()} == set(records), "UNPLANNED_PUBLISHED_SAMPLE")
    require(not any((root / ".staging").iterdir()), "NONEMPTY_TERMINAL_STAGING")
    return records


def run_observations(root):
    """Read existing metadata only; never construct the mutating store/journal."""
    from types import SimpleNamespace
    from score_data_generator.filesystem.records import read_json
    from score_data_generator.filesystem.safety import IntegrityError, directory, files, safe_parts
    from score_data_generator.planning.factory import FactoryPlan
    from score_data_generator.execution.run_journal import validate_journal
    from score_data_generator.execution.rejection_diagnostics import verify_rejection_diagnostics
    root, identity = directory(root.absolute(), "support query run")
    owner, result = read_json(root / "RUN.json"), read_json(root / "run_result.json")
    saved_plan = dict(owner["plan"])
    binding = saved_plan.pop("execution_binding")
    plan = FactoryPlan.from_mapping(saved_plan)
    if result["plan_id"] != plan.plan_id or result["execution_binding"] != binding:
        raise IntegrityError("SUPPORT_QUERY_RUN_BINDING")
    journal = validate_journal(read_json(root / "OUTCOMES.json"), plan, binding)
    if result["outcomes"] != journal["outcomes"]:
        raise IntegrityError("SUPPORT_QUERY_RESULT_JOURNAL_MISMATCH")
    def check_owner():
        if directory(root, "support query run")[1] != identity or read_json(root / "RUN.json") != owner:
            raise IntegrityError("SUPPORT_QUERY_OWNER_CHANGED")
    def sample_path(sample_id):
        if len(safe_parts(sample_id, "support query sample")) != 1:
            raise IntegrityError("SUPPORT_QUERY_SAMPLE_PATH")
        return root / "samples" / sample_id
    diagnostic_root = root / "diagnostics/rejections"
    options = {"plan": plan}
    if plan.content["schema_version"] in {"sdg_factory_plan"}:
        # Adapter exposes only the safety checks needed by the existing reader.
        store = SimpleNamespace(root=root, _check_owner=check_owner, sample_path=sample_path)
        options["diagnostic_summary"] = verify_rejection_diagnostics(store, plan, binding,
            SimpleNamespace(attempts=journal["attempts"]))
        options["diagnostics"] = [read_json(path) for path in files(diagnostic_root)] if diagnostic_root.exists() else []
    check_owner()
    return result, options
