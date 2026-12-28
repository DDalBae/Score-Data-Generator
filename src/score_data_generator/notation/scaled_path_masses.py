"""Exact complete-path sums with one integer scale per harmonic graph layer."""
from array import array
from collections import OrderedDict
from contextlib import nullcontext
from fractions import Fraction
from hashlib import sha256
import json
from math import gcd
from struct import calcsize
from sys import getsizeof

from score_data_generator.notation.path_sampling import (
    ALGORITHM, MAX_EDGE_BITS, MAX_MASS_BITS, MAX_MASS_OPERATIONS, MAX_PACKED_RECEIPT_BITS,
    MAX_MASS_STORAGE_BYTES, SamplingStep, _address_snapshot, _mass_integer,
)


REVISION = 'scaled-complete-path-integers-v1'
# A scale is an internal integer representation. Each graph computes a tighter
# bound from its own reduced weights and maximum number of suffix paths.
# Canonical rationals use the limit selected by the caller's receipt policy.
MAX_SCALED_BITS = 65_536
CACHE_ENTRIES = 1024
_DOT_AT = MAX_MASS_OPERATIONS // 2
_BLOCK_ROWS = 8192
_GROUP_AT = 512
MAX_ROWS = 65_536
MAX_LAYERS = 1024


class _Work:
    def __init__(self, initial, progress):
        if type(initial) is not int or not 0 <= initial <= MAX_MASS_OPERATIONS:
            raise ValueError('SCALED_GRAPH_WORK_BINDING')
        self.total = initial
        self.counts = {'graph': initial}
        self.progress = progress
        self.layer = None

    def charge(self, kind, count=1):
        if count > MAX_MASS_OPERATIONS - self.total:
            raise ValueError('PATH_SAMPLING_MASS_OPERATIONS_LIMIT')
        previous = self.total
        self.total += count
        self.counts[kind] = self.counts.get(kind, 0) + count
        if self.total // 8192 != previous // 8192:
            self.emit('work')

    def emit(self, stage, **fields):
        if self.progress is not None:
            self.progress(dict(owner='scaled_path_masses', event='progress', stage=stage,
                layer=self.layer, mass_operations=self.total, **fields))


