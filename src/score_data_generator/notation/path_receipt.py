"""Canonical wide integer fields in a selected instrumental sampling receipt."""
from .path_sampling import MAX_LAYERS, MAX_MASS_BITS, MAX_MASS_STORAGE_BYTES, MAX_PACKED_RECEIPT_BITS

ENCODING = 'uint30le-v1'
_MASK = (1 << 30) - 1
_MAX_LIMBS = (MAX_PACKED_RECEIPT_BITS + 29) // 30


def exact_wire_equal(actual, expected):
    """Compare against the independently generated canonical JSON types."""
    if type(actual) is not type(expected):
        return False
    if type(expected) is dict:
        return actual.keys() == expected.keys() and all(exact_wire_equal(actual[k], v) for k, v in expected.items())
    if type(expected) is list:
        return len(actual) == len(expected) and all(exact_wire_equal(a, b) for a, b in zip(actual, expected))
    return actual == expected


def convert(value, *, encode):
    """Typed rational validation follows this scalar conversion in core.wire."""
    if type(value) is not dict or type(value.get('trace')) is not list or len(value['trace']) > MAX_LAYERS:
        raise ValueError('PATH_RECEIPT_SHAPE')
    tagged = 'integer_encoding' in value
    if tagged and (encode or value['integer_encoding'] != ENCODING):
        raise ValueError('PATH_RECEIPT_ENCODING')
    # Covers actual uint30 objects, lists, a second JSON container, decimal
    # tokens, and grouped byte-pack working storage at 128 bytes per limb.
    # Reject before constructing an unbounded expanded trace.
    remaining = (MAX_MASS_STORAGE_BYTES - 65536 - 4096 * (len(value['trace']) + 1)) // 128
    wide = False

    def integer(part):
        nonlocal wide, remaining
        if type(part) is int:
            if part < 0:
                raise ValueError('PATH_RECEIPT_UNSIGNED')
            bits = part.bit_length()
            if bits <= MAX_MASS_BITS:
                return part
            if not encode or bits > MAX_PACKED_RECEIPT_BITS:
                raise ValueError('PATH_RECEIPT_SCALAR_BOUND_OR_ENCODING')
            size = (bits + 29) // 30
            if size > remaining:
                raise ValueError('PATH_RECEIPT_TOTAL_LIMB_BOUND')
            remaining -= size
            wide = True
            raw = part.to_bytes((bits + 7) // 8, 'little')
            limbs = []
            for offset in range(0, len(raw), 15):
                block = int.from_bytes(raw[offset:offset + 15], 'little')
                for _ in range(min(4, size - len(limbs))):
                    limbs.append(block & _MASK)
                    block >>= 30
            return {'u30le': limbs}
        if encode or not tagged or type(part) is not dict or set(part) != {'u30le'}:
            raise ValueError('PATH_RECEIPT_SCALAR_SHAPE')
        limbs = part['u30le']
        if (type(limbs) is not list or not 1 <= len(limbs) <= min(_MAX_LIMBS, remaining)
                or any(type(i) is not int or not 0 <= i <= _MASK for i in limbs) or not limbs[-1]):
            raise ValueError('PATH_RECEIPT_LIMBS')
        bits = (len(limbs) - 1) * 30 + limbs[-1].bit_length()
        if not MAX_MASS_BITS < bits <= MAX_PACKED_RECEIPT_BITS:
            raise ValueError('PATH_RECEIPT_NONCANONICAL_LIMB_WIDTH')
        remaining -= len(limbs)
        wide = True
        raw = bytearray()
        for start in range(0, len(limbs), 4):
            block = sum(i << (30 * j) for j, i in enumerate(limbs[start:start + 4]))
            raw.extend(block.to_bytes(15, 'little'))
        return int.from_bytes(raw, 'little')

    def fields(row, fractions, integers=()):
        if type(row) is not dict:
            raise ValueError('PATH_RECEIPT_ROW')
        result = dict(row)
        for key in fractions:
            part = row.get(key)
            if type(part) is not dict or set(part) != {'numerator', 'denominator'}:
                raise ValueError('PATH_RECEIPT_RATIONAL_SHAPE')
            result[key] = {k: integer(part[k]) for k in ('numerator', 'denominator')}
        for key in integers:
            result[key] = integer(row.get(key))
        return result

    out = fields(value, ('total_mass', 'probability', 'path_mass'))
    out['trace'] = [fields(step, ('completion_mass', 'state_mass', 'probability'),
        ('draw', 'integer_mass')) for step in value['trace']]
    if not encode and tagged and not wide:
        raise ValueError('PATH_RECEIPT_NONCANONICAL_ENCODING')
    out.pop('integer_encoding', None)
    if encode and wide:
        out['integer_encoding'] = ENCODING
    return out
