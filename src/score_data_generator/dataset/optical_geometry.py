"""Operation-local certified geometry, bound to actual current map content.

Only request/map work is reusable. Child lineage, receipts, note centres and
arrays remain the caller's independent responsibility on every sample read.
"""
from copy import deepcopy

from score_data_generator.geometry.page_map import sampling_policy
from score_data_generator.optics.capture_policy import build_geometry
from .contract import canonical_digest, require


def validated_geometry(capture, *, session=None, source_binding=None):
    # Canonicalization validates the current nested values, including finite
    # numbers and NFC. A caller's digest or mutable object identity is no proof.
    map_digest = canonical_digest(capture["transform"])
    request = {key: capture[key] for key in ("preset", "severity", "seed", "sheet", "width", "height")}
    request["radial"] = capture.get("radial")
    key = ("optical_geometry_v1", canonical_digest(source_binding), canonical_digest(request), map_digest)
    cached = session._get(key) if session is not None else None
    if cached is None:
        transform = build_geometry(**request)
        require(canonical_digest(transform.as_mapping()) == map_digest, "OPTICAL_CAPTURE_ACTUAL_GEOMETRY")
        selected_sampling = sampling_policy(transform)
        context_key = canonical_digest({"map": capture["transform"], "sampling_policy": selected_sampling})
        cached = transform, map_digest, selected_sampling, context_key
        if session is None:
            return cached
        session._put(key, cached)
        session._count("optical_geometry_validation_computes")
    else:
        session._count("optical_geometry_validation_hits")
    # Frozen dataclasses still contain mutable cached certificates. Retain the
    # private certified object and return an independent graph, even on misses.
    return deepcopy(cached)