def _prepare(graph, terminal_size, work, graph_arithmetic_bytes):
    if not 1 <= len(graph) <= MAX_LAYERS:
        raise ValueError('SCALED_LAYER_COUNT')
    sizes = tuple(layer.row_count for layer in graph) + (terminal_size,)
    if (sizes[0] != 1 or sum(sizes[1:]) > 8_388_608
            or any(type(n) is not int or not 1 <= n <= MAX_ROWS for n in sizes)):
        raise ValueError('SCALED_STATE_SHAPE')
    scales = [1] * len(sizes)
    bits = [1] * len(sizes)
    multipliers = [None] * len(graph)
    path_bound = 1
    max_degree = 0
    q_bytes = 0
    for i in range(len(graph)-1, -1, -1):
        layer = graph[i]
        work.layer = i
        common = 1
        for atom in layer.atoms:
            weight = atom.weight
            if type(weight) is not Fraction or not 0 < weight <= 1:
                raise ValueError('SCALED_EDGE_WEIGHT')
            if max(weight.numerator.bit_length(), weight.denominator.bit_length()) > MAX_EDGE_BITS:
                raise ValueError('PATH_SAMPLING_MASS_BITS_LIMIT')
            work.charge('scale_gcd_div_mul', 3)
            common = (common // gcd(common,weight.denominator)) * weight.denominator
            if common.bit_length() > MAX_SCALED_BITS:
                raise ValueError('SCALED_INTEGER_REPRESENTATION_LIMIT')
        # q <= common for every positive edge weight. Check the complete
        # prospective tuple and integer capacity before building it.
        prospective = getsizeof(()) + len(layer.atoms) * (calcsize('P') + getsizeof(common))
        if graph_arithmetic_bytes + q_bytes + prospective + 65_536 > MAX_MASS_STORAGE_BYTES:
            raise ValueError('PATH_SAMPLING_MASS_STORAGE_LIMIT')
        work.charge('scale_coefficients', 2 * len(layer.atoms))
        q = tuple((common // atom.weight.denominator) * atom.weight.numerator for atom in layer.atoms)
        multipliers[i] = q
        q_bytes += getsizeof(q) + sum(map(getsizeof,q))
        degree = max(stop-start for start,stop in (layer.row_bounds(j) for j in range(layer.row_count)))
        if not 1 <= degree <= 8_388_608:
            raise ValueError('SCALED_CANDIDATE_BOUND')
        max_degree = max(max_degree, degree)
        # Every path has mass <=1. The product of remaining maximum row
        # degrees bounds its layer's total path count, even with dead ends.
        work.charge('scale_path_bounds', 3)
        path_bound *= degree
        scales[i] = common * scales[i+1]
        bits[i] = (scales[i] * path_bound).bit_length()
        if bits[i] > MAX_SCALED_BITS:
            raise ValueError('SCALED_INTEGER_REPRESENTATION_LIMIT')
    return sizes, tuple(scales), tuple(bits), tuple(multipliers), max_degree, q_bytes


def _ram(pool, sizes, scales, bits, max_degree, q_bytes, graph_arithmetic_bytes):
    if type(graph_arithmetic_bytes) is not int or not 0 <= graph_arithmetic_bytes <= MAX_MASS_STORAGE_BYTES:
        raise ValueError('SCALED_GRAPH_ARITHMETIC_BINDING')
    pointer = calcsize('P')
    large = getsizeof((1 << max(bits)) - 1)
    key = getsizeof(()) + max_degree * (pointer + getsizeof(2**32-1))
    # Charge a full original-index key and a full-width contribution per
    # direct LRU entry, including a transient insertion prior to eviction.
    cache = (CACHE_ENTRIES + 1) * (512 + key + large)
    dot_capacity = cache
    # Representative lookup uses the cache allocation before the LRU opens.
    cache += getsizeof(array('H')) + max(sizes) * array('H').itemsize
    # One row's grouping lists, positive CDF amplitudes and arithmetic
    # temporaries. Scales/coefficients are charged independently of the spool.
    row = (max_degree + 1) * (4 * large + 512)
    trace = (len(sizes) + 1) * (12 * large + 1024)
    overhead = q_bytes + sum(map(getsizeof,scales)) + 12 * large + 65_536
    shared = graph_arithmetic_bytes + pool.ram_bytes(sizes,bits) + row + overhead
    # Preserve the grouping and LRU schedule of already affordable graphs.
    # _build returns only the workspace vectors and integer counters. Its
    # alias table, cache and two adjacent columns are gone before _draw
    # allocates any path or trace, including during a proposal retry.
    # Keep every shared allocation and both peak reservations in the bound.
    used = shared + cache + trace
    if used > MAX_MASS_STORAGE_BYTES:
        used = shared + max(cache, trace)
    if used > MAX_MASS_STORAGE_BYTES:
        raise ValueError('PATH_SAMPLING_MASS_STORAGE_LIMIT')
    return used, dot_capacity


def _quotient_bits(value, divisor):
    if value == 0:
        return 0
    difference = value.bit_length() - divisor.bit_length()
    return difference + int(value >= divisor << difference)


class _Wire:
    def __init__(self, diagnostic, limit):
        self.diagnostic = diagnostic
        self.limit = limit
        self.suspect_states = 0
        self.comparisons = 0
        self.first = None
        self.peak = 0

    def observe(self, kind, layer, row, numerator, denominator, work):
        raw_bits = max(numerator.bit_length(),denominator.bit_length())
        if raw_bits <= self.limit and kind == 'state':
            # N_i and D_i fit the proven bound for their layer. Reduction can
            # only decrease their widths, so this state needs no additional GCD.
            return
        if self.diagnostic and self.first is not None and kind == 'state':
            # One actual wide reduced state proves the old bound is
            # insufficient. The root and chosen ratios are checked separately.
            return
        work.charge('wire_reduction_gcd')
        common = gcd(numerator,denominator)
        n, d = _quotient_bits(numerator,common), _quotient_bits(denominator,common)
        self.comparisons += 2
        self.peak = max(self.peak,n,d)
        if kind == 'state':
            self.suspect_states += 1
        if max(n,d) > self.limit and self.first is None:
            self.first = dict(kind=kind,layer=layer,row=row,numerator_bits=n,denominator_bits=d)
            work.emit('canonical_width', violation=self.first)
            if not self.diagnostic:
                raise ValueError('PATH_SAMPLING_MASS_BITS_LIMIT')


def _suffix_aliases(values, count, *, broad=False):
    """Within one common scale equal numerators have identical arithmetic.

    Use the original state indices in the CDF. Dropping an alias on eviction
    only costs a future addition, never a path or an occurrence of an edge.
    """
    indices = array('H', [0]) * count
    # A bounded table of row indices avoids flushing every equality when a
    # wide layer outgrows the small dictionary. Verify the full integer on a
    # hit. Collisions can only cost reuse. This uses the pre-LRU space
    # (<= 256 bytes per reserved entry) and at most one extra read per row.
    table = array('I', [0]) * min(MAX_ROWS, 64*CACHE_ENTRIES) if broad else None
    seen = {}
    dead = None
    scan = getattr(values, 'scan_ordered', None)
    ordered = scan(indices) if scan is not None else (values[j] for j in range(count))
    for j, value in enumerate(ordered):
        if not value:
            if dead is None:
                dead = j
            indices[j] = dead
            continue
        if table:
            pos = hash(value) % len(table)
            saved = table[pos]
            if saved and values[saved - 1] == value:
                indices[j] = saved - 1
            else:
                indices[j] = j
                table[pos] = j + 1
            continue
        representative = seen.get(value)
        if representative is None:
            if len(seen) == CACHE_ENTRIES:
                seen.clear()
            representative = seen[value] = j
        indices[j] = representative
    return indices, dead


class _DotCache(OrderedDict):
    """Reuse short products by byte cost within the admitted workspace.

    The ordinary LRU reserves every key at the maximum graph degree.
    A single term or a short subexpression needs only its own tuple,
    uint32 words and current numerator. Never retain a reference to a
    following vector or reuse arithmetic across layers.
    """
    def __init__(self, spare):
        super().__init__()
        self.spare = spare
        self.used = 0

    @staticmethod
    def _size(key, value):
        # Include dict buckets, links and allocator overhead. The packed
        # slot and successor are each <= 65535, even in a maximum layer.
        return 512 + getsizeof(key) + len(key) * getsizeof(0xffffffff) + getsizeof(value)

    def remember(self, key, value):
        size = self._size(key, value)
        while self and self.used + size > self.spare:
            self.used -= self._size(*self.popitem(last=False))
        if size > self.spare:
            return
        self.used += size
        self[key] = value


def _shared_dot(terms, coefficients, following, cache, work):
    """Exact weighted row sum with common contiguous subexpressions.

    A changed repetition charge commonly affects one edge of an otherwise
    identical row. Keep the other blocks reusable, even if their coefficients
    differ. Keys are ordered words of (coefficient index, suffix alias);
    both are layer-local uint16 indices. Never combine or sort CDF entries.
    One repeated word still contributes once per occurrence in its parent.
    The direct LRU has the same worst-case key size reserved by _ram.
    """
    value = cache.get(terms)
    if value is not None:
        cache.move_to_end(terms)
        return value, 1
    hits = 0
    if len(terms) == 1:
        word, = terms
        q = coefficients[word >> 16]
        numerator = following[word & 65535]
        if q == 1:
            value = numerator
        elif numerator == 1:
            value = q
        else:
            work.charge('group_multiply')
            value = q * numerator
    else:
        # A power-of-two prefix preserves hits if a row grows at the tail.
        cut = 1 << ((len(terms) - 1).bit_length() - 1)
        left, first = _shared_dot(terms[:cut], coefficients, following, cache, work)
        right, last = _shared_dot(terms[cut:], coefficients, following, cache, work)
        hits = first + last
        work.charge('row_sum')
        value = left + right
    cache.remember(terms, value)
    return value, hits


def _group_window(sizes, bits, ram):
    """Bound both the transient sort keys and full-width pending results."""
    per_row = 320 + getsizeof((1 << max(bits)) - 1)
    width = min(max(sizes), _BLOCK_ROWS, max(0, MAX_MASS_STORAGE_BYTES-ram)//per_row)
    return (width, width * per_row) if width >= _GROUP_AT else (0, 0)


def _weighted_blocks(layer, aliases, dead, coefficients, following, cache, work, width):
    """Visit similar successor rows together. Publish in original row order.

    Only the arithmetic schedule changes. One centre-edge index per nonempty
    row is an optional locality hint, never a comparison of musical content.
    Reads for these hints are counted separately from actual contributions.
    """
    def pivot(row):
        nonlocal probes
        lo, hi = layer.row_bounds(row)
        if hi == lo:
            return -1
        pos = (lo + hi) // 2
        _, successor, _ = next(layer.records(pos, pos + 1))
        probes += 1
        return aliases[successor]

    probes = 0
    group = width if width and layer.row_count >= _GROUP_AT else 1
    for base in range(0, layer.row_count, group):
        stop = min(base + group, layer.row_count)
        rows = range(base, stop)
        order = sorted(rows, key=pivot) if group > 1 else rows
        pending = [None] * len(rows)
        for row in order:
            start, end = layer.row_bounds(row)
            terms = tuple((slot << 16) | aliases[successor]
                          for _, successor, slot in layer.records(start, end)
                          if aliases[successor] != dead)
            total, matched = (_shared_dot(terms, coefficients, following, cache, work)
                              if terms else (0, 0))
            pending[row - base] = total, matched, len(terms), end-start
        for row in rows:
            yield row, pending[row - base], probes
        del pending, order


def _column_bytes(size, bits):
    return getsizeof([]) + size * (calcsize('P') + getsizeof((1 << bits)-1))


def _build(graph, flags, tx, sizes, scales, bits, multipliers, work, wire, width=0,
           dot_bytes=0, column_bytes=0):
    vectors = [None] * len(sizes)
    vectors[-1] = tx.vector(len(graph))
    for j, flag in enumerate(flags):
        if type(flag) is not bool:
            raise ValueError('PATH_SAMPLING_TERMINAL_RESULT_INVALID')
        vectors[-1][j] = int(flag)
    scans = groups = hits = hints = 0
    # Keep only the two adjacent frontiers when they fit in pre-admitted
    # space. Never skip the durable row, final digest, or cold CDF access.
    hot = None
    pressure = sum(layer.size for layer in graph) >= _DOT_AT
    for i in range(len(graph)-1,-1,-1):
        work.layer = i
        layer = graph[i]
        cache = OrderedDict()
        values = vectors[i] = tx.vector(i)
        following = vectors[i+1] if hot is None else hot
        hot = [None] * sizes[i] if _column_bytes(sizes[i], bits[i]) <= column_bytes else None
        aliases, dead = _suffix_aliases(following, sizes[i+1], broad=bool(width and sizes[i+1] > CACHE_ENTRIES))
        share_blocks = (pressure and 1 < len(multipliers[i]) <= MAX_ROWS
                        and any(q != 1 for q in multipliers[i]))
        if share_blocks:
            cache = _DotCache(dot_bytes)
            probes = 0
            for row, (total, matched, length, scanned), probes in _weighted_blocks(
                    layer, aliases, dead, multipliers[i], following, cache, work, width):
                scans += scanned
                groups += length
                hits += matched
                if total < 0 or total.bit_length() > bits[i]:
                    raise ValueError('SCALED_NUMERATOR_BOUND')
                wire.observe('state', i, row, total, scales[i], work)
                values[row] = total
                if hot is not None:
                    hot[row] = total
            hints += probes
            cache.clear()
            del aliases
            work.emit('complete_layer',rows=layer.row_count,scanned_edges=scans,group_hits=hits)
            continue
        for row in range(layer.row_count):
            start, stop = layer.row_bounds(row)
            scans += stop-start
            portions = {}
            for _, successor, slot in layer.records(start,stop):
                index = aliases[successor]
                if index != dead:
                    portions.setdefault(multipliers[i][slot],[]).append(index)
            groups += len(portions)
            total = None
            for q, successors in portions.items():
                key = q, tuple(sorted(successors))
                contribution = cache.get(key)
                if contribution is None:
                    # Rows with different contextual costs can still have the
                    # same suffix multiset. Share its unweighted sum using
                    # the identity coefficient in the same bounded cache.
                    plain = (1, key[1])
                    subtotal = cache.get(plain)
                    if subtotal is None:
                        subtotal = following[successors[0]]
                        for at in successors[1:]:
                            work.charge('group_sum')
                            subtotal += following[at]
                        if q != 1 and len(successors) >= 3:
                            cache[plain] = subtotal
                            if len(cache) > CACHE_ENTRIES:
                                cache.popitem(last=False)
                    else:
                        cache.move_to_end(plain)
                    if q == 1:
                        contribution = subtotal
                    elif subtotal == 1:
                        contribution = q
                    else:
                        work.charge('group_multiply')
                        contribution = q * subtotal
                    cache[key] = contribution
                    if len(cache) > CACHE_ENTRIES:
                        cache.popitem(last=False)
                else:
                    hits += 1
                    cache.move_to_end(key)
                if total is None:
                    total = contribution
                else:
                    work.charge('row_sum')
                    total += contribution
            if total is None:
                total = 0
            if total < 0 or total.bit_length() > bits[i]:
                raise ValueError('SCALED_NUMERATOR_BOUND')
            wire.observe('state',i,row,total,scales[i],work)
            values[row] = total
            if hot is not None:
                hot[row] = total
        cache.clear()
        del aliases
        work.emit('complete_layer',rows=layer.row_count,scanned_edges=scans,group_hits=hits)
    return vectors, dict(scanned_edges=scans,groups=groups,group_hits=hits,group_index_probes=hints)


def _fraction(numerator, denominator, work):
    work.charge('ratio_gcd')
    # Fraction's division by its gcd executes two integer quotients.
    work.charge('ratio_quotients',2)
    return Fraction(numerator,denominator)


def _draw(graph, vectors, scales, bits, multipliers, laws, address, work, wire,
          history=None, attempt=0):
    schedule_hash = sha256(json.dumps(laws,separators=(',',':')).encode('ascii')).hexdigest()
    path, trace = [], []
    state = cost = 0
    path_mass = Fraction(1)
    root = _fraction(vectors[0][0],scales[0],work)
    if not root:
        raise ValueError('PATH_SAMPLING_NO_PATH')
    for i,layer in enumerate(graph):
        work.layer = i
        options = []
        start,stop = layer.row_bounds(state)
        common_terms = 0
        checked_sum = 0
        for candidate, successor, slot in layer.records(start,stop):
            following = vectors[i+1][successor]
            q = multipliers[i][slot]
            if following == 0:
                continue
            if q == 1:
                amplitude = following
            else:
                work.charge('cdf_amplitude_multiply')
                amplitude = q * following
            work.charge('cdf_amplitude_gcd')
            common_terms = gcd(common_terms,amplitude)
            if options:
                work.charge('cdf_binding_add')
                checked_sum += amplitude
            else:
                checked_sum = amplitude
            options.append((candidate,successor,slot,amplitude,following))
        current = vectors[i][state]
        if not options or checked_sum != current:
            raise ValueError('SCALED_CDF_NUMERATOR_BINDING')
        work.charge('cdf_scale_gcd')
        common = gcd(scales[i],common_terms)
        work.charge('cdf_raw_quotients',2)
        denominator = scales[i] // common
        raw_total = current // common
        # The preceding sampler checks its common denominator and raw integer
        # total before its conditional cancellation. Both grow monotonically
        # over positive branches. This reproduces those original limits.
        cdf_limit = (min(wire.limit,bits[i]) if wire.limit == MAX_PACKED_RECEIPT_BITS
            else wire.limit)
        if max(denominator.bit_length(),raw_total.bit_length()) > cdf_limit:
            if not wire.diagnostic:
                raise ValueError('PATH_SAMPLING_MASS_BITS_LIMIT')
            return dict(root=root,path=tuple(path),trace=tuple(trace),path_mass=path_mass,
                total_cost=cost,draw_complete=False,cdf_stopper=dict(layer=i,
                    denominator_bits=denominator.bit_length(),raw_total_bits=raw_total.bit_length()))
        divisor = common_terms if raw_total > 1 << MAX_EDGE_BITS else common
        work.charge('cdf_total_quotient')
        upper = current // divisor
        draw_address = [ALGORITHM,address,schedule_hash,'edge',i,path]
        if attempt:
            draw_address.extend(('history_proposal', attempt))
        wide_work = lambda: work.charge('wide_draw_block')
        if wire.limit == MAX_PACKED_RECEIPT_BITS:
            draw = _mass_integer(draw_address,upper,work=wide_work,max_bits=cdf_limit)
        else:
            draw = _mass_integer(draw_address,upper,work=wide_work)
        cursor = draw
        for candidate, successor, slot, amplitude, following in options:
            work.charge('cdf_weight_quotient')
            width = amplitude // divisor
            if cursor < width:
                state_mass = _fraction(current,scales[i],work)
                completion = _fraction(following,scales[i+1],work)
                conditional = _fraction(amplitude,current,work)
                weight = layer.atoms[slot].weight
                wire.observe('conditional',i,state,conditional.numerator,conditional.denominator,work)
                trace.append(SamplingStep(candidate,weight,completion,state_mass,conditional,draw,upper))
                work.charge('path_weight')
                path_mass *= weight
                wire.observe('path_mass',i,state,path_mass.numerator,path_mass.denominator,work)
                cost += layer.atoms[slot].cost
                path.append(candidate)
                state = successor
                break
            work.charge('cdf_cursor_subtract')
            cursor -= width
        else:
            raise AssertionError('SCALED_PATH_CDF')
        if history is not None:
            work.charge('history_correction')
            if not history.accept(i, path, layer.atoms[slot].cost, attempt):
                return None
        work.emit('draw',candidate=path[-1])
    work.charge('path_probability')
    probability = path_mass / root
    wire.observe('probability',len(graph),state,probability.numerator,probability.denominator,work)
    return dict(root=root,path=tuple(path),trace=tuple(trace),path_mass=path_mass,
        total_cost=cost,draw_complete=True,probability=probability,cdf_stopper=None)


def evaluate_scaled(graph, terminal_flags, *, pool, law_schedule, address,
        graph_mass_operations, graph_arithmetic_bytes, progress=None, diagnostic=False,
        max_receipt_bits=MAX_MASS_BITS, history=None):
    """Use the supplied operation-local integer workspace and original CDF.

    Diagnostic mode records wide canonical values while continuing the exact
    recurrence. A CDF integer outside the original domain has no selected
    continuation. Other modes reject the same wire violation immediately.
    """
    if type(diagnostic) is not bool or type(law_schedule) is not tuple or len(law_schedule) != len(graph):
        raise ValueError('SCALED_SELECTION_BINDING')
    if (type(max_receipt_bits) is not int
            or max_receipt_bits not in (MAX_MASS_BITS,MAX_PACKED_RECEIPT_BITS)
            or diagnostic and max_receipt_bits != MAX_MASS_BITS):
        raise ValueError('SCALED_RECEIPT_LIMIT_BINDING')
    if any(law not in ('free','context_weighted') for law in law_schedule):
        raise ValueError('SCALED_LAYER_LAW')
    address = _address_snapshot(address)
    work = _Work(graph_mass_operations,progress)
    if type(graph_arithmetic_bytes) is not int or not 0 <= graph_arithmetic_bytes <= MAX_MASS_STORAGE_BYTES:
        raise ValueError('SCALED_GRAPH_ARITHMETIC_BINDING')
    sizes, scales, bits, q, degree, q_bytes = _prepare(graph,len(terminal_flags),work,graph_arithmetic_bytes)
    edges = sum(layer.size for layer in graph)
    wire = _Wire(diagnostic,max_receipt_bits)
    from .mass_spool import mass_spool_bounds
    attempts = 512 if history is not None else 1
    # Each rejected prefix starts again at the root. The suffix vectors
    # are immutable. Reserve these reads up front in the same bounded pool.
    extra = min(MAX_MASS_OPERATIONS, (attempts-1)*(1+len(graph)*(degree+1)))
    bounds = mass_spool_bounds(sizes,edges,bits,replay_reads=extra)
    if pool is None:
        from .mass_spool import use_mass_spool
        storage = use_mass_spool(write_bytes=2+bounds['maximum_payload_bytes'],
            read_bytes=bounds['maximum_read_bytes'], max_operations=1)
    else:
        storage = nullcontext(pool)
    with storage as workspace:
        ram, dot_bytes = _ram(workspace,sizes,scales,bits,degree,q_bytes,graph_arithmetic_bytes)
        width, extra_ram = _group_window(sizes, bits, ram) if edges >= _DOT_AT else (0, 0)
        ram += extra_ram
        if width:
            # Reuse the LRU reservation and only available space inside
            # the fixed arithmetic budget. No change to either work limit.
            dot_slack = min(24 << 20, MAX_MASS_STORAGE_BYTES - ram)
            dot_bytes += dot_slack
            ram += dot_slack
        # Preserve the exact LRU eviction schedule and its published logical
        # operation count. Frontiers can use only the space left after it.
        target = max(_column_bytes(n, b) for n, b in zip(sizes[:-1], bits[:-1], strict=True))
        column_bytes = min((MAX_MASS_STORAGE_BYTES - ram) // 2, target)
        ram += 2 * column_bytes
        work.emit('storage_preflight',storage_preflight=dict(
            adjacent_column_bytes=column_bytes,
            **bounds, arithmetic_ram_reserved_bytes=ram, max_scaled_bits=max(bits),
            max_common_denominator_bits=max(s.bit_length() for s in scales),
            max_receipt_bits=max_receipt_bits, edges=edges, state_rows=sum(sizes),
            layers=len(graph)))
        with workspace.open(sizes,edges,bits,**({'replay_reads':extra} if extra else {})) as tx:
            with tx.grouped_appends():
                vectors, stats = _build(graph,terminal_flags,tx,sizes,scales,bits,q,work,wire,width,dot_bytes,column_bytes)
            if stats['scanned_edges'] != edges:
                raise ValueError('SCALED_EDGE_COUNT')
            for attempt in range(attempts):
                result = _draw(graph,vectors,scales,bits,q,law_schedule,address,work,wire,
                               history, attempt)
                if result is not None:
                    if history is not None:
                        result['attempts'] = attempt + 1
                    break
            else:
                raise ValueError('PATH_SAMPLING_HISTORY_PROPOSAL_LIMIT')
    result.update(storage_revision=REVISION, mass_operations=work.total, work=dict(work.counts),
        arithmetic_ram_reserved_bytes=ram, max_scaled_bits=max(bits),
        max_common_denominator_bits=max(d.bit_length() for d in scales),
        root_numerator_bits=result['root'].numerator.bit_length(),
        root_denominator_bits=result['root'].denominator.bit_length(),
        max_receipt_bits=max_receipt_bits, wide_raw_states_checked=wire.suspect_states,
        peak_reduced_bits_observed=wire.peak,
        reduced_bit_comparisons=wire.comparisons, canonical_wire_first_violation=wire.first,
        wire_scope='canonical state masses and chosen CDF/trace; scaled integer representation checked separately',
        **stats)
    return result
