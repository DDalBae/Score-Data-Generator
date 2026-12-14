"""Shared typed visual geometry kinds; historical values are unchanged."""
GEOMETRY_KINDS = frozenset({
    "point", "keypoint", "polyline", "centerline", "path_outline", "polygon",
    "multipolygon", "conservative_envelope", "tight_bbox", "NOT_COMPUTED",
})
