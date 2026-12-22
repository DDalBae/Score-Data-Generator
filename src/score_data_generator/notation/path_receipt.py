"""Canonical wide integer fields in a selected instrumental sampling receipt."""
import re

from .path_sampling import MAX_LAYERS, MAX_MASS_BITS, MAX_MASS_STORAGE_BYTES, MAX_PACKED_RECEIPT_BITS

ENCODING = 'uint30le-v1'
COMPACT_ENCODING = 'uint-hex-v1'
_MASK = (1 << 30) - 1
_MAX_LIMBS = (MAX_PACKED_RECEIPT_BITS + 29) // 30
_ROOT_RATIONALS = ('total_mass', 'probability', 'path_mass')
_STEP_RATIONALS = ('completion_mass', 'state_mass', 'probability')
_STEP_INTEGERS = ('draw', 'integer_mass')


def _limbs_required(value):
    """Count before allocating any Python lists of limbs."""
    def limbs(number):
        bits = number.bit_length() if type(number) is int else 0
        return (bits + 29) // 30 if bits > MAX_MASS_BITS else 0

    def rational_limbs(row, keys):
        if type(row) is not dict:
            raise ValueError('PATH_RECEIPT_ROW')
        size = 0
        for key in keys:
            item = row.get(key)
            if type(item) is not dict:
                raise ValueError('PATH_RECEIPT_RATIONAL_SHAPE')
            size += limbs(item.get('numerator')) + limbs(item.get('denominator'))
        return size

    size = rational_limbs(value, _ROOT_RATIONALS)
    for step in value['trace']:
        size += rational_limbs(step, _STEP_RATIONALS)
        size += sum(limbs(step.get(key)) for key in _STEP_INTEGERS)
    return size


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
    if tagged and (encode or value['integer_encoding'] not in (ENCODING, COMPACT_ENCODING)):
        raise ValueError('PATH_RECEIPT_ENCODING')
    # Covers actual uint30 objects, lists, a second JSON container, decimal
    # tokens, and grouped byte-pack working storage at 128 bytes per limb.
    # Reject before constructing an unbounded expanded trace.
    allowance = MAX_MASS_STORAGE_BYTES - 65536 - 4096 * (len(value['trace']) + 1)
    limb_limit = allowance // 128
    remaining = limb_limit
    compact = (_limbs_required(value) > limb_limit if encode
               else value.get('integer_encoding') == COMPACT_ENCODING)
    wide = False

    def charge_compact(bits):
        nonlocal remaining, allowance
        # Two ASCII hex digits per input byte. Reserve four copies (string,
        # JSON tokens, joined text and encoded bytes), two bigint payloads
        # and conversion scratch, in addition to fixed per-row overhead.
        allowance -= 16 * ((bits + 7) // 8)
        if allowance < 0:
            raise ValueError('PATH_RECEIPT_TOTAL_LIMB_BOUND')
        remaining -= (bits + 29) // 30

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
            if compact:
                charge_compact(bits)
                wide = True
                return {'hex': format(part, 'x')}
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
        if compact and not encode:
            text = part.get('hex') if type(part) is dict and len(part) == 1 else None
            if (type(text) is not str or not 1 <= len(text) <= (MAX_PACKED_RECEIPT_BITS + 3) // 4
                    or text[0] == '0' or not re.fullmatch('[0-9a-f]+', text)):
                raise ValueError('PATH_RECEIPT_HEX')
            bits = 4 * (len(text) - 1) + int(text[0], 16).bit_length()
            if not MAX_MASS_BITS < bits <= MAX_PACKED_RECEIPT_BITS:
                raise ValueError('PATH_RECEIPT_NONCANONICAL_LIMB_WIDTH')
            charge_compact(bits)
            wide = True
            return int(text, 16)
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

    out = fields(value, _ROOT_RATIONALS)
    out['trace'] = [fields(step, _STEP_RATIONALS, _STEP_INTEGERS) for step in value['trace']]
    # A compact trace is canonical only when the same numbers cannot fit
    # as uint30 limbs. Reject alternate spellings of admitted receipts.
    if not encode and tagged and (not wide or compact and remaining >= 0):
        raise ValueError('PATH_RECEIPT_NONCANONICAL_ENCODING')
    out.pop('integer_encoding', None)
    if encode and wide:
        out['integer_encoding'] = COMPACT_ENCODING if compact else ENCODING
    return out
