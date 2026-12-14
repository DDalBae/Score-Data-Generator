"""Bounded little-endian numeric arrays with one lossless zlib stream.

Header inspection and raw decoding require only the standard library. This is
not a pickle/NPY/archive loader; callers bind a closed role, dtype and shape.
"""
from __future__ import annotations

import hashlib
import math
import re
import struct
import zlib

from .json_codec import canonical_json_bytes, parse_json_strict

MAGIC = b"OMRARR1\n"
SCHEMA = "omr_bounded_array_v1"
CODEC = "zlib-single-stream-le-c-v1"
MEDIA_TYPE = "application/vnd.omr.bounded-array-v1"
MAX_HEADER_BYTES = 4096
MAX_ARRAY_BYTES = 128 * 1024 * 1024
BLOCK_BYTES = 64 * 1024
DTYPES = {"u1": 1, "<u2": 2, "<f4": 4}


def _check(condition, code):
    if not condition:
        raise ValueError("BINARY_ARRAY_" + code)


def _bounds(max_encoded_bytes, max_decoded_bytes):
    _check(all(type(n) is int and 0 < n <= MAX_ARRAY_BYTES
        for n in (max_encoded_bytes, max_decoded_bytes)), "CALLER_BOUND")


def byte_length(dtype, shape, *, max_decoded_bytes=MAX_ARRAY_BYTES):
    _check(type(max_decoded_bytes) is int and 0 < max_decoded_bytes <= MAX_ARRAY_BYTES, "CALLER_BOUND")
    _check(type(dtype) is str and dtype in DTYPES, "DTYPE")
    _check(type(shape) in (list, tuple) and 1 <= len(shape) <= 3
        and all(type(n) is int and 1 <= n <= 16_384 for n in shape), "SHAPE")
    size = DTYPES[dtype]
    for n in shape:
        _check(size <= max_decoded_bytes // n, "DECODED_BOUND")
        size *= n
    return size


def inspect_payload(payload, *, expected_dtype=None, expected_shape=None,
                    max_encoded_bytes=MAX_ARRAY_BYTES, max_decoded_bytes=MAX_ARRAY_BYTES):
    """Bind the actual member bytes and closed header without image imports."""
    _bounds(max_encoded_bytes, max_decoded_bytes)
    _check(type(payload) is bytes and 12 < len(payload) <= max_encoded_bytes, "ENCODED_BOUND")
    _check(payload[:8] == MAGIC, "MAGIC")
    count = struct.unpack("<I", payload[8:12])[0]
    _check(0 < count <= MAX_HEADER_BYTES and 12 + count < len(payload), "HEADER_BOUND")
    raw_header = payload[12:12 + count]
    header = parse_json_strict(raw_header)
    _check(type(header) is dict and set(header) == {"schema_version", "codec", "dtype", "shape",
        "order", "uncompressed_size_bytes", "uncompressed_sha256"}, "HEADER_FIELDS")
    _check(header["schema_version"] == SCHEMA and header["codec"] == CODEC
        and header["order"] == "C" and raw_header == canonical_json_bytes(header), "HEADER_CANONICAL")
    size = byte_length(header["dtype"], header["shape"], max_decoded_bytes=max_decoded_bytes)
    _check(type(header["uncompressed_size_bytes"]) is int
        and header["uncompressed_size_bytes"] == size, "RAW_LENGTH")
    _check(type(header["uncompressed_sha256"]) is str
        and re.fullmatch("[a-f0-9]{64}", header["uncompressed_sha256"]) is not None, "RAW_DIGEST")
    _check(expected_dtype is None or header["dtype"] == expected_dtype, "ROLE_DTYPE")
    _check(expected_shape is None or header["shape"] == list(expected_shape), "ROLE_SHAPE")
    return header


def decode_payload(payload, *, expected_dtype=None, expected_shape=None,
                   max_encoded_bytes=MAX_ARRAY_BYTES, max_decoded_bytes=MAX_ARRAY_BYTES):
    """Decode with a finite output limit on every call; reject extra streams."""
    header = inspect_payload(payload, expected_dtype=expected_dtype, expected_shape=expected_shape,
        max_encoded_bytes=max_encoded_bytes, max_decoded_bytes=max_decoded_bytes)
    offset = 12 + struct.unpack("<I", payload[8:12])[0]
    expected = header["uncompressed_size_bytes"]
    decoder, output, checksum = zlib.decompressobj(), bytearray(), hashlib.sha256()
    try:
        while offset < len(payload):
            pending = payload[offset:offset + BLOCK_BYTES]
            offset += len(pending)
            while pending:
                chunk = decoder.decompress(pending, min(BLOCK_BYTES, expected - len(output) + 1))
                _check(len(output) + len(chunk) <= expected, "DECOMPRESSED_OVERFLOW")
                output.extend(chunk); checksum.update(chunk)
                if decoder.eof:
                    _check(not decoder.unused_data and not decoder.unconsumed_tail
                        and offset == len(payload), "TRAILING_OR_CONCATENATED_STREAM")
                    pending = b""
                else:
                    tail = decoder.unconsumed_tail
                    _check(bool(chunk) or len(tail) < len(pending), "DECOMPRESS_PROGRESS")
                    pending = tail
        # zlib flush(length) is not an output bound. Drain only through bounded
        # decompress calls, then require the actual stream's end marker.
        while not decoder.eof:
            chunk = decoder.decompress(b"", min(BLOCK_BYTES, expected - len(output) + 1))
            _check(len(output) + len(chunk) <= expected, "DECOMPRESSED_OVERFLOW")
            if not chunk:
                break
            output.extend(chunk); checksum.update(chunk)
    except zlib.error as error:
        raise ValueError("BINARY_ARRAY_ZLIB_STREAM") from error
    _check(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail, "INCOMPLETE_STREAM")
    _check(len(output) == expected, "DECOMPRESSED_LENGTH")
    _check(checksum.hexdigest() == header["uncompressed_sha256"], "DECOMPRESSED_DIGEST")
    return bytes(output), header


def encode_payload(raw, *, dtype, shape, max_encoded_bytes=MAX_ARRAY_BYTES,
                   max_decoded_bytes=MAX_ARRAY_BYTES):
    _bounds(max_encoded_bytes, max_decoded_bytes)
    size = byte_length(dtype, shape, max_decoded_bytes=max_decoded_bytes)
    _check(type(raw) is bytes and len(raw) == size, "RAW_INPUT_LENGTH")
    header = canonical_json_bytes({"schema_version": SCHEMA, "codec": CODEC,
        "dtype": dtype, "shape": list(shape), "order": "C", "uncompressed_size_bytes": size,
        "uncompressed_sha256": hashlib.sha256(raw).hexdigest()})
    _check(len(header) <= MAX_HEADER_BYTES, "HEADER_BOUND")
    output = bytearray(MAGIC + struct.pack("<I", len(header)) + header)
    compressor = zlib.compressobj(level=6, wbits=zlib.MAX_WBITS)
    for offset in range(0, len(raw), BLOCK_BYTES):
        output.extend(compressor.compress(raw[offset:offset + BLOCK_BYTES]))
        _check(len(output) <= max_encoded_bytes, "ENCODED_BOUND")
    output.extend(compressor.flush(zlib.Z_FINISH))
    _check(len(output) <= max_encoded_bytes, "ENCODED_BOUND")
    return bytes(output)


def encode_array(array, *, dtype=None):
    """Lazy NumPy boundary, with no object or implicit narrowing acceptance."""
    import numpy as np
    _check(type(array) is np.ndarray, "NUMPY_INPUT")
    chosen = dtype if dtype is not None else array.dtype.str
    if chosen == "|u1":
        chosen = "u1"
    _check(chosen in DTYPES and array.dtype == np.dtype(chosen), "NUMPY_DTYPE")
    return encode_payload(array.tobytes(order="C"), dtype=chosen, shape=array.shape)


def decode_array(payload, *, expected_dtype=None, expected_shape=None):
    raw, header = decode_payload(payload, expected_dtype=expected_dtype, expected_shape=expected_shape)
    import numpy as np
    result = np.frombuffer(raw, dtype=np.dtype(header["dtype"])).reshape(header["shape"])
    result.flags.writeable = False
    return result
