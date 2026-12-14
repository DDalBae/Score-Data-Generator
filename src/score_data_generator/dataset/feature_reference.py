"""Operation-bounded independent reference pixels, never producer authority.

Only immutable bytes and plain metadata enter the existing 64 MiB session.
Returned NumPy views are backed by immutable bytes; returned containers are new.
The actual clean payload is read/verified even on a hit, including custom readers.
"""
from score_data_generator.contracts import canonical_json_bytes
from .contract import digest, require


def _freeze(value):
    import numpy as np
    if isinstance(value, np.ndarray):
        return ("array", value.dtype.str, value.shape, value.tobytes())
    if isinstance(value, dict):
        return ("dict", tuple((key, _freeze(item)) for key, item in value.items()))
    if isinstance(value, (tuple, list)):
        return ("sequence", tuple(_freeze(item) for item in value))
    return ("scalar", value)


def _thaw(value):
    kind, *body = value
    if kind == "array":
        import numpy as np
        return np.frombuffer(body[2], dtype=body[0]).reshape(body[1])
    if kind == "dict":
        return {key: _thaw(item) for key, item in body[0]}
    if kind == "sequence":
        return [_thaw(item) for item in body[0]]
    return body[0]


def independent_reference(dataset, image_path, raster_size, transform, plan):
    from score_data_generator.optics.feature_anchors import target_windows
    return independent_sparse_reference(dataset, image_path, raster_size, transform, plan,
        target_windows(transform, plan))


def independent_sparse_reference(dataset, image_path, raster_size, transform, plan, windows):
    """Share verified immutable clean bytes and sampling; adapters bind their own plans."""
    from .sample import _array
    from score_data_generator.optics.feature_quality import prepare_sparse_reference
    from score_data_generator.geometry.page_map import sampling_policy
    payload = dataset.payload(image_path)
    require(type(payload) is bytes and digest(payload) == plan["clean_image_sha256"],
        "FEATURE_REFERENCE_ACTUAL_CLEAN_BYTES")
    key = ("independent_feature_reference_v1", digest(payload),
        digest(canonical_json_bytes({"map": transform.as_mapping(), "plan": plan,
            "sampling": sampling_policy(transform), "raster_size": raster_size,
            "windows": windows})))
    session = getattr(dataset, "session", None)
    stored = session._get(key) if session is not None else None
    if stored is None:
        rgb = _array(payload, "RGB", raster_size)
        reference = prepare_sparse_reference(rgb, transform, plan["anchors"], windows)
        stored = _freeze(reference)
        if session is not None:
            session._put(key, stored)
            session._count("feature_reference_computes")
    elif session is not None:
        session._count("feature_reference_hits")
    return _thaw(stored)
