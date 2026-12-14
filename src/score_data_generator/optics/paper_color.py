"""Lazy uniform reflectance fields and exact historical background selection."""
from .paper_material_policy import BASE_ROLES, normalize_base, normalize_background


def decode_color(color):
    import numpy as np
    encoded = np.asarray(color, dtype=np.float64) / 255.
    return np.where(encoded <= .04045, encoded / 12.92, ((encoded + .055) / 1.055) ** 2.4).astype(np.float32)


def source_fields(source_size, policy, paper_size_mm):
    import numpy as np
    from .paper_aging_policy import frame
    frame(source_size, paper_size_mm)
    selected = normalize_base(policy)
    loss = np.float32(selected['strength']) * (np.float32(1.) - decode_color(selected['color_srgb8']))
    return {name: np.full((source_size[1], source_size[0]), loss[channel], dtype=np.float32)
        for channel, name in enumerate(BASE_ROLES)}


def background_linear(policy=None):
    import numpy as np
    # Omission is the original linear constant, not an sRGB8 approximation.
    return np.asarray((.20, .19, .17), dtype=np.float32) if policy is None else decode_color(
        normalize_background(policy)['color_srgb8'])


def field_hashes(fields):
    from hashlib import sha256
    return {name: sha256(value.astype('<f4', copy=False).tobytes(order='C')).hexdigest()
        for name, value in fields.items()}
