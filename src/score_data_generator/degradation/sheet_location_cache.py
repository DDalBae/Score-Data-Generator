"""Bounded exact noncenter inverse results for one operation-owned sheet map."""
from hashlib import sha256
import sys

MAX_LOCATION_CACHE_BYTES = 128 * 1024 * 1024
MAX_LOCATION_CACHE_ENTRIES = 8192


class SheetLocationCache:
    """A finite first-filled cache; excess queries retain the original compute.

    Map, actual coordinate bytes, candidate IDs and offsets identify an inverse.
    Successful results are backed by immutable bytes, so even callers changing
    ndarray flags cannot corrupt later samples. No RGB, material or source
    content is stored. A new map/context or external operation starts empty.
    """
    def __init__(self, binding, max_bytes):
        if type(binding) is not str or len(binding) != 64:
            raise ValueError("SHEET_LOCATION_CACHE_BINDING")
        if type(max_bytes) is not int or not 0 <= max_bytes <= MAX_LOCATION_CACHE_BYTES:
            raise ValueError("SHEET_LOCATION_CACHE_BUDGET")
        self.binding, self.max_bytes = binding, max_bytes
        self.retained_bytes = 0
        self._entries = {}

    def locations(self, binding, x, y, candidates, offset, compute, *, counters=None):
        from score_data_generator.geometry.sheet_locations import _count
        import numpy as np
        if binding != self.binding:
            raise ValueError("SHEET_LOCATION_CACHE_MAP")
        if self.max_bytes == 0:
            return compute()
        key = (x.shape, x.dtype.str, sha256(x.tobytes()).digest(),
            y.shape, y.dtype.str, sha256(y.tobytes()).digest(), tuple(candidates), tuple(offset))
        cached = self._entries.get(key)
        if cached is not None:
            _count(counters, "sheet_location_cache_hits")
            _count(counters, "sheet_location_cache_reused_positions", x.size)
            return cached
        values = compute()
        _count(counters, "sheet_location_cache_misses")
        # Estimate before copying. Prefix retention avoids sequential scans
        # evicting every previous entry when a map exceeds the finite budget.
        weight = _weight(key) + 256 + sum(value.nbytes + 256 for value in values)
        if len(self._entries) >= MAX_LOCATION_CACHE_ENTRIES or self.retained_bytes + weight > self.max_bytes:
            _count(counters, "sheet_location_cache_unretained_queries")
            return values
        immutable = tuple(np.frombuffer(value.tobytes(), dtype=value.dtype).reshape(value.shape) for value in values)
        self._entries[key] = immutable
        self.retained_bytes += weight
        _count(counters, "sheet_location_cache_stored_bytes", weight)
        _count(counters, "sheet_location_cache_stored_positions", x.size)
        return immutable


def _weight(value):
    size = sys.getsizeof(value)
    if isinstance(value, tuple):
        size += sum(_weight(item) for item in value)
    return size
