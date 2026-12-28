"""Exact addressed sampling of complete paths in a declared finite DAG.

The sampling unit is a candidate-index path. Callers own canonical musical
domains: two resource realizations of the same music are *not* automatically
identified here. States must contain all future-relevant legality and weight
information. Equal states share suffix calculations, never a cheapest prefix.

Free edges have unit weight. Context weights are (12 / (12 + edge_cost)) ** 2;
complete-path weights are their products, not a transform of total path cost.
Preselected layer laws condition that product on an episode schedule. They do
not claim a whole-path mixture. Oversized packed graphs can use a private
operation-local workspace for exact suffix numerators.
"""
from dataclasses import dataclass, field, fields, is_dataclass, replace
from array import array
from fractions import Fraction
from hashlib import sha256
import json
from math import gcd
from struct import Struct
from sys import getsizeof
from zlib import compress, crc32, decompressobj

from .rule_sampling import integer


ALGORITHM = 'finite-completion-path-sampling-v1'
LAWS = ('context_weighted', 'free')
SAMPLING_UNIT = 'declared-candidate-index-path'
MAX_LAYERS = 1024
MAX_LAYER_STATES = 64
MAX_TOTAL_STATES = 65536
MAX_TRANSITION_CHECKS = 8388608
# Stored edges and exact arithmetic have independent admission limits. A
# larger common graph profile never silently increases these memory bounds.
MAX_STORED_EDGES = 1048576
# Start reducing only future frontiers after one quarter of object capacity.
# The remaining three quarters must still admit every stored candidate edge.
_ROLE_FOLD_AT = MAX_STORED_EDGES // 4
_PACKED_FREE_FOLD_AT = MAX_STORED_EDGES
MAX_MASS_OPERATIONS = 8388608
MAX_EDGE_BITS = 4096
# The original 4096-bit completion guard stopped a declared 245-layer mixed
# melody graph at backward layer 203, using 60 MB within its 574 MB worker limit.
# Completion arithmetic has a separate bounded representation: 14000 bits is
# at most 4215 decimal digits, below Python's default 4300-digit JSON guard.
# Edge/cost admission, graph/work bounds and the worker memory limit stay fixed.
# Retained arithmetic, shared cost/weight atoms and their live lookup table,
# plus a live CDF are capped at 64 MiB. Numeric children are conservatively
# counted per distinct retained atom/mass; repeated edge references are not
# new arithmetic objects. Edge/state containers retain their separate count
# bounds and the worker's actual process-memory guard. A rational operation has
# only a fixed number of <=28001-bit pre-reduction integer temporaries.
MAX_MASS_BITS = 14000
MAX_PACKED_RECEIPT_BITS = 65536
MAX_MASS_STORAGE_BYTES = 64 * 1024 * 1024
# Proposal retries may reuse rows inside this same arithmetic budget.
_RETRY_CDF_BYTES = 8 * 1024 * 1024
ARITHMETIC_REVISION = 'bounded-rational-14000-v1'
STORAGE_REVISION = 'shared-cost-weight-atoms-v1'
PACKED_STORAGE_REVISION = 'packed-instrumental-role-edges-v2'
MAX_PACKED_EDGE_BYTES = 64 * 1024 * 1024
MAX_ADDRESS_BYTES = 65536


@dataclass(frozen=True, slots=True)
class SamplingStep:
    candidate_index: int
    edge_mass: Fraction
    completion_mass: Fraction
    state_mass: Fraction
    probability: Fraction
    draw: int
    integer_mass: int


@dataclass(frozen=True, slots=True)
class HistoryCorrection:
    """The trace and masses describe the proposal. Costs below restore the target."""
    attempts: int
    evaluated_edges: int
    proposal_costs: tuple[int, ...]
    literal_costs: tuple[int, ...]
    draws: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class PathSamplingResult:
    path: tuple[int, ...]
    total_cost: int
    layer_state_counts: tuple[int, ...]
    total_states: int
    checked_transitions: int
    legal_transitions: int
    total_mass: Fraction
    probability: Fraction
    path_mass: Fraction
    trace: tuple[SamplingStep, ...]
    layer_laws: tuple[str, ...]
    mass_operations: int
    terminal_checks: int
    algorithm: str = ALGORITHM
    sampling_unit: str = SAMPLING_UNIT
    history_correction: HistoryCorrection | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class _CostWeight:
    cost: int
    weight: Fraction


@dataclass(frozen=True, slots=True)
class _Edge:
    candidate: int
    successor: int
    atom: _CostWeight


def role_edge_storage(policy):
    """Use the same bounded edge blocks for large instrumental and chord DAGs.

    Strict-register rows keep every chord leaf and their literal transition
    evaluator. The selected role plan shares the bounded integer codec.
    Packing never enables instrumental proposals for chord rows.
    """
    if policy.get('search_profile') != 'role-history-exact-64k-v1':
        return None
    if policy.get('arrangement_order') == 'instrumental_roles':
        return PACKED_STORAGE_REVISION
    from .constrained_voicing import POLICY, ROLE_ALGORITHM
    if (policy.get('arrangement_order', 'strict_register') == 'strict_register'
            and policy.get('policy_id') == POLICY and policy.get('algorithm') == ROLE_ALGORITHM):
        return PACKED_STORAGE_REVISION
    return None


_OFFSET = Struct('<I')
_TERM_FIELDS = Struct('<II')
_EDGE_FORMATS = {(candidate, state): Struct('<' + candidate + state + 'I')
    for candidate in ('B', 'H', 'I') for state in ('B', 'H', 'I')}
_SMALL_SLOT = {record: Struct(record.format[:-1]+'B') for record in _EDGE_FORMATS.values()}
_REFERENCE_BYTES = Struct('P').size
_EMPTY_LIST_BYTES = getsizeof([])
_EDGES_PER_BLOCK = 1024
_SHARED_EDGE_THRESHOLD = MAX_MASS_OPERATIONS // 2
_ORDINARY_REUSE_AT = 32768
_TERM_SLOTS = 512
_ROW_SLOTS = 512
_VALUE_SLOTS = 1024
_MAX_ROW_KEY_TERMS = 256
_MASS_BLOCK_ROWS = 64
_MASS_SIZES = Struct('<HH')
_VALUE_MASK = _VALUE_SLOTS - 1  # The deterministic value cache has 1024 slots.
# Two simultaneously selected chunk readers, one overlapping replacement,
# the bounded compressor workspace and source/output copies fit this reserve.
# A raw chunk has at most 64*(1+4+2*ceil(14000/8)) + 1 bytes.
_MASS_CODEC_SCRATCH = 2 * 1024 * 1024


