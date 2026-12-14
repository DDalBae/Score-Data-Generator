"""Optional v4 failure receipts, outside accepted payloads and the old journal.

The counter records entry into native loadData, not pages, toolkit setup, or
successful layouts. A lost/setup worker has UNKNOWN counts, never a guessed zero.
Absence on historical runs is NOT_RECORDED; reading never backfills evidence.
"""
from copy import deepcopy
import re

from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.notation.instrument_registry import MAX_ENSEMBLE_PARTS
from score_data_generator.filesystem.records import publish_report, read_json, safe_mkdir_chain
from score_data_generator.filesystem.safety import IntegrityError, files, read_regular

SCHEMA = "omr_rejection_diagnostic_sidecar_v1"
WORKER_SCHEMA = "omr_worker_rejection_diagnostic_v1"
WORKER_SCHEMA_V2 = "omr_worker_rejection_diagnostic_v2"
WORKER_SCHEMA_V3 = "omr_worker_rejection_diagnostic_v3"
MAX_BYTES = 16384
MAX_VIEW_FONTS = 3 * (1 + MAX_ENSEMBLE_PARTS)
MAX_BYTES_V3 = max(49152, MAX_VIEW_FONTS * 8 * 440 + 4096)
MAX_LOADS_PER_LAYOUT_V3 = 2
FAILURES = {"REJECTED", "RETRYABLE_FAILURE", "FATAL"}
UNKNOWN = {"schema_version": WORKER_SCHEMA, "counter_status": "UNKNOWN_NO_TERMINAL_WORKER_COUNTER",
    "native_load_calls": None, "fonts": []}


def _require(condition, message):
    if not condition:
        raise IntegrityError("REJECTION_DIAGNOSTIC_" + message)


def _token(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,120}", value) is not None


def _byte_bound(diagnostic):
    return MAX_BYTES_V3 if diagnostic["schema_version"] == WORKER_SCHEMA_V3 else MAX_BYTES


def validate_worker_diagnostic(value):
    _require(type(value) is dict and set(value) == {
        "schema_version", "counter_status", "native_load_calls", "fonts"}, "WORKER_SCHEMA")
    _require(value["schema_version"] in {WORKER_SCHEMA, WORKER_SCHEMA_V2, WORKER_SCHEMA_V3}, "WORKER_SCHEMA")
    v6 = value["schema_version"] == WORKER_SCHEMA_V3
    extended_layout = value["schema_version"] in {WORKER_SCHEMA_V2, WORKER_SCHEMA_V3}
    if value["counter_status"] == "UNKNOWN_NO_TERMINAL_WORKER_COUNTER":
        _require(value == UNKNOWN, "UNKNOWN_COUNTER")
        return deepcopy(value)
    _require(value["counter_status"] == "EXACT_LOAD_DATA_ENTRIES", "COUNTER_STATUS")
    count, fonts = value["native_load_calls"], value["fonts"]
    # The wire ceiling covers current all-parts scores and the three-font catalog.
    # _validate_plan_prefix checks the actual parent, font order and per-view candidates.
    _require(type(count) is int and 0 <= count <= (
        MAX_VIEW_FONTS * 8 * MAX_LOADS_PER_LAYOUT_V3 if v6 else 24 if extended_layout else 12), "COUNTER_BOUND")
    _require(type(fonts) is list and len(fonts) <= (MAX_VIEW_FONTS if v6 else 3), "FONT_BOUND")
    for font in fonts:
        fields = {"font_id", "attempts", "view_id"} if v6 else {"font_id", "attempts"}
        _require(type(font) is dict and set(font) == fields
            and _token(font["font_id"]), "FONT_SCHEMA")
        if v6:
            from score_data_generator.notation.repeat_display import repeat_control_index
            from score_data_generator.notation.ossia import view_index as ossia_view_index
            from score_data_generator.notation.ensemble_display import is_view as ensemble_view
            _require(type(font["view_id"]) is str and (font["view_id"] in {"full_score", "compact_satb", "part_002_uncompressed"}
                or repeat_control_index(font['view_id']) is not None
                or ossia_view_index(font['view_id']) is not None
                or ensemble_view(font['view_id'])
                or re.fullmatch(r"part_[0-9]{3}_cue", font["view_id"]) is not None
                or re.fullmatch(r"(?:part|tab)_[0-9]{3}", font["view_id"]) is not None), "VIEW_ID")
        attempts = font["attempts"]
        _require(type(attempts) is list and len(attempts) <= (8 if extended_layout else 4), "LAYOUT_BOUND")
        for index, row in enumerate(attempts):
            _require(type(row) is dict and set(row) == {
                "candidate_id", "candidate_sha256", "status", "reason_code"}, "LAYOUT_SCHEMA")
            _require(_token(row["candidate_id"]) and _token(row["reason_code"])
                and type(row["candidate_sha256"]) is str
                and re.fullmatch(r"[0-9a-f]{64}", row["candidate_sha256"]) is not None, "LAYOUT_FIELDS")
            _require(row["status"] in {"REJECTED", "SELECTED"}, "LAYOUT_STATUS")
            if row["status"] == "SELECTED":
                _require(index == len(attempts) - 1 and row["reason_code"] == "PASSED", "SELECTED_PREFIX")
    _require(len(canonical_json_bytes(value)) <= _byte_bound(value), "BYTE_BOUND")
    return deepcopy(value)


