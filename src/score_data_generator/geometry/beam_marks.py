"""Straight beam polygons and conservative point glyphs in the same frame."""
from .readability_paths import convex_overlap_area


def intersects(box, beam, *, padding=0.):
    """Use only the occupied part of a slope. No silhouette claim for a point."""
    if (beam.get('frame') != 'CLEAN_PX' or beam.get('kind') != 'polygon'
            or len(beam.get('points', ())) != 4):
        raise ValueError('PERCUSSION_BEAM_POLYGON_REQUIRED')
    points = beam['points']
    left, top, right, bottom = box
    pad = padding + beam.get('stroke_width_upper_bound_px', 0.) * beam.get('stroke_join_cap_extent_factor', 1.) / 2
    left -= pad
    right += pad
    top -= pad
    bottom += pad
    x0, y0, x1, y1 = beam['bbox_xyxy']
    if right <= x0 or left >= x1 or bottom <= y0 or top >= y1:
        return False
    corners = [(left, top), (right, top), (right, bottom), (left, bottom)]
    return convex_overlap_area(points, corners) > 1e-7
