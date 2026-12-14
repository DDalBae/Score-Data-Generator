"""Small atomic run journal: attempts survive interruption; rejections persist."""
from __future__ import annotations

from copy import deepcopy

from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.filesystem.records import read_json, publish_report
from score_data_generator.filesystem.safety import IntegrityError

TERMINAL = {"PASSED", "REJECTED", "RETRYABLE_FAILURE", "FATAL"}


def validate_journal(value, plan, execution_binding):
    """Strict read-only journal decoding shared by resume and verify-run."""
    if type(value) is not dict:
        raise IntegrityError("run journal schema differs")
    value = deepcopy(value)
    digest = value.pop("journal_sha256", None)
    if digest != canonical_sha256(value):
        raise IntegrityError("run journal integrity differs")
    if set(value) != {"schema_version", "plan_id", "execution_binding", "outcomes", "attempts"}:
        raise IntegrityError("run journal schema differs")
    if value["schema_version"] != "omr_run_journal_core_v1" or value["plan_id"] != plan.plan_id or value["execution_binding"] != execution_binding:
        raise IntegrityError("run journal execution binding differs")
    outcomes, attempts = value["outcomes"], value["attempts"]
    ids = {parent["score_id"] for parent in plan.parents}
    if type(outcomes) is not dict or type(attempts) is not dict or not (set(outcomes) | set(attempts)) <= ids:
        raise IntegrityError("journal contains an unplanned identity")
    for sample_id, rows in attempts.items():
        if type(rows) is not list or not rows or len(rows) > plan.content["budgets"]["max_retries"] + 1:
            raise IntegrityError("journal attempt budget/schema differs")
        for index, row in enumerate(rows, 1):
            if type(row) is not dict or set(row) != {"attempt", "status", "reason_code"}:
                raise IntegrityError("journal attempt schema differs")
            if type(row["attempt"]) is not int or row["attempt"] != index or row["status"] not in TERMINAL | {"IN_PROGRESS", "INTERRUPTED"}:
                raise IntegrityError("journal attempt ordering/status differs")
            if row["reason_code"] is not None and (type(row["reason_code"]) is not str or not row["reason_code"]):
                raise IntegrityError("journal attempt reason differs")
            if index < len(rows) and row["status"] in {"FATAL", "REJECTED", "IN_PROGRESS"}:
                raise IntegrityError("journal retried a terminal or live attempt")
    if sum(map(len, attempts.values())) > plan.content["budgets"]["max_attempts"]:
        raise IntegrityError("journal global attempt budget differs")
    for sample_id, outcome in outcomes.items():
        if type(outcome) is not dict or outcome.get("status") not in TERMINAL or outcome.get("sample_id") != sample_id:
            raise IntegrityError("journal outcome identity differs")
        expected = {"sample_id", "status", "reason_code", "attempts"}
        if outcome["status"] == "PASSED":
            expected |= {"record_sha256", "metadata"}
            if outcome["reason_code"] is not None or type(outcome.get("metadata")) is not dict:
                raise IntegrityError("passed journal outcome schema differs")
        elif type(outcome.get("reason_code")) is not str or not outcome["reason_code"]:
            raise IntegrityError("terminal journal outcome reason differs")
        if set(outcome) != expected or outcome["attempts"] != attempts.get(sample_id, []):
            raise IntegrityError("journal outcome attempt/schema differs")
    return value


class RunJournal:
    def __init__(self, store, plan, execution_binding):
        self.store = store
        self.path = store.root / "OUTCOMES.json"
        self.plan_id = plan.plan_id
        self.execution_binding = execution_binding
        self.ids = tuple(parent["score_id"] for parent in plan.parents)
        self.outcomes = {}
        self.attempts = {}
        if self.path.exists():
            value = validate_journal(read_json(self.path), plan, execution_binding)
            self.outcomes, self.attempts = value["outcomes"], value["attempts"]
            interrupted = False
            for sample_id, rows in self.attempts.items():
                for row in rows:
                    if row["status"] == "IN_PROGRESS":
                        row.update(status="INTERRUPTED", reason_code="INTERRUPTED_BEFORE_TERMINAL_OUTCOME")
                        interrupted = True
            if interrupted:
                self.save()  # Even a fatal/no-dispatch resume emits consistent durable counts.

    def save(self):
        self.store._check_owner()
        value = {"schema_version": "omr_run_journal_core_v1", "plan_id": self.plan_id,
            "execution_binding": self.execution_binding,
            "outcomes": {key: self.outcomes[key] for key in self.ids if key in self.outcomes},
            "attempts": {key: self.attempts[key] for key in self.ids if key in self.attempts}}
        value["journal_sha256"] = canonical_sha256(value)
        publish_report(self.path, canonical_json_bytes(value))

    def start(self, sample_id, attempt):
        rows = self.attempts.setdefault(sample_id, [])
        if attempt != len(rows) + 1:
            raise IntegrityError("attempt dispatch sequence differs")
        rows.append({"attempt": attempt, "status": "IN_PROGRESS", "reason_code": None})
        self.save()

    def finish_attempt(self, sample_id, result):
        rows = self.attempts.get(sample_id, [])
        if not rows or rows[-1]["attempt"] != result["attempt"] or rows[-1]["status"] != "IN_PROGRESS":
            raise IntegrityError("attempt completion sequence differs")
        rows[-1] = deepcopy(result)
        self.save()

    def record(self, sample_id, status, *, reason=None, record=None):
        if status not in TERMINAL:
            raise IntegrityError("nonterminal outcome cannot be recorded")
        rows = self.attempts.get(sample_id, [])
        if rows and rows[-1]["status"] == "PASSED" and status != "PASSED":
            rows[-1].update(status=status, reason_code=reason)
        value = {"sample_id": sample_id, "status": status, "reason_code": reason,
            "attempts": deepcopy(self.attempts.get(sample_id, []))}
        if status == "PASSED":
            if record is None:
                raise IntegrityError("passed outcome requires verified publication")
            value.update(record_sha256=record["record_sha256"], metadata=record["metadata"])
        self.outcomes[sample_id] = value
        self.save()