def worker_diagnostic(native_load_calls, fonts, *, core_version=4):
    _require(core_version in {4, 5, 6}, "CORE_VERSION")
    schema = {4: WORKER_SCHEMA, 5: WORKER_SCHEMA_V2, 6: WORKER_SCHEMA_V3}[core_version]
    return validate_worker_diagnostic({"schema_version": schema,
        "counter_status": "EXACT_LOAD_DATA_ENTRIES", "native_load_calls": native_load_calls,
        "fonts": fonts})


def _parent(plan, sample_id):
    _require(plan.content["schema_version"] in {"sdg_factory_plan"}, "VERSION")
    matches = [parent for parent in plan.parents if parent["score_id"] == sample_id]
    _require(len(matches) == 1, "UNPLANNED_IDENTITY")
    return matches[0]


def _validate_plan_prefix(diagnostic, parent):
    from score_data_generator.execution.layout_recovery import RECOVERABLE_LAYOUT_REASONS
    fonts = diagnostic["fonts"]
    page_policy=parent.get('print_page_layout',parent.get('intent',{}).get('page_layout',{}))
    fit=page_policy.get('fit_policy')
    v6 = diagnostic["schema_version"] == WORKER_SCHEMA_V3
    if v6:
        view_ids = ["full_score", *(spec["view_id"] for spec in parent.get("score_views", []))]
        expected = [(view_id, font_id) for view_id in view_ids for font_id in parent["fonts"]]
        _require([(f["view_id"], f["font_id"]) for f in fonts] == expected[:len(fonts)], "VIEW_FONT_PREFIX")
    else:
        expected = parent["fonts"]
        _require([f["font_id"] for f in fonts] == expected[:len(fonts)], "FONT_PREFIX")
    candidates = parent["layout_candidates"]
    if 'document_context' in page_policy:
        from score_data_generator.notation.document_context import DocumentContext
        from score_data_generator.core.page_fit import REASONS
        policies={'full_score':page_policy,**{v['view_id']:v['page_layout'] for v in parent.get('score_views',[])}}
        total_bound=0
        for policy in policies.values():
            total_bound+=len(DocumentContext.from_mapping(policy['document_context']).candidates)*len(parent['fonts'])*2
        for font_index,font in enumerate(fonts):
            policy=DocumentContext.from_mapping(policies[font['view_id']]['document_context'])
            rows=font['attempts']
            _require(len(rows)<=len(policy.candidates),'DOCUMENT_CANDIDATE_BUDGET')
            for index,row in enumerate(rows):
                _require(row['candidate_id']==f'doc_{index+1:02d}','DOCUMENT_DECLARATION_PREFIX')
                if index<len(rows)-1:
                    _require(row['status']=='REJECTED' and row['reason_code'] in REASONS,'DOCUMENT_RETRY_PREFIX')
            if font_index<len(fonts)-1:_require(bool(rows) and rows[-1]['status']=='SELECTED','PRIOR_FONT_INCOMPLETE')
        if diagnostic['native_load_calls'] is not None:
            _require(diagnostic['native_load_calls']<=total_bound,'DOCUMENT_NATIVE_BOUND')
        return
    if fit is not None:
        from score_data_generator.core.page_fit import FitPolicy,REASONS
        policy=FitPolicy.from_mapping(fit)
        # This sidecar binds observed attempts to the request, not a claim that
        # failed geometry was independently replayed. Final product verification
        # reconstructs the exact source-derived candidates separately.
        for font_index,font in enumerate(fonts):
            rows=font['attempts'];previous=0
            _require(len(rows)<=len(policy.candidates),'PAGE_FIT_CANDIDATE_BUDGET')
            for index,row in enumerate(rows):
                match=re.fullmatch(r'fit_([0-9]{2})',row['candidate_id'])
                _require(match is not None,'PAGE_FIT_CANDIDATE_ID')
                ordinal=int(match.group(1));_require(previous<ordinal<=len(policy.candidates),'PAGE_FIT_DECLARATION_ORDER');previous=ordinal
                if index<len(rows)-1:_require(row['status']=='REJECTED' and row['reason_code'] in REASONS,'PAGE_FIT_RETRY_PREFIX')
            if font_index<len(fonts)-1:_require(bool(rows) and rows[-1]['status']=='SELECTED','PRIOR_FONT_INCOMPLETE')
        if diagnostic['native_load_calls'] is not None:
            _require(diagnostic['native_load_calls']<=len(expected)*len(policy.candidates)*2,'PAGE_FIT_NATIVE_BOUND')
        return
    for font_index, font in enumerate(fonts):
        rows = font["attempts"]
        _require(len(rows) <= len(candidates), "CANDIDATE_BUDGET")
        for index, row in enumerate(rows):
            _require(row["candidate_id"] == candidates[index]["candidate_id"]
                and row["candidate_sha256"] == canonical_sha256(candidates[index]), "CANDIDATE_BINDING")
            if index < len(rows) - 1:
                _require(row["status"] == "REJECTED"
                    and row["reason_code"] in RECOVERABLE_LAYOUT_REASONS, "RETRY_PREFIX")
        if font_index < len(fonts) - 1:
            _require(bool(rows) and rows[-1]["status"] == "SELECTED", "PRIOR_FONT_INCOMPLETE")
    if diagnostic["native_load_calls"] is not None:
        load_factor = MAX_LOADS_PER_LAYOUT_V3 if v6 else 1
        _require(diagnostic["native_load_calls"] <= len(expected) * len(candidates) * load_factor, "PLAN_LOAD_BUDGET")
        if diagnostic["schema_version"] in {WORKER_SCHEMA_V2, WORKER_SCHEMA_V3}:
            rendered = sum(row["status"] == "SELECTED" or row["reason_code"] in {
                "HARD_ENGRAVING_COLLISION", "HARD_TEXT_ENGRAVING_COLLISION"}
                for font in fonts for row in font["attempts"])
            _require(diagnostic["native_load_calls"] >= rendered, "EXACT_COUNTER_RENDERED_PREFIX")