def _requires_scaled_masses(legal_edges, widest_layer):
    two_integers_per_fraction = 2 * ((MAX_MASS_BITS + 7) // 8)
    return (legal_edges > MAX_MASS_OPERATIONS // 2
        and widest_layer * two_integers_per_fraction > MAX_MASS_STORAGE_BYTES)


def _adjacent_scaled_masses(legal_edges, widths, laws):
    """Estimate the two simultaneously live rational frontiers of a packed graph."""
    if legal_edges <= MAX_STORED_EDGES or 'context_weighted' not in laws:
        return False
    adjacent_width = max(a + b for a, b in zip((1, *widths), widths))
    payload = 2 * ((MAX_MASS_BITS + 7) // 8)
    return adjacent_width * payload > MAX_MASS_STORAGE_BYTES


def _ordinary_sealing_needed(states, retained):
    """Protect the ordinary recurrence when storing all suffix layers can exceed RAM."""
    largest_value = getsizeof(Fraction()) + 2 * getsizeof(2**MAX_MASS_BITS - 1)
    return (retained + 2 * _MASS_CODEC_SCRATCH < MAX_MASS_STORAGE_BYTES
            and retained + states * (largest_value + _REFERENCE_BYTES) > MAX_MASS_STORAGE_BYTES)


def _unsigned_field(count):
    return 'B' if count <= 256 else 'H' if count <= 65536 else 'I'


class _PackedStorage:
    """Charge allocated buffers, container capacity and atom references."""

    def __init__(self, fail):
        self.fail = fail
        self.allocated = 0
        self.peak = 0

    def check(self, size):
        if self.allocated + size > MAX_PACKED_EDGE_BYTES:
            self.fail('PATH_SAMPLING_PACKED_STORAGE_LIMIT',
                requested_edge_bytes=self.allocated + size)

    def retain(self, size):
        self.check(size)
        self.allocated += size
        self.peak = max(self.peak, self.allocated)

    def buffer(self, size):
        self.check(getsizeof(bytearray()) + size + 1)
        value = bytearray(size)
        self.retain(getsizeof(value))
        return value

    def append_reference(self, values, value):
        before = getsizeof(values)
        if before == _EMPTY_LIST_BYTES + len(values) * _REFERENCE_BYTES:
            # The pinned CPython list grows by less than 2*(n+1)+8 slots.
            # Reserve the entire possible new table while its old table lives.
            self.check(_EMPTY_LIST_BYTES + (2 * (len(values) + 1) + 8) * _REFERENCE_BYTES)
        values.append(value)
        self.retain(getsizeof(values) - before)


class _PackedLayer:
    """Ordered rows of (original candidate, successor, atom slot) integers."""

    __slots__ = ('rows', 'blocks', 'atoms', 'budget', 'size', 'row_count', 'record', 'compact')

    def __init__(self, state_count, budget, candidate_count, state_limit):
        self.budget = budget
        self.record = _EDGE_FORMATS[_unsigned_field(candidate_count), _unsigned_field(state_limit)]
        self.compact = _SMALL_SLOT[self.record]
        self.blocks, self.atoms = [], []
        self.size = self.row_count = 0
        budget.retain(getsizeof(self) + getsizeof(self.blocks) + getsizeof(self.atoms)
            + 2 * getsizeof(MAX_MASS_OPERATIONS))
        self.rows = budget.buffer((state_count + 1) * _OFFSET.size)

    def add_atom(self, atom):
        slot = len(self.atoms)
        self.budget.append_reference(self.atoms, atom)
        return slot

    def append(self, candidate, successor, atom_slot):
        # Most layers use far fewer distinct costs than candidate edges.
        # Use the exact slot index, widening only the block that needs it.
        within = self.size % _EDGES_PER_BLOCK
        if within == 0:
            codec = self.compact if atom_slot <= 255 else self.record
            block = self.budget.buffer(_EDGES_PER_BLOCK * codec.size)
            self.budget.append_reference(self.blocks, block)
        else:
            block = self.blocks[-1]
            codec = self.compact if len(block)==_EDGES_PER_BLOCK*self.compact.size else self.record
            if atom_slot > 255 and codec is self.compact:
                # Reserve both allocations throughout the copy.
                expanded = self.budget.buffer(_EDGES_PER_BLOCK*self.record.size)
                for j in range(within):
                    self.record.pack_into(expanded, j*self.record.size,
                                          *codec.unpack_from(block, j*codec.size))
                released = getsizeof(block)
                self.blocks[-1] = block = expanded
                self.budget.allocated -= released
                codec = self.record
        codec.pack_into(block, within * codec.size, candidate, successor, atom_slot)
        self.size += 1

    def finish_row(self):
        self.row_count += 1
        _OFFSET.pack_into(self.rows, self.row_count * _OFFSET.size, self.size)

    def fold_successors(self, states, following, key):
        """Redirect each edge, including the unfinished row, in place.

        Keep the first full representative. No predecessor, candidate or
        probability mass is discarded. The frontier still has its hard cap.
        """
        mapping = self.budget.buffer(_OFFSET.size * len(states))
        following.clear()
        size = 0
        for pos, state in enumerate(states):
            slot = following.setdefault(key(state), size)
            if slot == size:
                states[size] = state
                size += 1
            _OFFSET.pack_into(mapping, pos*_OFFSET.size, slot)
        del states[size:]
        remaining = self.size
        for block in self.blocks:
            codec = self.compact if len(block) == _EDGES_PER_BLOCK*self.compact.size else self.record
            count = min(remaining, _EDGES_PER_BLOCK)
            for pos in range(0, count*codec.size, codec.size):
                choice, old, atom = codec.unpack_from(block, pos)
                new, = _OFFSET.unpack_from(mapping, old*_OFFSET.size)
                codec.pack_into(block, pos, choice, new, atom)
            remaining -= count
        self.budget.allocated -= getsizeof(mapping)

    def __iter__(self):
        for row in range(self.row_count):
            yield self[row]

    def row_bounds(self, row):
        if not 0 <= row < self.row_count:
            raise IndexError(row)
        start = _OFFSET.unpack_from(self.rows, row * _OFFSET.size)[0]
        stop = _OFFSET.unpack_from(self.rows, (row + 1) * _OFFSET.size)[0]
        return start, stop

    def records(self, start, stop):
        while start < stop:
            index, within = divmod(start, _EDGES_PER_BLOCK)
            block = self.blocks[index]
            codec = self.compact if len(block)==_EDGES_PER_BLOCK*self.compact.size else self.record
            count = min(_EDGES_PER_BLOCK-within, stop-start)
            yield from codec.iter_unpack(memoryview(block)[within*codec.size:(within+count)*codec.size])
            start += count

    def __getitem__(self, row):
        for candidate, successor, slot in self.records(*self.row_bounds(row)):
            yield _Edge(candidate, successor, self.atoms[slot])

    def positive_edge(self, row, rank, successor_masses, *, charge):
        """Read the chosen positive-mass edge from its original ordered row."""
        for edge in self[row]:
            charge('cdf_edge_scans', 1)
            if successor_masses[edge.successor]:
                if rank == 0:
                    return edge
                rank -= 1
        raise AssertionError('PATH_SAMPLING_CDF')


def _wide_receipt_selected(policy):
    if type(policy) is not dict or role_edge_storage(policy) is None:
        return False
    from .constrained_voicing import POLICY
    from .role_motion import ALGORITHM as ROLE_ALGORITHM
    return policy.get('policy_id') == POLICY and policy.get('algorithm') == ROLE_ALGORITHM


def result_mapping(result, *, policy=None):
    """Canonical portable receipt data; no typed Score or producer dependency."""
    return _encode_result(result, _wide_receipt_selected(policy))


def _encode_result(result, eligible):
    if type(result) is not PathSamplingResult:
        raise ValueError('PATH_SAMPLING_RESULT_INVALID')
    def encode(value):
        if isinstance(value, Fraction):
            if not eligible and max(value.numerator.bit_length(), value.denominator.bit_length()) > MAX_MASS_BITS:
                raise ValueError('PATH_RECEIPT_ENCODING_SCOPE')
            return dict(numerator=value.numerator, denominator=value.denominator)
        if is_dataclass(value):
            return {f.name: encode(getattr(value, f.name)) for f in fields(value)
                    if not (f.metadata.get('omit_none') and getattr(value, f.name) is None)}
        if type(value) is tuple:
            return [encode(item) for item in value]
        if type(value) is int and not eligible and value.bit_length() > MAX_MASS_BITS:
            raise ValueError('PATH_RECEIPT_ENCODING_SCOPE')
        return value
    value = encode(result)
    if eligible:
        from .path_receipt import convert
        return convert(value, encode=True)
    return value


def _packed_identity(graph, flags):
    """Bind the arithmetic to the locally reconstructed ordered DAG.

    No parent ID, serialized receipt, or producer-supplied digest can replace
    building every transition, cost and terminal predicate. The final block's
    unused bytes are zero-filled by the packed allocator.
    """
    signature = sha256()
    def frame(raw):
        signature.update(len(raw).to_bytes(8, 'little'))
        signature.update(raw)
    frame(bytes(flags))
    for layer in graph:
        frame(layer.record.format.encode('ascii'))
        frame(layer.compact.format.encode('ascii'))
        frame(_OFFSET.pack(layer.size))
        frame(layer.rows)
        for block in layer.blocks:
            frame(block)
        frame(_OFFSET.pack(len(layer.atoms)))
        for atom in layer.atoms:
            for number in (atom.cost, atom.weight.numerator, atom.weight.denominator):
                frame(number.to_bytes((number.bit_length()+7)//8, 'little'))
    return signature.hexdigest()


def result_values(value, *, policy):
    """Decode only an eligible constrained receipt before normal typed parsing."""
    if _wide_receipt_selected(policy):
        from .path_receipt import convert
        return convert(value, encode=False)
    if type(value) is dict and 'integer_encoding' in value:
        raise ValueError('PATH_RECEIPT_ENCODING_SCOPE')
    return value


def _state_hash(state):
    if isinstance(state, bool):
        raise ValueError('PATH_SAMPLING_STATE_INVALID')
    try:
        return hash(state)
    except TypeError as error:
        raise ValueError('PATH_SAMPLING_STATE_NOT_HASHABLE') from error


def _address_snapshot(address):
    if type(address) not in (list, tuple) or not address:
        raise ValueError('PATH_SAMPLING_ADDRESS_INVALID')
    pending = [address]
    count = 0
    while pending:
        value = pending.pop()
        count += 1
        if count > 4096:
            raise ValueError('PATH_SAMPLING_ADDRESS_LIMIT')
        if type(value) in (list, tuple):
            pending.extend(value)
        elif type(value) is dict and all(type(key) is str for key in value):
            pending.extend(value.values())
        elif value is not None and type(value) not in (str, int, bool):
            raise ValueError('PATH_SAMPLING_ADDRESS_INVALID')
    raw = json.dumps(address, ensure_ascii=True, allow_nan=False,
        sort_keys=True, separators=(',', ':'))
    if len(raw.encode('ascii')) > MAX_ADDRESS_BYTES:
        raise ValueError('PATH_SAMPLING_ADDRESS_LIMIT')
    return json.loads(raw)


def _mass_integer(address, upper, *, work=None, max_bits=MAX_MASS_BITS):
    """Exact bounded draw; preserve the original address law in its old domain.

    A wide draw concatenates unbiased 4096-bit blocks within max_bits. Rejection
    at a multiple of ``upper`` is unbiased and has sixteen bounded attempts.
    No process-wide integer conversion limit or shared local-choice law changes.
    """
    if (type(max_bits) is not int or not 1 <= max_bits <= MAX_PACKED_RECEIPT_BITS
            or type(upper) is not int or upper < 1 or upper.bit_length() > max_bits):
        raise ValueError('PATH_SAMPLING_MASS_BITS_LIMIT')
    block_upper = 1 << MAX_EDGE_BITS
    if upper <= block_upper:
        return integer(address, upper)
    blocks = (upper.bit_length() + MAX_EDGE_BITS - 1) // MAX_EDGE_BITS
    span = 1 << (blocks * MAX_EDGE_BITS)
    cutoff = span - span % upper
    for retry in range(16):
        value = 0
        for block in range(blocks):
            if work is not None:
                work()
            value = (value << MAX_EDGE_BITS) | integer(
                [ALGORITHM, address, 'wide_mass', retry, block], block_upper)
        if value < cutoff:
            return value % upper
    raise ValueError('PATH_SAMPLING_ADDRESSED_INTEGER_LIMIT')


def _arithmetic_bytes(value):
    if isinstance(value, Fraction):
        return getsizeof(value) + getsizeof(value.numerator) + getsizeof(value.denominator)
    return getsizeof(value)


def _sharing_scratch_bytes(width):
    """Conservative live cap for the direct-mapped caches and two class arrays."""
    small = getsizeof(2**32 - 1)
    rational = getsizeof(Fraction()) + 2 * getsizeof(2**MAX_MASS_BITS - 1)
    signature = getsizeof(b'') + _MAX_ROW_KEY_TERMS * _TERM_FIELDS.size
    term_entry = getsizeof((0, 0, None)) + 2 * small + rational
    row_entry = getsizeof((b'', 0)) + signature + small
    # Reserve full capacities even on cold/empty caches. One extra entry can
    # overlap eviction. The temporary bytearray/bytes pair and bounded rational
    # intermediates are included. Direct-mapped tables never resize.
    return (4 * _EMPTY_LIST_BYTES + (_TERM_SLOTS + _ROW_SLOTS + _VALUE_SLOTS) * _REFERENCE_BYTES
        + (_TERM_SLOTS + 1) * term_entry + (_ROW_SLOTS + 1) * row_entry
        + (_VALUE_SLOTS + 1) * small + 3 * signature + 12 * rational
        + 2 * (getsizeof(array('I')) + array('I').itemsize * width)
        + _MASS_CODEC_SCRATCH + 4096)


class _SealedMassLayer:
    """Independent bounded chunks of exact nonnegative reduced rationals."""
    __slots__ = ('blocks', 'size')

    def __init__(self, size):
        self.size = size
        self.blocks = [None] * ((size + _MASS_BLOCK_ROWS - 1) // _MASS_BLOCK_ROWS)


def _write_mass_pair(raw, numerator, denominator):
    n = (numerator.bit_length() + 7) // 8
    d = (denominator.bit_length() + 7) // 8
    raw.extend(_MASS_SIZES.pack(n, d))
    raw.extend(numerator.to_bytes(n, 'little'))
    raw.extend(denominator.to_bytes(d, 'little'))


def _encode_mass_chunk(raw, local, ordinary):
    # Nearby states often have different reduced fractions with a very large
    # common factor on each side. Store those factors once per chunk. This
    # changes neither the recurrence nor the rational values used in the CDF.
    coded = compress(raw, 1)
    blob = b'z' + coded if len(coded) < len(raw) else b'r' + raw
    if ordinary and len(local) > 1 and len(raw) > 4096:
        n = gcd(*(a for a, _ in local)) or 1
        d = gcd(*(b for _, b in local))
        if n.bit_length() + d.bit_length() > 64:
            factored = raw[:1 + raw[0]]
            _write_mass_pair(factored, n, d)
            for a, b in local:
                _write_mass_pair(factored, a // n, b // d)
            if len(factored) < len(raw):
                compressed = compress(factored, 1)
                other = b'Z' + compressed if len(compressed) < len(factored) else b'R' + factored
                if len(other) < len(blob):
                    return other
    return blob


def _seal_mass_layer(values, classes, raw_charge, allowance, visit):
    """Keep the raw layer whenever sealing would cost more or overlap the cap."""
    maximum = min(raw_charge - 1, allowance)
    count = (len(values) + _MASS_BLOCK_ROWS - 1) // _MASS_BLOCK_ROWS
    if maximum < _EMPTY_LIST_BYTES + count * _REFERENCE_BYTES + 256:
        return None, 0
    layer = _SealedMassLayer(len(values))
    charged = getsizeof(layer) + getsizeof(layer.blocks) + getsizeof(layer.size)
    for block, start in enumerate(range(0, len(values), _MASS_BLOCK_ROWS)):
        rows = min(_MASS_BLOCK_ROWS, len(values) - start)
        raw = bytearray(1 + rows)
        raw[0] = rows
        local = {}
        for pos in range(start, start + rows):
            value = values[pos]
            # The ordinary recurrence computes each state independently.
            # Deduplicate equal reduced rational bytes only inside this chunk.
            representative = classes[pos] if classes is not None else (value.numerator, value.denominator)
            slot = local.get(representative)
            if slot is None:
                slot = len(local)
                local[representative] = slot
                _write_mass_pair(raw, value.numerator, value.denominator)
            raw[1 + pos - start] = slot
        visit(rows)
        blob = _encode_mass_chunk(raw, local, classes is None)
        charged += getsizeof(blob)
        if charged > maximum:
            return None, 0
        layer.blocks[block] = blob
    return layer, charged


class _MassReader:
    """A draw reads at most its current chunk, never a complete decoded layer."""
    __slots__ = ('layer', 'block', 'data', 'charge')

    def __init__(self, layer, charge=None):
        self.layer = layer
        self.block = -1
        self.data = None
        self.charge = charge

    def __getitem__(self, index):
        if self.charge is not None:
            self.charge('cdf_sealed_lookups', 1)
        block, offset = divmod(index, _MASS_BLOCK_ROWS)
        if block != self.block:
            blob = self.layer.blocks[block]
            rows = min(_MASS_BLOCK_ROWS, self.layer.size - block * _MASS_BLOCK_ROWS)
            maximum = _mass_chunk_bound(rows)
            if blob[0] in (ord('z'), ord('Z')):
                if self.charge is not None:
                    self.charge('cdf_chunk_inflations', 1)
                stream = decompressobj()
                data = stream.decompress(blob[1:], maximum + 1)
                if not stream.eof or stream.unused_data:
                    raise ValueError('PATH_SAMPLING_SEALED_MASS_INVALID')
            elif blob[0] in (ord('r'), ord('R')):
                data = blob[1:]
            else:
                raise ValueError('PATH_SAMPLING_SEALED_MASS_INVALID')
            if len(data) > maximum:
                raise ValueError('PATH_SAMPLING_SEALED_MASS_INVALID')
            if self.charge is not None:
                self.charge('cdf_decoded_bytes', len(data))
            self.data = data
            self.block = block
        data = self.data
        slot = data[1 + offset]
        cursor = 1 + data[0]
        num_factor = den_factor = 1
        if self.layer.blocks[block][0] in (ord('Z'), ord('R')):
            n, d = _MASS_SIZES.unpack_from(data, cursor)
            cursor += _MASS_SIZES.size
            num_factor = int.from_bytes(data[cursor:cursor+n], 'little')
            den_factor = int.from_bytes(data[cursor+n:cursor+n+d], 'little')
            cursor += n + d
        for pos in range(slot + 1):
            n, d = _MASS_SIZES.unpack_from(data, cursor)
            cursor += _MASS_SIZES.size
            if pos == slot:
                return Fraction(num_factor * int.from_bytes(data[cursor:cursor+n], 'little'),
                    den_factor * int.from_bytes(data[cursor+n:cursor+n+d], 'little'))
            cursor += n + d


def _mass_chunk_bound(rows):
    return 1 + rows * (1 + _MASS_SIZES.size + 2 * ((MAX_MASS_BITS + 7) // 8))


def _integer_columns(atoms, size, following):
    """Bound every product and every partial sum before using integer units."""
    from math import lcm
    scale = common = 1
    extra = 0
    for atom in atoms:
        if not 0 <= atom.weight.numerator <= atom.weight.denominator:
            return None
        common = lcm(common, atom.weight.denominator)
        if common.bit_length() > MAX_MASS_BITS:
            return None
    for mass in following:
        if mass.numerator < 0:
            return None
        scale = lcm(scale, mass.denominator)
        if scale.bit_length() + common.bit_length() > MAX_MASS_BITS:
            return None
        extra = max(extra, mass.numerator.bit_length() - mass.denominator.bit_length() + 1)
    # Each edge weight is <= 1. Nonnegative numerators share a denominator,
    # hence every prefix is bounded by the sum of all terms in this layer.
    denominator = scale * common
    if denominator.bit_length() + extra + size.bit_length() > MAX_MASS_BITS:
        return None
    suffix = [None] * len(following)
    for index, mass in enumerate(following):
        suffix[index] = mass.numerator * (scale // mass.denominator)
    return denominator, suffix, common


def _complete_literal_layer(layer, following, space, work, retain):
    """Share a denominator within one ordinary, non-packed melody layer.

    No new probability model. Through the last term the sum is nonnegative
    and its numerator and denominator are bounded even before reduction.
    Fall back before doing work if there is no such proof, including room
    for every retained result and the live columns. Keep the literal trace
    path when an observer needs intermediate *reduced* bit widths.
    """
    if type(layer) is not tuple or not following:
        return None
    size = sum(map(len, layer))
    if size < 12 or max(m.denominator.bit_length() for m in following) < 64:
        return None
    integer = getsizeof((1 << MAX_MASS_BITS) - 1)
    scratch = (len(following) + 32) * (integer + _REFERENCE_BYTES)
    retained = len(layer) * (getsizeof(Fraction()) + 2 * integer)
    if scratch > _MASS_CODEC_SCRATCH or scratch + retained > space:
        return None
    units = _integer_columns((e.atom for row in layer for e in row), size, following)
    if units is None:
        return None
    denominator, suffix, common = units
    values = []
    for edges in layer:
        numerator = 0
        for edge in edges:
            work()
            work()
            weight = edge.atom.weight
            numerator += suffix[edge.successor] * (weight.numerator * (common // weight.denominator))
        value = Fraction(numerator, denominator)
        retain(value)
        values.append(value)
    return tuple(values)


def _common_units(layer, following):
    """Prove one exact integer unit for all products *and* prefix sums.

    Use only the layer's existing codec scratch. If the LCM or the largest
    possible row could exceed the ordinary bound, keep the original checked
    rational operations. Suffixes may be zero. We never divide by a mass.
    """
    if (type(layer) is not _PackedLayer or layer.size < 512 or not layer.atoms
            or len(layer.atoms) > 1024):
        return None
    # Upper bound the integer columns before allocating them. Each entry
    # uses one reference and at most one ordinary-width integer.
    unit = getsizeof((1 << MAX_MASS_BITS)-1) + _REFERENCE_BYTES
    if (len(following) + len(layer.atoms) + 32) * unit > _MASS_CODEC_SCRATCH:
        return None
    units = _integer_columns(layer.atoms, layer.size, following)
    if units is None:
        return None
    denominator, suffix, common = units
    weights = [None] * len(layer.atoms)
    for index, atom in enumerate(layer.atoms):
        weights[index] = atom.weight.numerator * (common // atom.weight.denominator)
    return denominator, suffix, weights


def _complete_ordinary_layer(layer, following, values, add, multiply, work, retain):
    """Evaluate the literal recurrence with a bounded, exact arithmetic cache.

    Unlike graph state merging, a hit here means both operands and the
    existing sum are numerically identical. The original traversal order,
    logical work, bit guards and stored-result charges are retained. Only
    use the already reserved codec scratch, before sealing the next layer.
    """
    units = _common_units(layer, following)
    if units is not None:
        denominator, suffix, weights = units
        for row in range(layer.row_count):
            numerator = 0
            for _, successor, slot in layer.records(*layer.row_bounds(row)):
                work()
                work()
                numerator += suffix[successor] * weights[slot]
            value = Fraction(numerator, denominator)
            retain(value)
            values[row] = value
        return
    largest = getsizeof(Fraction()) + 2 * getsizeof((1<<MAX_MASS_BITS)-1)
    # following and graph own suffix and weight. At most two more reduced
    # rationals (prefix and result) are kept by each entry.
    capacity = min(240, (_MASS_CODEC_SCRATCH-8192)//(2*largest+256))
    memo = [None]*capacity
    zero = Fraction(0)
    for row,edges in enumerate(layer):
        value = zero
        for edge in edges:
            suffix = following[edge.successor]
            weight = edge.atom.weight
            if not suffix:
                work()
                work()
                continue
            if capacity<=0 or suffix.denominator.bit_length()<128:
                value = add(value,multiply(weight,suffix))
                continue
            pos = hash((value.numerator, value.denominator, weight.numerator,
                        weight.denominator, suffix.numerator, suffix.denominator)) % capacity
            cache = memo[pos]
            if (cache is not None and cache[0]==value and cache[1]==weight
                    and cache[2]==suffix):
                work()
                work()
                value = cache[3]
                continue
            old = value
            value = add(value,multiply(weight,suffix))
            memo[pos] = (old,weight,suffix,value)
        retain(value)
        values[row] = value


def _complete_shared_layer(layer, following, next_class, values, *, add, multiply,
        retain, scan, stats, zero):
    """Evaluate original ordered sums, sharing equal exact terms and rows."""
    term_cache = [None] * _TERM_SLOTS
    row_cache = [None] * _ROW_SLOTS
    value_cache = [None] * _VALUE_SLOTS
    classes = array('I', [0]) * layer.row_count

    def terms(start, stop):
        for _, successor, slot in layer.records(start, stop):
            yield slot, next_class[successor]

    for row in range(layer.row_count):
        start, stop = layer.row_bounds(row)
        count = stop - start
        signature = None
        if count <= _MAX_ROW_KEY_TERMS:
            # A checksum only chooses a cache slot. Equality of the complete
            # ordered byte string is required. Candidate indices remain in the
            # original row used by the CDF; multiplicities remain in the key.
            raw = bytearray(count * _TERM_FIELDS.size)
            for position, (slot, representative) in enumerate(terms(start, stop)):
                _TERM_FIELDS.pack_into(raw, position * _TERM_FIELDS.size, slot, representative)
            scan(count)
            signature = bytes(raw)
            del raw
            row_slot = crc32(signature) % _ROW_SLOTS
            hit = row_cache[row_slot]
            if hit is not None and hit[0] == signature:
                representative = hit[1]
                values[row] = values[representative]
                classes[row] = representative
                stats['shared_row_hits'] += 1
                continue
            ordered = _TERM_FIELDS.iter_unpack(signature)
        else:
            ordered = terms(start, stop)

        value = zero
        for slot, representative in ordered:
            scan(1)
            suffix = following[representative]
            if not suffix:
                stats['zero_suffix_edges'] += 1
                continue
            weight = layer.atoms[slot].weight
            if weight.numerator == weight.denominator:
                term = suffix
                stats['unit_weight_edges'] += 1
            else:
                term_slot = (slot * 1000003 + representative) % _TERM_SLOTS
                hit = term_cache[term_slot]
                if hit is not None and hit[0] == slot and hit[1] == representative:
                    term = hit[2]
                    stats['shared_term_hits'] += 1
                else:
                    term = multiply(weight, suffix)
                    term_cache[term_slot] = (slot, representative, term)
            value = add(value, term) if value else term

        # Representatives are stable earlier row indices, not object IDs.
        # A numeric collision only evicts a reusable value, never equates two.
        bucket = ((value.numerator & _VALUE_MASK) * 31 + (value.denominator & _VALUE_MASK)) & _VALUE_MASK
        representative = value_cache[bucket]
        if representative is not None and values[representative] == value:
            value = values[representative]
            stats['shared_value_hits'] += 1
        else:
            representative = row
            value_cache[bucket] = row
            retain(value)
            stats['retained_shared_masses'] += 1
        values[row] = value
        classes[row] = representative
        if signature is not None:
            row_cache[row_slot] = (signature, representative)
    return classes


class _HistoryAcceptance:
    """Exact path rejection. Each retry starts at the original empty prefix.

    With lower bound b <= literal cost c, accept the proposed weighted
    transition with probability (12+b)^2/(12+c)^2. Multiplying by its proposal
    weight recovers the original edge weight. Unit-weight edges always pass.
    A rejected prefix discards its entire suffix, never just one voice.
    """
    def __init__(self, initial, layers, literal, laws, address, allowance):
        self.initial, self.layers, self.literal = initial, layers, literal
        self.laws, self.address, self.allowance = laws, address, allowance
        self.evaluated = 0
        self.rejections = []
        self.prechecked = None

    def accept(self, j, path, lower, attempt):
        if self.prechecked is not None:
            # A different literal decision required fresh CDF evaluation.
            # Its deterministic prefix has already consumed its exact checks.
            decision = next(self.prechecked, None)
            if decision is not None:
                choice, accepted = divmod(decision, 2)
                if choice != path[j]:
                    raise ValueError('PATH_SAMPLING_SELECTED_PATH_INCONSISTENT')
                return bool(accepted)
            self.prechecked = None
        if j == 0:
            self.state = self.initial
            self.lower, self.costs, self.draws = [], [], []
        if self.evaluated >= self.allowance:
            raise ValueError('PATH_SAMPLING_TRANSITION_CHECKS_LIMIT')
        self.evaluated += 1
        actual = self.literal(self.state, self.layers[j][path[j]], j)
        if actual is None:
            raise ValueError('PATH_SAMPLING_SELECTED_PATH_INCONSISTENT')
        self.state, cost = actual
        if (type(cost) is not int or cost < 0 or cost.bit_length() > MAX_EDGE_BITS
                or self.laws[j] != 'free' and cost < lower):
            raise ValueError('PATH_SAMPLING_HISTORY_ENVELOPE')
        draw = -1
        if self.laws[j] != 'free' and lower < cost:
            draw = _mass_integer(['history_accept', self.address, j, attempt, path], (12+cost)**2)
        self.lower.append(lower)
        self.costs.append(cost)
        self.draws.append(draw)
        accepted = draw < (12+lower)**2
        if not accepted and self.rejections is not None:
            # Only candidate indices, never a success bit or a literal cost.
            # The bounded prefix log fits in the scaled scratch allowance.
            # Longer retries still run normally but cannot share this draw.
            if self.evaluated + attempt + 1 <= 512:
                self.rejections.append(list(path))
            else:
                self.rejections = None
        return accepted

    def replay(self, graph, rejected, selected):
        """Recheck every literal acceptance decision on the local caller.

        An identical ordered proposal DAG fixes all CDF draws up to the
        first changed literal decision. Its lower costs do not identify the
        exact repetition costs. On divergence the conditional draw must be
        evaluated afresh with the original address and local history.
        """
        decisions = array('Q')
        for attempt, prefix in enumerate((*rejected, selected)):
            state, path = 0, []
            for j, choice in enumerate(prefix):
                layer = graph[j]
                for candidate, target, slot in layer.records(*layer.row_bounds(state)):
                    if candidate == choice:
                        break
                else:
                    raise ValueError('PATH_SAMPLING_SELECTED_PATH_INCONSISTENT')
                path.append(choice)
                state = target
                expected = attempt == len(rejected) or j + 1 < len(prefix)
                accepted = self.accept(j, path, layer.atoms[slot].cost, attempt)
                decisions.append(2 * choice + accepted)
                if accepted != expected:
                    self.prechecked = iter(decisions)
                    return False
        return True

    def receipt(self, attempts):
        return HistoryCorrection(attempts, self.evaluated, tuple(self.lower),
                                 tuple(self.costs), tuple(self.draws))


def sample_paths(layers, initial_state, advance, *, law, address, limits=None,
        search_profile=None, observer=None, terminal=None, layer_laws=None,
        storage_profile=None, correction=None):
    """Sample a complete path without optimizer dominance or soft pruning.

    ``advance(state, candidate, layer_index)`` returns None for an illegal edge
    or (immutable_state, nonnegative_integer_cost). Generic callbacks run once
    per examined pair. The fixed-lane proposal can supply a complete cached
    row with the same logical checks. Masses and draws use the exact stored
    transitions. A fixed-lane graph that folds unit-weight histories
    replays only the sampled path for its literal cost, charged separately.
    Callback/observer failures propagate without fallback.

    Optional ``terminal(state)`` is a strict boolean acceptance predicate. The
    graph's legal domains and all callbacks must be immutable during this call.
    Bounds reject an exhausted computation, not music proven infeasible.

    A delayed-factor correction uses the ordinary DAG as a proposal. A
    factor spanning two singleton blocks is tested only after their
    local corrections. A failed join invalidates both sides. Returned masses
    describe the proposal, explicitly labelled
    by the caller, which also owns the exact acceptance witness.
    """
    from .graph_profiles import CandidateProduct, current_observer, layer_candidates, profile_limits
    if type(law) is not str or law not in LAWS:
        raise ValueError('PATH_SAMPLING_LAW_INVALID')
    if correction is not None and storage_profile is not None:
        raise ValueError('PATH_SAMPLING_CORRECTION_STORAGE')
    if storage_profile is not None and (storage_profile != PACKED_STORAGE_REVISION
            or search_profile != 'role-history-exact-64k-v1'):
        raise ValueError('PATH_SAMPLING_STORAGE_PROFILE_INVALID')
    observer = current_observer() if observer is None else observer
    if observer is not None and not callable(observer):
        raise ValueError('PATH_SAMPLING_OBSERVER_INVALID')
    if not callable(advance):
        raise ValueError('PATH_SAMPLING_ADVANCE_INVALID')
    if terminal is not None and not callable(terminal):
        raise ValueError('PATH_SAMPLING_TERMINAL_INVALID')
    bounds = (MAX_LAYERS, MAX_LAYER_STATES, MAX_TOTAL_STATES, MAX_TRANSITION_CHECKS)
    if search_profile is not None:
        if limits is not None:
            raise ValueError('PATH_SAMPLING_LIMIT_AUTHORITY')
        bounds = profile_limits(search_profile)
    if limits is not None:
        from .musical_variety import GRAPH_LIMITS
        if type(limits) is not tuple or limits != GRAPH_LIMITS:
            raise ValueError('PATH_SAMPLING_UNKNOWN_LIMIT_PROFILE')
        bounds = limits
    max_layers, max_layer_states, max_total_states, max_checks = bounds
    if type(layers) not in (list, tuple):
        raise ValueError('PATH_SAMPLING_LAYERS_INVALID')
    if not layers:
        raise ValueError('PATH_SAMPLING_EMPTY_LAYERS')
    if len(layers) > max_layers:
        raise ValueError('PATH_SAMPLING_LAYERS_LIMIT')
    layers = tuple(layers)
    for candidates in layers:
        if type(candidates) is not tuple and not (
                search_profile is not None and type(candidates) is CandidateProduct):
            raise ValueError('PATH_SAMPLING_LAYER_INVALID')
        if not candidates:
            raise ValueError('PATH_SAMPLING_EMPTY_LAYER')
    if layer_laws is None:
        laws = (law,) * len(layers)
    elif (type(layer_laws) is not tuple or len(layer_laws) != len(layers)
            or any(type(item) is not str or item not in LAWS for item in layer_laws)):
        raise ValueError('PATH_SAMPLING_LAYER_LAWS_INVALID')
    else:
        laws = layer_laws
    address = _address_snapshot(address)
    schedule_hash = sha256(json.dumps(laws, separators=(',', ':')).encode('ascii')).hexdigest()
    _state_hash(initial_state)
    counts = []
    checked = legal = total_states = mass_operations = terminal_checks = 0
    arithmetic_bytes = peak_mass_bits = 0
    retry_rows = {}
    retry_bytes = 0
    cost_weight_atoms = cost_weight_pool_hits = pool_table_bytes = 0
    unit_weight = None
    phase, active_layer = 'graph', None
    graph = []
    states = (initial_state,)
    packed = None
    shared = False
    seal_ordinary = False
    shared_threshold = min(_SHARED_EDGE_THRESHOLD, MAX_MASS_OPERATIONS // 2)
    sharing_scratch = completion_scans = 0
    sharing_stats = dict(shared_row_hits=0, shared_term_hits=0, shared_value_hits=0,
        zero_suffix_edges=0, unit_weight_edges=0, retained_shared_masses=0,
        sealed_layers=0, sealed_mass_bytes=0, sealed_raw_bytes_released=0, seal_row_visits=0)
    cdf = dict(cdf_edge_scans=0, cdf_edge_scan_limit=0, cdf_sealed_lookups=0,
        cdf_sealed_lookup_limit=0, cdf_chunk_inflations=0, cdf_decoded_bytes=0, cdf_decoded_byte_limit=0)
    read_units = {'cdf_edge_scans': ('cdf_edge_scan_limit', 4096),
        'cdf_sealed_lookups': ('cdf_sealed_lookup_limit', 4096),
        'cdf_chunk_inflations': ('cdf_sealed_lookup_limit', 4096),
        'cdf_decoded_bytes': ('cdf_decoded_byte_limit', 1024 * 1024)}

    def emit(event, **fields):
        if observer is not None:
            observer(dict(owner='path_sampler', event=event, algorithm=ALGORITHM,
                search_profile=search_profile, bounds=bounds,
                stored_edge_limit=MAX_STORED_EDGES if packed is None else None,
                mass_bit_limit=MAX_MASS_BITS,
                edge_bit_limit=MAX_EDGE_BITS, peak_mass_bits=peak_mass_bits,
                arithmetic_revision=ARITHMETIC_REVISION,
                storage_revision=storage_profile or STORAGE_REVISION,
                **(dict(ordinary_suffix_sealing=True, ordinary_sealed_layers=sharing_stats['sealed_layers'],
                        ordinary_sealed_bytes=sharing_stats['sealed_mass_bytes']) if seal_ordinary else {}),
                **({} if packed is None else dict(
                    packed_edge_bytes=packed.allocated, peak_retained_packed_edge_bytes=packed.peak,
                    packed_edge_byte_limit=MAX_PACKED_EDGE_BYTES,
                    shared_mass_threshold=shared_threshold, shared_mass_active=shared,
                    completion_edge_scans=completion_scans, completion_edge_scan_limit=2 * legal,
                    shared_scratch_reserved_bytes=sharing_scratch, **sharing_stats, **cdf)),
                arithmetic_storage_bytes=arithmetic_bytes,
                arithmetic_storage_limit=MAX_MASS_STORAGE_BYTES,
                cost_weight_atoms=cost_weight_atoms, cost_weight_pool_hits=cost_weight_pool_hits,
                cost_weight_table_bytes=pool_table_bytes,
                mass_operation_limit=MAX_MASS_OPERATIONS,
                checked_transitions=checked, legal_transitions=legal,
                total_states=total_states, mass_operations=mass_operations, **fields))

    def fail(reason, **fields):
        emit('limit' if reason.endswith('LIMIT') else 'infeasible', reason=reason,
            phase=phase, layer=active_layer, **fields)
        raise ValueError(reason)

    def bounded(value, *, edge=False):
        nonlocal peak_mass_bits
        bits = max(value.numerator.bit_length(), value.denominator.bit_length())
        peak_mass_bits = max(peak_mass_bits, bits)
        if bits > (MAX_EDGE_BITS if edge else MAX_MASS_BITS):
            fail('PATH_SAMPLING_MASS_BITS_LIMIT', numerator_bits=value.numerator.bit_length(),
                denominator_bits=value.denominator.bit_length())
        return value

    def bounded_integer(value):
        nonlocal peak_mass_bits
        peak_mass_bits = max(peak_mass_bits, value.bit_length())
        if value.bit_length() > MAX_MASS_BITS:
            fail('PATH_SAMPLING_MASS_BITS_LIMIT', integer_bits=value.bit_length())
        return value

    def drop_retry_rows():
        nonlocal retry_bytes
        retry_rows.clear()
        retry_bytes = 0

    def storage(extra=0):
        if retry_bytes and arithmetic_bytes + extra + retry_bytes > MAX_MASS_STORAGE_BYTES:
            drop_retry_rows()
        if arithmetic_bytes + extra > MAX_MASS_STORAGE_BYTES:
            fail('PATH_SAMPLING_MASS_STORAGE_LIMIT', live_arithmetic_bytes=arithmetic_bytes+extra)

    def retain(value):
        nonlocal arithmetic_bytes
        size = _arithmetic_bytes(value)
        storage(size)
        arithmetic_bytes += size

    def shared_vector(size):
        nonlocal arithmetic_bytes
        charge = _EMPTY_LIST_BYTES + _REFERENCE_BYTES * size
        storage(charge)
        arithmetic_bytes += charge
        return [None] * size

    def scan(count):
        nonlocal completion_scans
        old = completion_scans
        completion_scans += count
        if completion_scans > 2 * legal:
            fail('PATH_SAMPLING_COMPLETION_SCANS_LIMIT')
        if completion_scans // 4096 != old // 4096:
            emit('progress', phase='completion_scan', layer=active_layer)

    def seal_visit(count):
        old = sharing_stats['seal_row_visits']
        sharing_stats['seal_row_visits'] += count
        if sharing_stats['seal_row_visits'] > total_states:
            fail('PATH_SAMPLING_MASS_SEAL_VISITS_LIMIT')
        if sharing_stats['seal_row_visits'] // 4096 != old // 4096:
            emit('progress', phase='mass_seal', layer=active_layer)

    def charge_read(unit, amount):
        bound, period = read_units[unit]
        before = cdf[unit]
        cdf[unit] += amount
        if cdf[unit] > cdf[bound]:
            fail('PATH_SAMPLING_CDF_READ_LIMIT', unit=unit)
        if cdf[unit] // period != before // period:
            emit('progress', phase='cdf_read', unit=unit, layer=active_layer)

    def mass_work():
        nonlocal mass_operations
        if mass_operations >= MAX_MASS_OPERATIONS:
            fail('PATH_SAMPLING_MASS_OPERATIONS_LIMIT')
        mass_operations += 1
        if mass_operations % 4096 == 0:
            emit('progress', phase='mass')

    def multiply(first, second):
        mass_work()
        return bounded(first * second)

    def add(first, second):
        mass_work()
        return bounded(first + second)

    if storage_profile == PACKED_STORAGE_REVISION:
        packed = _PackedStorage(fail)
        packed.retain(getsizeof(graph))
    history = None
    # Choose before building the graph or drawing. A joint onset with six
    # possible pitches in each of two lanes can already carry three attacks
    # of context, i.e. 36**3 histories before duration and coverage.
    suffix_keys = None
    role_fold = False
    domain_folded = False
    if (packed is not None and terminal is None and hasattr(advance, 'repetition_proposal')
            and any(len(row) >= 32 and weight != 'free'
                    for row, weight in zip(layers, laws, strict=True))):
        history = _HistoryAcceptance(initial_state, layers, advance, laws, address, max_checks)
        # Fold only histories proven indistinguishable before the next
        # weighted attack. A free edge has unit mass, even if its retained
        # representative has a different raw cost. Replay the literal costs
        # for the proof, never the representative's costs.
        if 'free' in laws and hasattr(advance, 'free_suffix_keys'):
            suffix_keys = advance.free_suffix_keys(laws)
        advance = advance.repetition_proposal()

    def literal_cost(path):
        # The representative's free edge has the correct mass but may
        # carry a different unweighted cost. Never cache the restored cost
        # by packed graph alone.
        nonlocal checked
        state, cost = initial_state, 0
        for j, choice in enumerate(path):
            if checked >= max_checks:
                fail('PATH_SAMPLING_TRANSITION_CHECKS_LIMIT')
            checked += 1
            edge = advance(state, layers[j][choice], j)
            if edge is None:
                raise ValueError('PATH_SAMPLING_SELECTED_PATH_INCONSISTENT')
            state, delta = edge
            cost += delta
        return cost

    emit('start', layers=len(layers))
    for index, candidates in enumerate(layers):
        active_layer = index
        if (history is None and terminal is None and correction is None
                and packed is not None and search_profile is not None
                and hasattr(advance, 'timed_proposal') and len(states) >= max_layer_states // 8
                and any(law != 'free' for law in laws[index:])):
            # Keep every prior edge. A long held chord can multiply the two
            # independent repetition histories even at single-note onsets.
            # Select the lower envelope before expanding this entire layer;
            # replay includes its literal prefix, with acceptance ratio one.
            history = _HistoryAcceptance(initial_state, layers, advance, laws, address, max_checks)
            advance = advance.timed_proposal()
            emit('timed_history_proposal', phase='graph', layer=index, frontier=len(states))
        if history is not None and hasattr(advance, 'reserve_frontier'):
            advance.reserve_frontier(index, len(states), len(candidates), max_layer_states)
        # Keep small receipts untouched in either storage representation.
        # Under pressure, merge successors
        # only by their proven future costs, including weighted re-entry
        # after a free episode. The first full musical state survives.
        # Retain every prefix edge and charge literal_cost at the end.
        if (history is None and suffix_keys is None and legal >= _ROLE_FOLD_AT
                and terminal is None and correction is None and search_profile is not None
                and hasattr(advance, 'role_suffix_keys') and 'free' in laws[index:]):
            suffix_keys = advance.role_suffix_keys(laws)
            role_fold = True
            emit('role_suffix_fold', phase='graph', layer=index)
        elif (packed is not None and history is None and suffix_keys is None
              and terminal is None and correction is None and legal >= _PACKED_FREE_FOLD_AT
              and hasattr(advance, 'free_suffix_keys')
              and all(law == 'free' for law in laws[index:])):
            # A long sequence can exhaust packed storage without any single
            # frontier reaching the state cap. With no weighted re-entry,
            # repetition memory has no remaining effect on the distribution.
            # Keep hard fields, prefix multiplicities and selected literal cost.
            suffix_keys = advance.free_suffix_keys(laws)
            emit('free_suffix_fold', phase='graph', layer=index, retained=len(states))
        # Visibility depends on the *following* attacks. At a weighted to
        # free boundary this can already remove invisible successor memory.
        key_of = suffix_keys(index) if suffix_keys is not None and (
            role_fold or history is not None or laws[index] == 'free') else None
        # An entirely weighted passage has no free suffix. It can still
        # index the exact lane tuples so that simultaneous attacks share
        # neutral templates, without folding any different histories.
        if (key_of is None and history is not None and len(candidates) >= 32
                and hasattr(advance, 'exact_lane_keys')):
            key_of = advance.exact_lane_keys()
        following = {}
        next_states = []
        outgoing = [] if packed is None else _PackedLayer(
            len(states), packed, len(candidates), max_layer_states)
        candidate_bytes = 0
        if packed is not None and type(candidates) is CandidateProduct:
            # The existing bounded Cartesian materialization avoids decoding
            # the same candidate for every predecessor. Under memory pressure
            # retain the immutable lazy domain and unchanged enumeration order.
            n = len(candidates)
            rank = len(candidates.counts)
            estimate = getsizeof(()) + n * (_REFERENCE_BYTES + getsizeof(())
                + rank * (_REFERENCE_BYTES + getsizeof(2**32 - 1))) + 4096
            # All preceding packed layers used the same state-width profile;
            # credit only their known savings against 12-byte records.
            saved_record_bytes = sum(item.size * (12 - item.record.size) for item in graph)
            if (n <= 4096 and n * rank <= 32768 and estimate <= saved_record_bytes
                    and packed.allocated + estimate <= MAX_PACKED_EDGE_BYTES // 2):
                packed.retain(estimate)
                candidate_bytes = estimate
                candidates = layer_candidates(candidates)
        cost_weights = {}
        index_table_bytes = 0
        pool_table_bytes = getsizeof(cost_weights)
        storage(pool_table_bytes)
        arithmetic_bytes += pool_table_bytes
        emit('layer_start', phase='graph', layer=index, frontier=len(states))
        prepare = (getattr(advance, 'prepared_proposal_row', None)
                   if history is not None and hasattr(key_of, 'lane') and len(candidates) >= 32 else None)
        width = len(candidates)
        for state in states:
            edges = []
            # Never span a cancellation checkpoint or the transition limit
            # in a batch. Restore logical indices even for skipped rejections.
            before = checked
            prepared = (prepare(state, candidates, index, key_of)
                        if prepare is not None and before % 4096 + width < 4096
                        and before + width <= max_checks else None)
            lazy = getattr(prepared, 'indexed', None)
            row = enumerate(candidates) if prepared is None else (lazy() if lazy else prepared)
            for candidate_index, candidate in row:
                if prepared is None:
                    if isinstance(candidate, bool):
                        raise ValueError('PATH_SAMPLING_CANDIDATE_INVALID')
                    if checked >= max_checks:
                        fail('PATH_SAMPLING_TRANSITION_CHECKS_LIMIT')
                    checked += 1
                    transition = advance(state, candidate, index)
                    if checked % 4096 == 0:
                        emit('progress', phase='graph', layer=index)
                    if transition is None:
                        continue
                    if type(transition) is not tuple or len(transition) != 2:
                        raise ValueError('PATH_SAMPLING_TRANSITION_INVALID')
                    successor, cost = transition
                else:
                    checked = before + candidate_index + 1
                    successor, cost, key = candidate
                if packed is None:
                    _state_hash(successor)
                    key = successor if key_of is None else key_of(successor)
                else:
                    if isinstance(successor, bool):
                        raise ValueError('PATH_SAMPLING_STATE_INVALID')
                    try:
                        if prepared is None:
                            key = successor if key_of is None else key_of(successor)
                        successor_index = following.setdefault(key, len(next_states))
                    except TypeError as error:
                        raise ValueError('PATH_SAMPLING_STATE_NOT_HASHABLE') from error
                    if (successor_index == max_layer_states and suffix_keys is None
                            and terminal is None and laws[index] == 'free'
                            and hasattr(advance, 'free_suffix_keys')):
                        suffix_keys = advance.free_suffix_keys(laws)
                        key_of = suffix_keys(index)
                        outgoing.fold_successors(next_states, following, key_of)
                        successor_index = following.setdefault(key_of(successor), len(next_states))
                        emit('free_suffix_fold', layer=index, retained=len(next_states))
                    if (successor_index == max_layer_states and not domain_folded
                            and history is None and terminal is None and laws[index] == 'free'
                            and hasattr(advance, 'domain_suffix_keys')):
                        # Escalate only where the ordinary free fold would
                        # still reject. Preserve all incoming choices, costs
                        # and masses, including the unfinished predecessor.
                        domain_folded = True
                        suffix_keys = advance.domain_suffix_keys(laws)
                        key_of = suffix_keys(index)
                        outgoing.fold_successors(next_states, following, key_of)
                        successor_index = following.setdefault(key_of(successor), len(next_states))
                        emit('domain_suffix_fold', layer=index, retained=len(next_states))
                if type(cost) is not int or cost < 0:
                    raise ValueError('PATH_SAMPLING_COST_INVALID')
                if cost.bit_length() > MAX_EDGE_BITS:
                    fail('PATH_SAMPLING_COST_BITS_LIMIT')
                legal += 1
                if packed is None and legal > MAX_STORED_EDGES:
                    fail('PATH_SAMPLING_STORED_EDGES_LIMIT')
                if (key not in following if packed is None else successor_index == len(next_states)):
                    if len(next_states) >= max_layer_states:
                        fail('PATH_SAMPLING_LAYER_STATES_LIMIT')
                    if total_states + len(next_states) >= max_total_states:
                        fail('PATH_SAMPLING_TOTAL_STATES_LIMIT')
                    if packed is None:
                        following[key] = len(next_states)
                    # A joint row supplies a neutral template index. Construct
                    # its full history only for a new, exact suffix key.
                    next_states.append(prepared.materialize(successor) if lazy else successor)
                stored = cost_weights.get(cost)
                if stored is None:
                    if laws[index] == 'free':
                        if unit_weight is None:
                            unit_weight = Fraction(1)
                            retain(unit_weight)
                        weight = unit_weight
                    else:
                        mass_work()
                        weight = Fraction(144, (12 + cost) ** 2)
                        if correction is not None and hasattr(correction, 'proposal_weight'):
                            weight = correction.proposal_weight(cost)
                        weight = bounded(weight, edge=True)
                        retain(weight)
                    # Both references now point to this exact immutable pair.
                    # A full pool retains new atoms per edge, as before; it
                    # never grows a second unbounded interning dictionary.
                    atom = _CostWeight(cost, weight)
                    retain(cost)
                    retain(atom)
                    cost_weight_atoms += 1
                    stored = atom if packed is None else outgoing.add_atom(atom)
                    if len(cost_weights) < 1024:
                        if packed is not None:
                            packed.retain(getsizeof(stored))
                            index_table_bytes += getsizeof(stored)
                        cost_weights[cost] = stored
                        size = getsizeof(cost_weights)
                        storage(size - pool_table_bytes)
                        arithmetic_bytes += size - pool_table_bytes
                        pool_table_bytes = size
                else:
                    cost_weight_pool_hits += 1
                if packed is None:
                    edges.append(_Edge(candidate_index, following[key], stored))
                else:
                    outgoing.append(candidate_index, successor_index, stored)
            if prepared is not None:
                checked = before + width
            if packed is None:
                outgoing.append(tuple(edges))
            else:
                outgoing.finish_row()
        if candidate_bytes:
            del candidates
            packed.allocated -= candidate_bytes
        if not next_states:
            fail('PATH_SAMPLING_NO_PATH')
        if packed is None:
            graph.append(tuple(outgoing))
        else:
            packed.append_reference(graph, outgoing)
        # Edges own their atoms. Release only the actual temporary lookup
        # table; every atom, cost and retained weight remains charged.
        cost_weights.clear()
        del cost_weights
        arithmetic_bytes -= pool_table_bytes
        if packed is not None:
            packed.allocated -= index_table_bytes
        pool_table_bytes = 0
        states = tuple(next_states)
        counts.append(len(states))
        total_states += len(states)
        if packed is not None:
            compact_blocks = sum(len(b) == outgoing.compact.size * _EDGES_PER_BLOCK
                                 for b in outgoing.blocks)
            wide_blocks = len(outgoing.blocks) - compact_blocks
        emit('layer_end', phase='graph', layer=index, retained=len(states),
            **({} if packed is None else dict(
                edge_record_bytes=outgoing.record.size if wide_blocks else outgoing.compact.size,
                compact_blocks=compact_blocks, wide_blocks=wide_blocks,
                layer_legal_edges=outgoing.size, layer_predecessors=outgoing.row_count)))

    phase, active_layer = 'terminal', None
    shared = packed is not None and legal > shared_threshold
    # Keep small in-memory receipts stable. When just one layer of legal
    # reduced fractions at the permitted width could exceed arithmetic RAM,
    # keep a common denominator per layer and stream its integer numerators.
    if packed is not None and (history is not None or shared and _requires_scaled_masses(legal, max(counts))
            or _adjacent_scaled_masses(legal, counts, laws)):
        from .mass_spool import current_mass_spool
        from .scaled_path_masses import evaluate_scaled, REVISION as scaled_revision
        flags = []
        for state in states:
            accepted = True
            if terminal is not None:
                terminal_checks += 1
                accepted = terminal(state)
                if type(accepted) is not bool:
                    raise ValueError('PATH_SAMPLING_TERMINAL_RESULT_INVALID')
                if terminal_checks % 4096 == 0:
                    emit('progress', phase='terminal')
            flags.append(accepted)

        def scaled_progress(event):
            nonlocal mass_operations, active_layer
            mass_operations = event['mass_operations']
            active_layer = event['layer']
            preflight = event.get('storage_preflight')
            emit('progress', phase='scaled_' + event['stage'], layer=active_layer,
                **({'storage_preflight': preflight} if preflight is not None else {}))

        phase = 'scaled_completion'
        pool = current_mass_spool()
        def arithmetic():
            if history is not None:
                history.allowance = max_checks - checked
            scaled = evaluate_scaled(graph, flags, pool=pool,law_schedule=laws,
                address=address,graph_mass_operations=mass_operations,
                graph_arithmetic_bytes=arithmetic_bytes,progress=scaled_progress,
                **({'history': history} if history is not None else {}),
                max_receipt_bits=MAX_PACKED_RECEIPT_BITS)
            result = PathSamplingResult(scaled['path'], scaled['total_cost'], tuple(counts),
                total_states, checked, legal, scaled['root'], scaled['probability'], scaled['path_mass'],
                scaled['trace'], laws, scaled['mass_operations'], terminal_checks)
            if history is not None:
                return result, scaled
            return result, {k:scaled[k] for k in ('peak_reduced_bits_observed','storage_revision',
                'arithmetic_ram_reserved_bytes','root_numerator_bits','root_denominator_bits')}
        reused = False
        try:
            # Adjacent wide layers can exceed RAM below the shared-edge threshold.
            # Their arithmetic is just as deterministic. Explicit workspaces
            # still execute and verify their entire own transaction.
            if pool is None:
                from score_data_generator.dataset.validation_session import operation_computation_result
                from score_data_generator.contracts.typed_wire import _wire_value
                from .path_receipt import convert
                binding = dict(dag=_packed_identity(graph, flags), laws=list(laws), address=address,
                    bounds=list(bounds), profile=storage_profile, algorithm=ALGORITHM, counts=counts,
                    checked=checked, legal=legal, terminal=terminal_checks, arithmetic_bytes=arithmetic_bytes,
                    initial_work=mass_operations, history_proposal=history is not None,
                    max_bits=MAX_PACKED_RECEIPT_BITS,
                    max_storage=MAX_MASS_STORAGE_BYTES, max_operations=MAX_MASS_OPERATIONS)
                def calculate():
                    result, stats = arithmetic()
                    summary = {k:stats[k] for k in ('peak_reduced_bits_observed',
                        'storage_revision','arithmetic_ram_reserved_bytes',
                        'root_numerator_bits','root_denominator_bits')}
                    rejected = None
                    if history is not None:
                        summary['attempts'] = stats['attempts']
                        rejected = history.rejections
                    return dict(result=_encode_result(result, True), stats=summary, rejected=rejected)
                cached, reused = operation_computation_result('packed_dag_arithmetic',scaled_revision,
                    binding, calculate)
                sampled = _wire_value(PathSamplingResult, convert(cached['result'], encode=False), 'dag.sample')
                scaled = cached['stats']
                if reused and history is not None:
                    history.allowance = max_checks - checked
                    rejected = cached['rejected']
                    if rejected is None or not history.replay(graph, rejected, sampled.path):
                        reused = False
                        sampled, scaled = arithmetic()
            else:
                sampled, scaled = arithmetic()
        except ValueError as error:
            emit('limit', phase=phase, layer=active_layer, reason=str(error))
            raise
        if history is not None:
            proof = history.receipt(scaled['attempts'])
            checked += proof.evaluated_edges
            sampled = replace(sampled, total_cost=sum(proof.literal_costs), checked_transitions=checked,
                              algorithm='exact-history-rejection-proposal-masses-v1', history_correction=proof)
        if suffix_keys is not None and history is None:
            cost = literal_cost(sampled.path)
            sampled = replace(sampled, total_cost=cost, checked_transitions=checked)
        mass_operations = sampled.mass_operations
        peak_mass_bits = max(peak_mass_bits,scaled['peak_reduced_bits_observed'])
        emit('complete', total_cost=sampled.total_cost, layer_state_counts=tuple(counts),
            scaled_arithmetic_reused=reused,
            scaled_storage_revision=scaled['storage_revision'],
            scaled_ram_reservation=scaled['arithmetic_ram_reserved_bytes'],
            root_numerator_bits=scaled['root_numerator_bits'],root_denominator_bits=scaled['root_denominator_bits'])
        return sampled
    seal_ordinary = not shared and _ordinary_sealing_needed(total_states + 1, arithmetic_bytes)
    store_layers = shared or seal_ordinary
    def finish():
        nonlocal phase, active_layer, terminal_checks, arithmetic_bytes, sharing_scratch
        if store_layers:
            # Below the original impossible-completion threshold run the original
            # recurrence verbatim, preserving prior receipts including work counts.
            sharing_scratch = _sharing_scratch_bytes(max(counts)) if shared else _MASS_CODEC_SCRATCH
            storage(sharing_scratch)
            arithmetic_bytes += sharing_scratch
            if shared:
                zero, one = Fraction(0), Fraction(1)
                retain(zero)
                retain(one)
            previous_raw_charge = arithmetic_bytes
            final_masses = shared_vector(len(states))
            if shared:
                classes = array('I', [0]) * len(states)
                terminal_representatives = {}
        else:
            final_masses = []
        for position, state in enumerate(states):
            accepted = True
            if terminal is not None:
                terminal_checks += 1
                accepted = terminal(state)
                if type(accepted) is not bool:
                    raise ValueError('PATH_SAMPLING_TERMINAL_RESULT_INVALID')
                if terminal_checks % 4096 == 0:
                    emit('progress', phase='terminal')
            if shared:
                final_masses[position] = one if accepted else zero
                classes[position] = terminal_representatives.setdefault(accepted, position)
            else:
                value = Fraction(int(accepted))
                retain(value)
                if seal_ordinary:
                    final_masses[position] = value
                else:
                    final_masses.append(value)
        masses = [None] * (len(layers) + 1)
        masses[-1] = final_masses if store_layers else tuple(final_masses)
        if store_layers:
            previous_raw_charge = arithmetic_bytes - previous_raw_charge
            del final_masses
        phase = 'completion_mass'
        for index in range(len(layers) - 1, -1, -1):
            active_layer = index
            if shared:
                layer = graph[index]
                initial_bytes = arithmetic_bytes
                values = shared_vector(layer.row_count)
                next_classes = _complete_shared_layer(layer, masses[index + 1], classes, values,
                    add=add, multiply=multiply, retain=retain, scan=scan, stats=sharing_stats, zero=zero)
                masses[index] = values
            else:
                initial_bytes = arithmetic_bytes
                width = counts[index-1] if index else 1
                if seal_ordinary:
                    values = shared_vector(width)
                    _complete_ordinary_layer(graph[index],masses[index+1],values,
                                             add,multiply,mass_work,retain)
                    masses[index] = values
                elif (observer is None and packed is None
                      and (exact := _complete_literal_layer(graph[index], masses[index + 1],
                            MAX_MASS_STORAGE_BYTES - arithmetic_bytes - retry_bytes,
                            mass_work, retain)) is not None):
                    masses[index] = exact
                else:
                    values = []
                    for edges in graph[index]:
                        value = Fraction(0)
                        for edge in edges:
                            value = add(value, multiply(edge.atom.weight, masses[index + 1][edge.successor]))
                        retain(value)
                        values.append(value)
                    masses[index] = tuple(values)
            if store_layers:
                current_raw_charge = arithmetic_bytes - initial_bytes
                sealed, size = _seal_mass_layer(masses[index + 1], classes if shared else None, previous_raw_charge,
                    MAX_MASS_STORAGE_BYTES - arithmetic_bytes, seal_visit)
                if sealed is not None:
                    masses[index + 1] = sealed
                    arithmetic_bytes += size - previous_raw_charge
                    sharing_stats['sealed_layers'] += 1
                    sharing_stats['sealed_mass_bytes'] += size
                    sharing_stats['sealed_raw_bytes_released'] += previous_raw_charge
                previous_raw_charge = current_raw_charge
                if shared:
                    classes = next_classes
                    del next_classes
            emit('layer_end', phase='completion_mass', layer=index)
        if shared:
            del classes
            arithmetic_bytes -= sharing_scratch - _MASS_CODEC_SCRATCH
        total_mass = masses[0][0]
        if not total_mass:
            fail('PATH_SAMPLING_NO_PATH')

        path = []
        trace = []
        current = total_cost = 0
        path_mass = Fraction(1)
        phase = 'sampling'
        index = attempt = 0
        joins = ()
        entrance_matches = True
        if correction is not None:
            crosses = getattr(correction, 'coupled_to_prefix', None)
            if crosses:
                # Only references to the existing edge costs are retained.
                deferred = shared_vector(len(layers))
                plan_joins = getattr(correction, 'proposal_joins', None)
                if plan_joins and not store_layers and packed is None:
                    # Only a correction that explicitly handles local paths
                    # beginning at arbitrary reachable states may opt in.
                    allowance = 8192 + len(layers) * (getsizeof(0) + 2*_REFERENCE_BYTES)
                    storage(allowance)
                    joins = tuple(plan_joins(counts))
                    if (any(type(j) is not int or not 0 < j < len(layers)
                            or not 1 < counts[j-1] <= 4 for j in joins)
                            or any(a >= b for a,b in zip(joins, joins[1:]))):
                        fail('PATH_SAMPLING_CORRECTION_JOINS')
                    if joins:
                        arithmetic_bytes += allowance
                # Reserve both checkpoint fractions and the temporary prefix.
                arithmetic_bytes += 2*(getsizeof(Fraction()) + 2*getsizeof(1 << MAX_MASS_BITS))
                arithmetic_bytes += _EMPTY_LIST_BYTES + len(layers)*_REFERENCE_BYTES
                storage()
            restart = local_start = (0, total_cost, path_mass, arithmetic_bytes)

        def distribution(index, current, next_layer, next_values):
            """Only this immutable DAG's row is reusable. Every draw stays fresh."""
            nonlocal retry_bytes
            cacheable = attempt and not store_layers and packed is None and _RETRY_CDF_BYTES
            if cacheable and (index, current) in retry_rows:
                options, integer_weights, integer_mass, cdf_bytes, logical = retry_rows[index, current]
                # Retain the original arithmetic work limit and receipt, including
                # logical work from proposals that will subsequently be rejected.
                storage(cdf_bytes)
                for _ in range(logical):
                    mass_work()
                return options, integer_weights, integer_mass, cdf_bytes
            before = mass_operations
            options = []
            denominator = 1
            cdf_bytes = 0
            for edge in graph[index][current]:
                if packed is not None:
                    charge_read('cdf_edge_scans', 1)
                completion = next_values[edge.successor]
                if not completion:
                    continue
                branch = multiply(edge.atom.weight, completion)
                cdf_bytes += _arithmetic_bytes(branch)
                mass_work()
                denominator = bounded_integer(
                    denominator // gcd(denominator, branch.denominator) * branch.denominator)
                storage(cdf_bytes + _arithmetic_bytes(denominator))
                # The packed table owns all edges. Keep only the existing CDF
                # masses and recover its chosen edge by positive-branch rank.
                options.append((edge if packed is None else None,
                    None if isinstance(next_layer, _SealedMassLayer) else completion, branch))
            if packed is not None:
                edge = None
            integer_weights = []
            integer_mass = 0
            for _edge, _completion, branch in options:
                mass_work()
                value = branch.numerator * (denominator // branch.denominator)
                integer_weights.append(value)
                integer_mass += value
                bounded_integer(integer_mass)
                cdf_bytes += _arithmetic_bytes(value)
                storage(cdf_bytes + _arithmetic_bytes(denominator) + _arithmetic_bytes(integer_mass))
            cdf_bytes += _arithmetic_bytes(denominator) + _arithmetic_bytes(integer_mass)
            if integer_mass > 1 << MAX_EDGE_BITS:
                # Cancel a common suffix factor only beyond the former draw domain.
                # Every previously supported addressed draw therefore stays exact.
                common = 0
                for value in integer_weights:
                    mass_work()
                    common = gcd(common, value)
                if common > 1:
                    for position, value in enumerate(integer_weights):
                        mass_work()
                        integer_weights[position] = value // common
                    integer_mass //= common
            if cacheable:
                # cdf_bytes includes every branch fraction and integer. The DAG
                # already owns edges and completions. Reserve list and row headers,
                # keys and dictionary growth conservatively inside the same cap.
                charge = (cdf_bytes + getsizeof(options) + getsizeof(integer_weights)
                          + sum(map(getsizeof, options)) + 640)
                if (retry_bytes + charge <= _RETRY_CDF_BYTES
                        and arithmetic_bytes + cdf_bytes + retry_bytes + charge <= MAX_MASS_STORAGE_BYTES):
                    retry_rows[index, current] = (
                        options, integer_weights, integer_mass, cdf_bytes, mass_operations - before)
                    retry_bytes += charge
            return options, integer_weights, integer_mass, cdf_bytes

        while index < len(layers):
            active_layer = index
            next_layer = masses[index + 1]
            state_layer = masses[index]
            if index in joins:
                # Draw the RIGHT block from its own mixture, never from
                # the incoming state of the already accepted left block.
                # After the local factors are accepted, equality contributes
                # 1/K to each coherent path (the same K at this fixed cut).
                # Conditioning on the left state before thinning the right
                # block would bias paths with rare right-side acceptances.
                viable = tuple(i for i,mass in enumerate(state_layer) if mass)
                mass_work()
                entry = _mass_integer([ALGORITHM, address, schedule_hash,
                    'bridge', index, restart[0], attempt], len(viable), work=mass_work)
                entrance_matches = current == viable[entry]
                current = viable[entry]
            if packed is not None or seal_ordinary:
                start, stop = (graph[index].row_bounds(current) if packed is not None
                               else (0, len(graph[index][current])))
                # Build once and scan at most once again to recover the chosen
                # positive edge. One additional successor and state mass enter the
                # trace. Each sealed lookup can open at most one bounded chunk.
                row_scans = 2 * (stop - start)
                cdf['cdf_edge_scan_limit'] += row_scans
                for table, reads in ((next_layer, row_scans + 1), (state_layer, 1)):
                    if isinstance(table, _SealedMassLayer):
                        cdf['cdf_sealed_lookup_limit'] += reads
                        cdf['cdf_decoded_byte_limit'] += reads * _mass_chunk_bound(min(table.size, _MASS_BLOCK_ROWS))
            next_values = _MassReader(next_layer, charge_read) if isinstance(next_layer, _SealedMassLayer) else next_layer
            state_values = _MassReader(state_layer, charge_read) if isinstance(state_layer, _SealedMassLayer) else state_layer
            options, integer_weights, integer_mass, cdf_bytes = distribution(index, current, next_layer, next_values)
            key = [ALGORITHM, address, schedule_hash, 'edge', index, path]
            if attempt:
                key.extend(('proposal', restart[0], attempt))
            draw = _mass_integer(key, integer_mass, work=mass_work)
            cursor = draw
            for rank, ((edge, completion, branch), weight) in enumerate(
                    zip(options, integer_weights, strict=True)):
                if cursor < weight:
                    if packed is not None:
                        edge = graph[index].positive_edge(current, rank, next_values, charge=charge_read)
                    if isinstance(next_layer, _SealedMassLayer):
                        completion = next_values[edge.successor]
                        retain(completion)
                    state_mass = state_values[current]
                    if isinstance(state_layer, _SealedMassLayer):
                        retain(state_mass)
                    mass_work()
                    conditional = bounded(branch / state_mass)
                    storage(cdf_bytes + _arithmetic_bytes(conditional) + _arithmetic_bytes(draw)
                        + _arithmetic_bytes(integer_mass) + _arithmetic_bytes(path_mass))
                    retain(conditional)
                    retain(draw)
                    retain(integer_mass)
                    trace.append(SamplingStep(edge.candidate, edge.atom.weight, completion,
                        state_mass, conditional, draw, integer_mass))
                    path.append(edge.candidate)
                    path_mass = multiply(path_mass, edge.atom.weight)
                    storage(cdf_bytes + _arithmetic_bytes(path_mass))
                    total_cost += edge.atom.cost
                    current = edge.successor
                    break
                cursor -= weight
            else:
                raise AssertionError('PATH_SAMPLING_CDF')
            # Once live scratch ends, only explicitly charged retry rows can
            # retain CDF vectors. Trace fields keep independently charged values.
            del options, integer_weights, branch, weight
            del next_values, state_values
            if correction is not None:
                # A singleton is a true separator for the *proposal*. Its right
                # block can be sampled conditional on the right-only factors
                # without discarding the left block. Do not inspect a crossing
                # factor early: that would condition the left side on a suffix
                # that a later local failure could replace.
                boundary = counts[index] == 1 or index + 1 == len(layers) or index + 1 in joins
                retry = None
                if crosses:
                    deferred[index] = edge.atom.cost if crosses(index, local_start[0]) else None
                if not crosses or deferred[index] is None:
                    if not correction.accept(index, path, edge.atom.cost, attempt):
                        retry = local_start
                if boundary and retry is None and not entrance_matches:
                    retry = restart
                if crosses and boundary and retry is None:
                    for j in range(local_start[0], index + 1):
                        if deferred[j] is None:
                            continue
                        mass_work()
                        if not correction.accept(j, path[:j+1], deferred[j], attempt):
                            retry = restart
                            break
                if retry is not None:
                    local_start = retry
                    index, total_cost, path_mass, arithmetic_bytes = retry
                    del path[index:], trace[index:]
                    current = required_entry if index in joins else 0
                    entrance_matches = True
                    attempt += 1
                    continue
                if index + 1 in joins:
                    required_entry = current
                    local_start = (index + 1, total_cost, path_mass, arithmetic_bytes)
                elif counts[index] == 1:
                    if correction.separates(index):
                        drop_retry_rows()
                        restart = local_start = (index + 1, total_cost, path_mass, arithmetic_bytes)
                        attempt = 0
                    elif crosses:
                        local_start = (index + 1, total_cost, path_mass, arithmetic_bytes)
            emit('draw', phase='sampling', layer=index, candidate_index=path[-1])
            index += 1
        phase, active_layer = 'receipt', None
        drop_retry_rows()
        if store_layers:
            arithmetic_bytes -= _MASS_CODEC_SCRATCH
        mass_work()
        probability = bounded(path_mass / total_mass)
        retain(path_mass)
        retain(probability)
        if suffix_keys is not None:
            total_cost = literal_cost(path)
        emit('complete', total_cost=total_cost, layer_state_counts=tuple(counts),
            probability=probability, total_mass=total_mass)
        return PathSamplingResult(tuple(path), total_cost, tuple(counts), total_states,
            checked, legal, total_mass, probability, path_mass, tuple(trace), laws,
            mass_operations, terminal_checks)

    # A reconstructed packed graph includes every ordered edge with its real
    # cost. Share the expensive reverse sweep only inside one validation scope.
    # Never cache authorization or bypass transitions, terminal predicates,
    # rejection callbacks or an independent reader's fresh operation.
    if not (packed is not None and store_layers and terminal is None
            and correction is None and legal >= _ORDINARY_REUSE_AT):
        return finish()
    from score_data_generator.dataset.validation_session import operation_computation_result
    from score_data_generator.contracts.typed_wire import _wire_value
    binding = dict(dag=_packed_identity(graph, ()), laws=list(laws), address=address,
        bounds=list(bounds), profile=storage_profile, algorithm=ALGORITHM, counts=counts,
        checked=checked, legal=legal, arithmetic_bytes=arithmetic_bytes, initial_work=mass_operations,
        folded=suffix_keys is not None, shared=shared, sealed=seal_ordinary,
        edge_bits=MAX_EDGE_BITS, max_bits=MAX_MASS_BITS, max_storage=MAX_MASS_STORAGE_BYTES,
        max_operations=MAX_MASS_OPERATIONS)
    value, reused = operation_computation_result('ordinary_dag_arithmetic', ARITHMETIC_REVISION,
        binding, lambda: _encode_result(finish(), False))
    result = _wire_value(PathSamplingResult, value, 'ordinary.dag.sample')
    if reused:
        # Free suffixes can share the same edge law yet have different
        # literal musical costs. Replay the selected path in this owner.
        if suffix_keys is not None:
            result = replace(result, total_cost=literal_cost(result.path), checked_transitions=checked)
        mass_operations = result.mass_operations
        phase, active_layer = 'receipt', None
        emit('complete', total_cost=result.total_cost, layer_state_counts=tuple(counts),
             probability=result.probability, total_mass=result.total_mass, ordinary_arithmetic_reused=True)
    return result
