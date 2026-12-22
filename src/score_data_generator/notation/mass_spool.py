"""Optional operation-local storage for exact, independently computed masses.

An admitted execution supplies a fresh directory and explicit byte budgets.
There is no API for opening a previous operation or consuming its results.
"""
from array import array
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import hmac
import os
from pathlib import Path
from secrets import token_hex
from shutil import disk_usage
from struct import Struct
from sys import getsizeof, int_info
from tempfile import gettempdir
from threading import get_ident

from ..filesystem.operation_lock import checked_regular, held_operation_lock, operation_lock
from ..filesystem.safety import PathSafetyError, directory, identity, validate_external_root


_POOL = ContextVar('exact_mass_spool', default=None)
_LENGTH = Struct('<H')
_POSITION = Struct('<II')
_TAG_BYTES = 32
_CACHE_SLOTS = 4096
_MAX_INTEGER_BITS = 65536
_REFERENCE_BYTES = Struct('P').size
_MAX_SPOOL_RAM = 64 * 1024**2
_SPAN_LENGTH_MASK = (1 << 16) - 1


def current_mass_spool():
    return _POOL.get()


def mass_spool_bounds(sizes, edges, bits_by_layer, *, replay_reads=0):
    """Return finite reservations before creating a workspace or opening files."""
    ram = _Pool.ram_bytes(sizes, bits_by_layer)
    _require(type(edges) is int and edges > 0, 'PATH_SAMPLING_SPOOL_OPERATION_SCOPE')
    record_bytes = tuple(_LENGTH.size + (bits+7)//8 + _TAG_BYTES for bits in bits_by_layer)
    writes = sum(n * size for n,size in zip(sizes,record_bytes,strict=True))
    _require(type(replay_reads) is int and 0 <= replay_reads <= 8388608,
             'PATH_SAMPLING_SPOOL_REPLAY_RESERVATION')
    lookups = 3 * edges + 2 * sum(sizes) + 3 * len(sizes) + 2 + replay_reads
    reads = lookups * max(record_bytes) + writes
    return dict(ram_bytes=ram, maximum_payload_bytes=writes, maximum_row_reads=lookups, maximum_read_bytes=reads,
        graph_lock_bytes=1)


def _require(value, message):
    if not value:
        raise PathSafetyError(message)


def _regular_identity(path, descriptor):
    actual = os.fstat(descriptor)
    named = checked_regular(path)
    _require(identity(actual) == identity(named) and actual.st_nlink == 1,
        'PATH_SAMPLING_SPOOL_FILE_IDENTITY')
    return identity(actual)


class _Pool:
    def __init__(self, root, root_id, writes, reads, operations, minimum_free_bytes, notify):
        self.root, self.root_id = root, root_id
        self.write_limit, self.read_limit, self.max_operations = writes, reads, operations
        self.notify = notify
        self.minimum_free_bytes = minimum_free_bytes
        self.written, self.read, self.calls = 1, 0, 0  # pool lock byte
        self.owner = (os.getpid(), get_ident())
        self.active = False

    @staticmethod
    def ram_bytes(sizes, bits_by_layer):
        _require(type(sizes) is tuple and type(bits_by_layer) is tuple
            and 1 <= len(sizes) == len(bits_by_layer) <= 1025
            and all(type(n) is int and 1 <= n <= 65536 for n in sizes)
            and all(type(n) is int and 1 <= n <= _MAX_INTEGER_BITS for n in bits_by_layer),
            'PATH_SAMPLING_SPOOL_VECTOR_BOUNDS')
        digits = (max(bits_by_layer) + int_info.bits_per_digit-1) // int_info.bits_per_digit
        integer = getsizeof(0) + digits * int_info.sizeof_digit
        cache_item = getsizeof((0, 0, None)) + 2 * getsizeof(2**32-1) + integer
        return (128 * 1024 + getsizeof([]) + _CACHE_SLOTS * _REFERENCE_BYTES + (_CACHE_SLOTS+1) * cache_item
            + 8 * integer + sum(1024 + getsizeof(array('Q')) + n * array('Q').itemsize for n in sizes))

    @contextmanager
    def open(self, sizes, edges, bits_by_layer, *, replay_reads=0):
        limits = mass_spool_bounds(sizes, edges, bits_by_layer, replay_reads=replay_reads)
        if limits['ram_bytes'] > _MAX_SPOOL_RAM:
            raise ValueError('PATH_SAMPLING_MASS_STORAGE_LIMIT')
        _require(_POOL.get() is self and self.owner == (os.getpid(),get_ident())
            and not self.active, 'PATH_SAMPLING_SPOOL_OPERATION_SCOPE')
        # A completion term reads at most once per edge. Deduplication reads
        # at most twice per output state. Each chosen CDF row is scanned twice,
        # then the chosen successor/current masses are read for the receipt.
        # Finally rehash all actual retained payload bytes through the held fd.
        write_max, read_max = limits['maximum_payload_bytes'], limits['maximum_read_bytes']
        _require(self.calls < self.max_operations and self.written + 1 + write_max <= self.write_limit
            and self.read + read_max <= self.read_limit, 'PATH_SAMPLING_SPOOL_RESERVATION_LIMIT')
        _require(directory(self.root, 'mass pool')[1] == self.root_id, 'PATH_SAMPLING_SPOOL_ROOT')
        held_operation_lock(self.root, 'run')
        _require(disk_usage(self.root).free >= write_max + 1 + self.minimum_free_bytes,
            'PATH_SAMPLING_SPOOL_AVAILABLE_BYTES')
        self.calls += 1
        folder = self.root / f'graph_{self.calls:04d}'
        folder.mkdir(mode=0o700)
        folder, folder_id = directory(folder, 'fresh mass graph')
        path = folder / 'values.bin'
        with operation_lock(path, 'run'):
            self.written += 1
            flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
            fd = os.open(path, flags, 0o600)
            with os.fdopen(fd, 'r+b', buffering=0) as stream:
                transaction = _Transaction(self, folder, folder_id, path, stream, sizes, bits_by_layer,
                    write_max, read_max, limits['maximum_row_reads'])
                self.active = True
                try:
                    yield transaction
                    transaction.verify()
                finally:
                    self.active = False
                    transaction.active = False
                    transaction.key = None
                    transaction.cache.clear()
                    transaction.vectors.clear()
                    try:
                        # Retain partial bytes even if an earlier operation failed.
                        os.fsync(stream.fileno())
                        transaction.check_identity()
                    finally:
                        retained = os.fstat(stream.fileno()).st_size
                        self.written += max(0, retained - transaction.end)
                        self.notify(dict(owner='mass_spool', event='closed', graph=self.calls,
                            actual_written_bytes=transaction.end, actual_retained_bytes=retained,
                            actual_read_bytes=transaction.read, actual_read_calls=transaction.read_calls,
                            actual_row_writes=transaction.row_writes,
                            actual_row_reads=transaction.row_reads, cache_hits=transaction.hits,
                            complete_file_verified=transaction.verified and transaction.end == retained,
                            append_stream_sha256=transaction.digest.hexdigest()))


@contextmanager
def use_mass_spool(root=None, *, write_bytes, read_bytes, max_operations, notify=None,
        minimum_free_bytes=0, protected_roots=()):
    """Provision a fresh, exclusively held pool under an authorized directory.

    root is an existing authorized parent, or None for the OS temporary
    directory. A randomized new child owns the operation and never reopens
    old evidence. The caller reserves task-wide bytes before entry; each graph
    admits its size-derived bound here. On scope exit descriptors and locks
    close. Created files are retained following success or rejection.
    """
    parent = Path(gettempdir()) if root is None else Path(root)
    _require(parent.is_absolute() and '..' not in parent.parts and (notify is None or callable(notify))
        and type(minimum_free_bytes) is int and minimum_free_bytes >= 0
        and _POOL.get() is None and all(type(n) is int and n > 0
            for n in (write_bytes, read_bytes, max_operations)), 'PATH_SAMPLING_SPOOL_CONFIGURATION')
    parent, parent_id = directory(parent, 'mass pool parent')
    root = validate_external_root(parent/('mass-'+token_hex(16)), tuple(Path(p) for p in protected_roots))
    _require(disk_usage(parent).free >= write_bytes + minimum_free_bytes,
        'PATH_SAMPLING_SPOOL_AVAILABLE_BYTES')
    _require(root.parent == parent and not root.exists() and not root.is_symlink()
        and not root.with_name(root.name + '.run.lock').exists(), 'PATH_SAMPLING_SPOOL_FRESH_ROOT')
    with operation_lock(root, 'run'):
        _require(directory(parent, 'mass pool parent')[1] == parent_id, 'PATH_SAMPLING_SPOOL_PARENT')
        root.mkdir(mode=0o700)
        root, root_id = directory(root, 'fresh mass pool')
        callback = notify if notify is not None else (lambda event: None)
        pool = _Pool(root, root_id, write_bytes, read_bytes, max_operations, minimum_free_bytes, callback)
        token = _POOL.set(pool)
        try:
            yield pool
        finally:
            _POOL.reset(token)
            _require(directory(root, 'mass pool')[1] == root_id, 'PATH_SAMPLING_SPOOL_ROOT')
            held_operation_lock(root, 'run')
            callback(dict(owner='mass_spool', event='pool_closed', graphs=pool.calls, root=str(root),
                actual_written_bytes=pool.written, actual_read_bytes=pool.read))
            _require(disk_usage(root).free >= minimum_free_bytes, 'PATH_SAMPLING_SPOOL_AVAILABLE_BYTES')


class _Transaction:
    def __init__(self, pool, folder, folder_id, path, stream, sizes, bits, write_limit, read_limit,
            row_read_limit):
        self.pool, self.folder, self.folder_id, self.path, self.stream = pool, folder, folder_id, path, stream
        self.file_id = _regular_identity(path, stream.fileno())
        self.sizes, self.bits, self.write_limit, self.read_limit = tuple(sizes), tuple(bits), write_limit, read_limit
        self.row_read_limit = row_read_limit
        self.end = self.read = self.row_writes = self.row_reads = self.hits = 0
        self.read_calls = 0
        self.vectors = {}
        self.cache = [None] * _CACHE_SLOTS
        self.key = os.urandom(32)
        self.digest = sha256()
        self.verified = False
        self.active = True
        self.check_identity()

    def check_identity(self):
        _require(directory(self.pool.root, 'mass pool')[1] == self.pool.root_id
            and directory(self.folder, 'mass graph')[1] == self.folder_id
            and _regular_identity(self.path, self.stream.fileno()) == self.file_id
            and os.fstat(self.stream.fileno()).st_size == self.end, 'PATH_SAMPLING_SPOOL_IDENTITY')
        held_operation_lock(self.path, 'run')

    def vector(self, layer):
        self.check_active()
        _require(type(layer) is int and 0 <= layer < len(self.sizes) and layer not in self.vectors,
            'PATH_SAMPLING_SPOOL_VECTOR')
        value = _Vector(self, layer, self.sizes[layer])
        self.vectors[layer] = value
        return value

    def _slot(self, layer, row):
        return (layer * 1000003 + row) % _CACHE_SLOTS

    def check_active(self):
        _require(self.active and self.pool.active and _POOL.get() is self.pool
            and self.pool.owner == (os.getpid(),get_ident()), 'PATH_SAMPLING_SPOOL_OPERATION_SCOPE')

    def _progress(self):
        self.check_identity()
        _require(disk_usage(self.folder).free >= self.pool.minimum_free_bytes,
            'PATH_SAMPLING_SPOOL_AVAILABLE_BYTES')
        self.pool.notify(dict(owner='mass_spool', event='progress',
            actual_written_bytes=self.end, actual_read_bytes=self.read,
            row_writes=self.row_writes, row_reads=self.row_reads, cache_hits=self.hits))

    def _read(self, size):
        _require(0 <= size <= self.read_limit-self.read
            and size <= self.pool.read_limit-self.pool.read, 'PATH_SAMPLING_SPOOL_READ_LIMIT')
        raw = self.stream.read(size)
        self.read_calls += 1
        self.read += len(raw)
        self.pool.read += len(raw)
        _require(len(raw) == size, 'PATH_SAMPLING_SPOOL_SHORT_READ')
        return raw

    def append(self, layer, row, value):
        self.check_active()
        _require(type(value) is int and value >= 0 and value.bit_length() <= self.bits[layer],
            'PATH_SAMPLING_SPOOL_INTEGER')
        n = (value.bit_length()+7)//8
        payload = _LENGTH.pack(n) + value.to_bytes(n,'little')
        tag = hmac.digest(self.key, _POSITION.pack(layer,row) + payload, 'sha256')
        record = payload + tag
        _require(len(record) <= self.write_limit-self.end
            and len(record) <= self.pool.write_limit-self.pool.written, 'PATH_SAMPLING_SPOOL_WRITE_LIMIT')
        start = self.end
        self.stream.seek(start)
        count = self.stream.write(record)
        if count is None:
            count = 0
        self.end += count
        self.pool.written += count
        self.digest.update(record[:count])
        _require(count == len(record), 'PATH_SAMPLING_SPOOL_SHORT_WRITE')
        self.row_writes += 1
        self.cache[self._slot(layer,row)] = (layer,row,value)
        if self.row_writes % 4096 == 0:
            self._progress()
        # At most 1025*65536 records of at most 8226 bytes fit below 2**48
        # offset bytes. The remaining 16 bits bind the exact record extent.
        return (start << 16) | count

    def get(self, layer, row, span):
        self.check_active()
        _require(self.row_reads < self.row_read_limit, 'PATH_SAMPLING_SPOOL_ROW_READ_LIMIT')
        self.row_reads += 1
        if self.row_reads % 4096 == 0:
            self._progress()
        slot = self._slot(layer,row)
        hit = self.cache[slot]
        if hit is not None and hit[0] == layer and hit[1] == row:
            self.hits += 1
            return hit[2]
        offset, size = span >> 16, span & _SPAN_LENGTH_MASK
        width = (self.bits[layer]+7)//8
        _require(_LENGTH.size + _TAG_BYTES <= size <= _LENGTH.size + width + _TAG_BYTES
            and offset + size <= self.end,
            'PATH_SAMPLING_SPOOL_RECORD_SIZE')
        self.stream.seek(offset)
        raw = self._read(size)
        n, = _LENGTH.unpack_from(raw)
        _require(_LENGTH.size + n + _TAG_BYTES == size, 'PATH_SAMPLING_SPOOL_RECORD_SIZE')
        expected = hmac.digest(self.key, _POSITION.pack(layer,row) + raw[:-_TAG_BYTES], 'sha256')
        _require(hmac.compare_digest(expected,raw[-_TAG_BYTES:]), 'PATH_SAMPLING_SPOOL_RECORD_DIGEST')
        value = int.from_bytes(raw[_LENGTH.size:-_TAG_BYTES],'little')
        _require(value.bit_length() <= self.bits[layer], 'PATH_SAMPLING_SPOOL_INTEGER')
        self.cache[slot] = (layer,row,value)
        return value

    def verify(self):
        _require(len(self.vectors) == len(self.sizes)
            and all(v.written == len(v.spans) for v in self.vectors.values()),
            'PATH_SAMPLING_SPOOL_INCOMPLETE')
        self.check_identity()
        os.fsync(self.stream.fileno())
        self.stream.seek(0)
        digest = sha256()
        remaining = self.end
        total = 0
        while remaining:
            size = min(65536, remaining)
            digest.update(self._read(size))
            remaining -= size
            total += size
            if total % (4*1024**2) == 0:
                self._progress()
        _require(digest.digest() == self.digest.digest(), 'PATH_SAMPLING_SPOOL_PAYLOAD_DIGEST')
        self.check_identity()
        self.verified = True


class _Vector:
    __slots__ = ('transaction', 'layer', 'spans', 'written')

    def __init__(self, transaction, layer, size):
        self.transaction, self.layer, self.written = transaction, layer, 0
        self.spans = array('Q', [0]) * size

    def __setitem__(self, row, value):
        _require(type(row) is int and row == self.written and row < len(self.spans),
            'PATH_SAMPLING_SPOOL_APPEND_ORDER')
        self.spans[row] = self.transaction.append(self.layer,row,value)
        self.written += 1

    def __getitem__(self, row):
        if type(row) is not int or not 0 <= row < self.written:
            raise IndexError(row)
        return self.transaction.get(self.layer,row,self.spans[row])
