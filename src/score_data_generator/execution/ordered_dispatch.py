"""Bounded plan-order dispatch, retry and domain rejection over isolated slots."""
from __future__ import annotations

import time
from multiprocessing.connection import wait

from score_data_generator.execution.outcomes import AttemptBudgetExhausted


def _receive(slot, ready, timeout) -> tuple | None:
    def poll():
        try:
            return slot.connection.poll()
        except (EOFError, OSError):
            return True  # recv() below classifies a closed Windows named pipe.
    def receive():
        try:
            return slot.connection.recv()
        except (EOFError, OSError):
            return slot.pending, False, {"status": "RETRYABLE_FAILURE", "reason_code": "WORKER_CRASH"}
    if slot.connection in ready or poll():
        return receive()
    if time.monotonic() - slot.started > timeout:
        if poll():
            return receive()
        return slot.pending, False, {"status": "RETRYABLE_FAILURE", "reason_code": "WORKER_TIMEOUT"}
    if not slot.process.is_alive():
        # A prior slot's replacement can outlive wait()'s ready snapshot. Drain
        # this worker's queued terminal message before classifying its exit.
        if poll():
            return receive()
        return slot.pending, False, {"status": "RETRYABLE_FAILURE", "reason_code": "WORKER_CRASH"}
    return None


def run_ordered(pool, jobs, completed, retry_budget, before_attempt, after_attempt, failure_received=None):
    if type(retry_budget) is not int or not 0 <= retry_budget <= 2:
        raise ValueError("retry budget must be 0..2")
    if len({job[0] for job in jobs}) != len(jobs):
        raise ValueError("duplicate dispatch identity")
    positions = {job[0]: index for index, job in enumerate(jobs)}
    attempts = {job[0]: [] for job in jobs}
    waiting = set(range(len(jobs)))
    buffered = {}
    cursor = 0
    while cursor < len(jobs):
        # At most workers positions can be in-flight OR buffered. A slow first
        # result cannot cause an unbounded queue of later completed payloads.
        for slot in pool.slots:
            candidates = [index for index in waiting if cursor <= index < cursor + len(pool.slots)
                and (index == cursor or not (attempts[jobs[index][0]]
                    or jobs[index][1].get("_attempt_offset", 0)))]
            if slot.pending is not None or not candidates:
                continue
            position = min(candidates)
            job_id, payload = jobs[position]
            attempt = payload.get("_attempt_offset", 0) + len(attempts[job_id]) + 1
            if before_attempt is not None:
                try:
                    payload = before_attempt(job_id, payload, attempt)
                except AttemptBudgetExhausted:
                    waiting.remove(position)
                    buffered[position] = {"status": "RETRYABLE_FAILURE", "value": None,
                        "reason_code": "GLOBAL_ATTEMPT_BUDGET_EXHAUSTED", "attempts": attempts[job_id]}
                    continue
            slot.pending = job_id
            slot.started = time.monotonic()
            waiting.remove(position)
            try:
                slot.connection.send((job_id, payload))
            except (BrokenPipeError, EOFError, OSError):
                slot.started = 0  # Handled as a failed dispatch by the bounded receive path.
        active = [slot for slot in pool.slots if slot.pending is not None]
        while cursor in buffered:
            result = buffered.pop(cursor)
            completed(jobs[cursor][0], result)
            cursor += 1
            if result["status"] == "FATAL":
                return
        if cursor == len(jobs):
            return
        if not active:
            # Budget-only outcomes can advance the cursor without a dispatch.
            # The next bounded window may now contain eligible initial jobs.
            if cursor in waiting:
                continue
            raise RuntimeError("ordered dispatch stalled")
        ready = wait([slot.connection for slot in active], timeout=0.1)
        for index, slot in enumerate(pool.slots):
            if slot.pending is None:
                continue
            message = _receive(slot, ready, pool.timeout)
            if message is None:
                continue
            job_id, success, value = message
            expected = slot.pending
            if job_id != expected:
                success = False
                value = value if job_id is None and isinstance(value, dict) else {
                    "status": "FATAL", "reason_code": "WORKER_RESULT_ID_MISMATCH"}
            position = positions[expected]
            disposition = "PASSED" if success else value["status"]
            offset = jobs[position][1].get("_attempt_offset", 0)
            attempts[expected].append({"attempt": offset + len(attempts[expected]) + 1,
                "status": disposition, "reason_code": None if success else value["reason_code"]})
            # Optional v4 diagnostic sidecars become durable before the unchanged
            # terminal journal row. A crash cannot silently erase a received
            # rejection after the journal has already made it non-retriable.
            if not success and failure_received is not None:
                failure_received(expected, attempts[expected][-1]["attempt"], value)
            if after_attempt is not None:
                after_attempt(expected, attempts[expected][-1])
            slot.pending = None
            if not success:
                pool.replace_slot(index)  # Never send another job to a poisoned toolkit.
            if disposition == "RETRYABLE_FAILURE" and offset + len(attempts[expected]) <= retry_budget:
                waiting.add(position)
                continue
            buffered[position] = {"status": disposition, "value": value if success else None,
                "reason_code": None if success else value["reason_code"], "attempts": attempts[expected]}
        while cursor in buffered:
            result = buffered.pop(cursor)
            completed(jobs[cursor][0], result)
            cursor += 1
            if result["status"] == "FATAL":
                return
