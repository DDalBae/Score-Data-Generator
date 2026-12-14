"""PNG role/frame headers available before optional pixel decoding."""
import struct

from .contract import require


def validate_png_header(payload, mode, size):
    require(payload[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" and len(payload) >= 33, "SCENE_PNG_HEADER")
    width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", payload[16:29])
    require(mode in {"RGB", "L"} and [width, height] == list(size) and depth == 8 and color == (2 if mode == "RGB" else 0)
        and (compression, filtering, interlace) == (0, 0, 0), "SCENE_PNG_HEADER_FRAME_OR_MODE")
