"""Small reusable process pool with bounded dispatch and hard timeout disposal."""
from __future__ import annotations

import importlib
import multiprocessing as mp
import time
from dataclasses import dataclass
from multiprocessing.connection import wait
from typing import Any, Callable

from score_data_generator.execution.outcomes import failure


def _worker(connection, factory_module: str, factory_name: str, setup: dict) -> None:
    try:
        factory = getattr(importlib.import_module(factory_module), factory_name)
        context = factory(**setup)
        while True:
            item = connection.recv()
            if item is None:
                return
            job_id, payload = item
            try:
                value = context.produce(payload)
                connection.send((job_id, True, value))
            except BaseException as exc:
                connection.send((job_id, False, failure(exc)))
                return  # Never reuse a renderer after failure.
    except (EOFError, BrokenPipeError):
        return
    except BaseException as exc:
        try:
            connection.send((None, False, failure(exc, setup=True)))
        except (EOFError, BrokenPipeError):
            pass
    finally:
        connection.close()


@dataclass
class _Slot:
    process: Any
    connection: Any
    pending: str | None = None
    started: float = 0.0


class BoundedProcessPool:
    """One isolated long-lived context per process, at most four processes.

    The parent publishes returned successes. General ordered execution replaces
    poisoned slots; historical fail-fast execution still closes the whole pool.
    """

    def __init__(self, workers: int, factory_module: str, factory_name: str,
                 setup: dict[str, Any], timeout_seconds: float = 120, *,
                 timeout_limit_seconds: int = 600):
        if type(workers) is not int or workers not in (1, 2, 3, 4):
            raise ValueError("worker budget must be 1..4")
        if type(timeout_limit_seconds) is not int or timeout_limit_seconds not in (600, 1200, 3600):
            raise ValueError("unsupported explicit per-job timeout ceiling")
        if not 0 < timeout_seconds <= timeout_limit_seconds:
            raise ValueError(f"per-job timeout must be bounded by {timeout_limit_seconds} seconds")
        self.timeout = timeout_seconds
        self.slots = []
        self.factory_module = factory_module
        self.factory_name = factory_name
        self.setup = setup
        self.context = mp.get_context("spawn")
        try:
            for _ in range(workers):
                self.slots.append(self._new_slot())
        except BaseException:
            self.close()
            raise

    def _new_slot(self) -> _Slot:
        parent, child = self.context.Pipe()
        process = self.context.Process(target=_worker,
            args=(child, self.factory_module, self.factory_name, self.setup), daemon=True)
        try:
            process.start()
        except BaseException:
            parent.close()
            raise
        finally:
            child.close()
        return _Slot(process, parent)

    def replace_slot(self, index: int) -> _Slot:
        self._close_slot(self.slots[index])
        replacement = self._new_slot()
        self.slots[index] = replacement
        return replacement

    def run_outcomes(self, jobs, completed, *, retry_budget=1, before_attempt=None, after_attempt=None,
                     failure_received=None):
        """Plan-order callbacks with bounded lookahead and isolated worker replacement."""
        from score_data_generator.execution.ordered_dispatch import run_ordered
        try:
            run_ordered(self, jobs, completed, retry_budget, before_attempt, after_attempt, failure_received)
        finally:
            self.close()

    def run(self, jobs: list[tuple[str, dict]], completed: Callable[[str, Any], None]) -> None:
        remaining = iter(jobs)
        exhausted = False
        try:
            while True:
                for slot in self.slots:
                    if slot.pending is None and not exhausted:
                        item = next(remaining, None)
                        if item is None:
                            exhausted = True
                        else:
                            slot.pending = item[0]
                            slot.started = time.monotonic()
                            slot.connection.send(item)
                active = [slot for slot in self.slots if slot.pending is not None]
                if not active:
                    return
                ready = wait([slot.connection for slot in active], timeout=0.1)
                for slot in active:
                    if slot.connection in ready:
                        try:
                            job_id, success, value = slot.connection.recv()
                        except EOFError as exc:
                            raise RuntimeError("worker crashed; context discarded") from exc
                        if not success or job_id != slot.pending:
                            raise RuntimeError(f"worker failure; context discarded: {value}")
                        completed(job_id, value)
                        slot.pending = None
                    elif time.monotonic() - slot.started > self.timeout:
                        raise TimeoutError(f"worker timeout; context discarded: {slot.pending}")
                    elif not slot.process.is_alive():
                        raise RuntimeError(f"worker exited; context discarded: {slot.pending}")
        finally:
            self.close()

    def close(self) -> None:
        for slot in self.slots:
            self._close_slot(slot)

    @staticmethod
    def _close_slot(slot) -> None:
        if slot.process.is_alive():
            try:
                slot.connection.send(None)
            except (BrokenPipeError, EOFError, OSError):
                pass
        slot.process.join(timeout=0.2)
        if slot.process.is_alive():
            slot.process.terminate()
            slot.process.join(timeout=2)
        slot.connection.close()
