"""Finite exact graph profiles and immutable Cartesian domains.

This pure owner is shared by producer and independent reconstruction. Profiles
change resource admission, never candidates, edge costs or dominance rules.
The observer is optional process-local execution evidence, never source data.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from math import prod

PROFILES = {
    'role-history-exact-16k-v1': (1024, 16384, 2097152, 134217728),
    'role-history-exact-64k-v1': (1024, 65536, 8388608, 536870912),
}
_MAX_CARTESIAN = 8388608
_OBSERVER = ContextVar('candidate_graph_observer', default=None)


def profile_limits(name):
    if type(name) is not str or name not in PROFILES:
        raise ValueError('CANDIDATE_GRAPH_UNKNOWN_LIMIT_PROFILE')
    return PROFILES[name]


@dataclass(frozen=True, slots=True)
class CandidateProduct:
    """Mixed-radix indexing in exactly itertools.product(range(...)) order."""
    counts: tuple[int, ...]

    def __post_init__(self):
        if (type(self.counts) is not tuple or not self.counts
                or any(type(n) is not int or n <= 0 for n in self.counts)):
            raise ValueError('CANDIDATE_GRAPH_CARTESIAN_DOMAIN')
        if prod(self.counts) > _MAX_CARTESIAN:
            raise ValueError('CANDIDATE_GRAPH_CARTESIAN_LIMIT')

    def __len__(self):
        return prod(self.counts)

    def __getitem__(self, index):
        if type(index) is not int:
            raise TypeError('CANDIDATE_GRAPH_CARTESIAN_INDEX')
        size = len(self)
        if index < 0:
            index += size
        if not 0 <= index < size:
            raise IndexError(index)
        value = []
        for radix in reversed(self.counts):
            index, digit = divmod(index, radix)
            value.append(digit)
        return tuple(reversed(value))

    def __iter__(self):
        for index in range(len(self)):
            yield self[index]

    def index(self, value):
        if (type(value) is not tuple or len(value) != len(self.counts)
                or any(type(i) is not int or not 0 <= i < n
                       for i, n in zip(value, self.counts, strict=True))):
            raise ValueError('CANDIDATE_GRAPH_CARTESIAN_VALUE')
        result = 0
        for i, n in zip(value, self.counts, strict=True):
            result = result * n + i
        return result


def layer_candidates(candidates):
    """One bounded immutable Cartesian tuple for the currently active layer."""
    if (type(candidates) is CandidateProduct and len(candidates) <= 4096
            and len(candidates) * len(candidates.counts) <= 32768):
        return tuple(candidates)
    return candidates


@dataclass(frozen=True, slots=True, eq=False)
class _CachedState:
    """Private key only: preserve the original immutable state's hash/equality."""
    raw: object
    raw_hash: int

    def __hash__(self):
        return self.raw_hash

    def __eq__(self, other):
        if type(other) is not _CachedState:
            return NotImplemented
        return self.raw == other.raw


def cached_state(value, known_hash=None):
    # known_hash is supplied only by the graph's existing hash validation.
    # This is never a persisted/public field or a cache across graph solves.
    return _CachedState(value, hash(value) if known_hash is None else known_hash)


def raw_state(key):
    return key.raw if type(key) is _CachedState else key


@dataclass(frozen=True, slots=True)
class _HashAtom:
    value: int

    def __hash__(self):
        return self.value


class LayerStateHash:
    """The exact Python tuple hash, reusing immutable child hashes by identity.

    Fraction and tuple hashes are recomputed by Python. An allocation layer
    shares complete lane rows across millions of Cartesian edges. Each atom
    returns exactly hash(child), so Python combines the identical hash sequence.
    This is neither a reduced state key nor a persisted validation cache.
    Strong references prevent id reuse. Only bounded built-in immutable values
    are admitted; arbitrary hashable objects always retain the ordinary path.
    """
    def __init__(self):
        self._rows = {}

    @staticmethod
    def _small_immutable(value):
        from fractions import Fraction
        pending = [value]
        visited = 0
        while pending:
            item = pending.pop()
            visited += 1
            if visited > 32:
                return False
            if type(item) is tuple:
                if len(item) > 16:
                    return False
                pending.extend(item)
            elif type(item) is str:
                if len(item) > 128:
                    return False
            elif type(item) in (int, bool):
                if item.bit_length() > 128:
                    return False
            elif type(item) is Fraction:
                if max(item.numerator.bit_length(), item.denominator.bit_length()) > 128:
                    return False
            elif item is not None:
                return False
        return True

    def __call__(self, state):
        if type(state) is not tuple or len(state) > 32:
            return hash(state)
        atoms = []
        for row in state:
            saved = self._rows.get(id(row))
            if saved is not None and saved[0] is row:
                atom = saved[1]
            else:
                atom = _HashAtom(hash(row))
                if self._small_immutable(row):
                    # At most 1024 small child values; no full paths retained.
                    if len(self._rows) >= 1024:
                        self._rows.clear()
                    self._rows[id(row)] = row, atom
            atoms.append(atom)
        return hash(tuple(atoms))


def current_observer():
    return _OBSERVER.get()


@contextmanager
def observe_graphs(callback):
    if not callable(callback):
        raise ValueError('CANDIDATE_GRAPH_OBSERVER_INVALID')
    token = _OBSERVER.set(callback)
    try:
        yield callback
    finally:
        _OBSERVER.reset(token)


def selected_profile(selection):
    """Read the one canonical selector without introducing an implicit default."""
    if selection is None:
        return None
    policy = selection.get('policy', selection)
    sampling = policy.get('sampling', policy)
    value = sampling.get('voicing_search_profile')
    if 'voicing_search_profile' in sampling:
        profile_limits(value)
    return value