def _validate_record(value, plan, binding):
    _require(type(value) is dict and set(value) == {"schema_version", "plan_id", "sample_id",
        "worker_attempt", "parent_sha256", "request_sha256", "execution_binding_sha256",
        "status", "reason_code", "diagnostic", "record_sha256"}, "SIDECAR_SCHEMA")
    unsigned = {key: item for key, item in value.items() if key != "record_sha256"}
    _require(value["record_sha256"] == canonical_sha256(unsigned), "RECORD_DIGEST")
    parent = _parent(plan, value["sample_id"])
    _require(value["schema_version"] == SCHEMA and value["plan_id"] == plan.plan_id
        and value["parent_sha256"] == canonical_sha256(parent)
        and value["request_sha256"] == canonical_sha256(plan.request(parent))
        and value["execution_binding_sha256"] == canonical_sha256(binding), "EXECUTION_BINDING")
    _require(type(value["worker_attempt"]) is int
        and 1 <= value["worker_attempt"] <= plan.content["budgets"]["max_retries"] + 1, "ATTEMPT_BOUND")
    _require(value["status"] in FAILURES and _token(value["reason_code"]), "FAILURE_FIELDS")
    diagnostic = validate_worker_diagnostic(value["diagnostic"])
    if diagnostic["counter_status"] == "EXACT_LOAD_DATA_ENTRIES":
        expected_schema = {"omr_factory_plan_core_v4": WORKER_SCHEMA,
            "omr_factory_plan_core_v5": WORKER_SCHEMA_V2,
            "sdg_factory_plan": WORKER_SCHEMA_V3}[plan.content["schema_version"]]
        _require(diagnostic["schema_version"] == expected_schema, "WORKER_PLAN_VERSION")
    _validate_plan_prefix(diagnostic, parent)
    _require(len(canonical_json_bytes(value)) <= _byte_bound(diagnostic), "BYTE_BOUND")
    return value


