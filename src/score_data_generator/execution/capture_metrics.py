"""Actual invocation stage/call counters and process working-set observations."""
from contextlib import contextmanager
from time import perf_counter


def thread_runtime():
    """Observe this process's environment and live pools, never infer workers."""
    import os
    result = {"process_id": os.getpid(), "environment": {key: os.environ.get(key) for key in
        ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")}}
    try:
        from threadpoolctl import threadpool_info
        fields = ("user_api", "internal_api", "num_threads", "prefix", "version", "threading_layer", "architecture")
        result["live_pools"] = {"status": "MEASURED", "pools": [
            {key: item[key] for key in fields if key in item} for item in threadpool_info()]}
    except (ImportError, OSError, RuntimeError, AttributeError):
        result["live_pools"] = {"status": "UNKNOWN", "reason": "optional live thread-pool inspection unavailable"}
    return result


def process_memory():
    try:
        import os
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                    (name, ctypes.c_size_t) for name in ("PeakWorkingSetSize", "WorkingSetSize",
                    "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
            process = ctypes.windll.kernel32.GetCurrentProcess
            process.restype = wintypes.HANDLE
            query = ctypes.windll.psapi.GetProcessMemoryInfo
            query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            counters = Counters()
            counters.cb = ctypes.sizeof(counters)
            if not query(process(), ctypes.byref(counters), counters.cb):
                raise OSError("GetProcessMemoryInfo failed")
            return {"status": "MEASURED", "working_set_bytes": counters.WorkingSetSize,
                "lifetime_peak_working_set_bytes": counters.PeakWorkingSetSize}
        import resource
        import sys
        high = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return {"status": "MEASURED", "lifetime_peak_working_set_bytes": high * (1 if sys.platform == "darwin" else 1024)}
    except (ImportError, OSError, AttributeError):
        return {"status": "UNKNOWN", "reason": "process working-set API unavailable"}


class CaptureMetrics:
    def __init__(self):
        self.calls, self.seconds = {}, {}

    def count(self, key, amount=1):
        self.calls[key] = self.calls.get(key, 0) + amount

    @contextmanager
    def measure(self, key):
        before = perf_counter()
        try:
            yield
        finally:
            self.seconds[key] = self.seconds.get(key, 0.) + perf_counter() - before

    def as_mapping(self):
        return {"calls": dict(self.calls), "seconds": dict(self.seconds), "process_memory": process_memory(),
            "thread_runtime": thread_runtime(),
            "timing_scope": "named stages; enclosing stages overlap their nested stages"}
