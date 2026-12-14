"""Pure dispatch for supported single-page maps; scenes retain their own owner."""
from .sheet_map import SheetMap, SHEET_MAP_KIND

RADIAL_MAP_KIND = "world_triangle_sheet_radial_camera_v1"
SHEET_SAMPLING_POLICY = "triangle_projective_directional_pixel_quadrature_v1"
RADIAL_SAMPLING_POLICY = "composite_radial_directional_pixel_quadrature_v1"


def is_sheet_page_map(transform):
    return getattr(transform, "kind", None) in (SHEET_MAP_KIND, RADIAL_MAP_KIND)


def sampling_policy(transform):
    kind = getattr(transform, "kind", None)
    if kind == SHEET_MAP_KIND:
        return SHEET_SAMPLING_POLICY
    if kind == RADIAL_MAP_KIND:
        return RADIAL_SAMPLING_POLICY
    raise ValueError("PAGE_MAP_SAMPLING_KIND")


def page_map_from_mapping(value):
    if type(value) is not dict:
        raise ValueError("PAGE_MAP_WIRE")
    if value.get("kind") == SHEET_MAP_KIND:
        return SheetMap.from_mapping(value)
    if value.get("kind") == RADIAL_MAP_KIND:
        from .radial_map import RadialSheetMap
        return RadialSheetMap.from_mapping(value)
    raise ValueError("PAGE_MAP_KIND")


def projected_face_bounds(transform):
    """Conservative complete face bounds; radial faces are not flat triangles."""
    return transform.projected_triangle_bounds


def center_domain(transform):
    """Exact inverse-defined centre domain, independently queried in bounded tiles."""
    import numpy as np
    from .sheet_locations import sheet_locations_at
    result = np.zeros((transform.height, transform.width), dtype=bool)
    for row in range(0, transform.height, 128):
        for col in range(0, transform.width, 128):
            end, right = min(row + 128, transform.height), min(col + 128, transform.width)
            yy, xx = np.mgrid[row:end, col:right]
            result[row:end, col:right] = sheet_locations_at(transform, xx, yy, pixel_offset=(.5, .5))[3] >= 0
    return result