def write_rejection_diagnostic(store, plan, binding, sample_id, attempt, failure):
    """Persist a sanitized failure receipt before the terminal attempt journal."""
    store._check_owner()
    store.sample_path(sample_id)  # Validate one safe planned identity, without creating a sample.
    parent = _parent(plan, sample_id)
    value = {"schema_version": SCHEMA, "plan_id": plan.plan_id, "sample_id": sample_id,
        "worker_attempt": attempt, "parent_sha256": canonical_sha256(parent),
        "request_sha256": canonical_sha256(plan.request(parent)),
        "execution_binding_sha256": canonical_sha256(binding),
        "status": failure["status"], "reason_code": failure["reason_code"],
        "diagnostic": validate_worker_diagnostic(failure.get("diagnostic", UNKNOWN))}
    value["record_sha256"] = canonical_sha256(value)
    _validate_record(value, plan, binding)
    path = store.root / "diagnostics" / "rejections" / sample_id / f"attempt-{attempt:03d}.json"
    safe_mkdir_chain(path.parent)
    payload = canonical_json_bytes(value)
    if path.exists() or path.is_symlink():
        _require(read_regular(path, "existing rejection receipt")[0] == payload, "IMMUTABLE_RECEIPT")
    else:
        publish_report(path, payload)
    return path


def verify_rejection_diagnostics(store, plan, binding, journal):
    """Read-only summary; missing old receipts are not fabricated or backfilled.

    A receipt written just before a crash is retained but unconfirmed until the
    existing journal has the matching terminal row. It never manufactures an
    outcome or changes retry/resume policy.
    """
    store._check_owner()
    root = store.root / "diagnostics" / "rejections"
    recorded, confirmed, unknown, calls = {}, 0, 0, 0
    for path in files(root) if root.exists() or root.is_symlink() else ():
        read_bound = MAX_BYTES_V3 if plan.content["schema_version"] == "sdg_factory_plan" else MAX_BYTES
        _require(path.stat().st_size <= read_bound, "BYTE_BOUND")
        value = _validate_record(read_json(path), plan, binding)
        sample_id, attempt = value["sample_id"], value["worker_attempt"]
        store.sample_path(sample_id)
        _require(path.relative_to(root).as_posix() == f"{sample_id}/attempt-{attempt:03d}.json", "RECEIPT_PATH")
        rows = journal.attempts.get(sample_id, [])
        _require(attempt <= len(rows), "MISSING_JOURNAL_ATTEMPT")
        row = rows[attempt - 1]
        state = "UNCONFIRMED_RECEIVED"
        if row["status"] not in {"IN_PROGRESS", "INTERRUPTED"}:
            _require(row["status"] == value["status"] and row["reason_code"] == value["reason_code"], "JOURNAL_CONFLICT")
            state = "CONFIRMED"
            confirmed += 1
            count = value["diagnostic"]["native_load_calls"]
            if count is None:
                unknown += 1
            else:
                calls += count
        recorded[(sample_id, attempt)] = state
    missing = sum(row["status"] in FAILURES and (sample_id, row["attempt"]) not in recorded
        for sample_id, rows in journal.attempts.items() for row in rows)
    return {"schema_version": SCHEMA, "recorded_receipts": len(recorded), "confirmed_receipts": confirmed,
        "unconfirmed_receipts": len(recorded) - confirmed, "not_recorded_failure_attempts": missing,
        "confirmed_unknown_counter_attempts": unknown, "confirmed_recorded_native_load_calls": calls,
        "historical_missing_diagnostics": "NOT_RECORDED", "missing_counters_are_not_zero": True}
