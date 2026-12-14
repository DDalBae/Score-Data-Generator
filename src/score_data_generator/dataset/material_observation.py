"""Source-frame material coverage around actual clean staff-line curves.

These coarse bands are neither visible-ink masks nor recognition evidence.
They are computed during current package replay, never used for placement.
"""
from .contract import require


def source_staff_band(staff, source_size):
    """Actual clean staff-line centres plus or minus one local staff space."""
    import numpy as np

    width, height = source_size
    band = np.zeros((height, width), dtype=bool)
    require(staff.get('coordinate_space') == 'RASTER_PIXEL'
        and staff.get('frames', {}).get('raster_size') == source_size
        and staff.get('frames', {}).get('target_space') == 'RASTER_PIXEL',
        'MATERIAL_SOURCE_STAFF_FRAME')
    for surface in staff['surfaces']:
        spacing = np.asarray(surface['local_spacing_px'], dtype=np.float64)
        require(spacing.ndim == 2 and spacing.shape[1] == 2
            and np.isfinite(spacing).all() and np.all(spacing[:, 1] > 0)
            and np.all(np.diff(spacing[:, 0]) >= 0), 'MATERIAL_SOURCE_STAFF_SPACING')
        for line in surface['ordered_line_curves_px']:
            points = np.asarray(line, dtype=np.float64)
            require(points.ndim == 2 and points.shape[1] == 2 and len(points) >= 2
                and np.isfinite(points).all() and np.all(np.diff(points[:, 0]) > 0),
                'MATERIAL_SOURCE_STAFF_CURVE')
            x0 = max(0, int(np.ceil(points[0, 0] - .5)))
            x1 = min(width, int(np.floor(points[-1, 0] - .5)) + 1)
            if x1 <= x0:
                continue
            xs = np.arange(x0, x1, dtype=np.float64) + .5
            ys = np.interp(xs, points[:, 0], points[:, 1])
            spaces = np.interp(xs, spacing[:, 0], spacing[:, 1])
            y0 = max(0, int(np.ceil(np.min(ys - spaces) - .5)))
            y1 = min(height, int(np.floor(np.max(ys + spaces) - .5)) + 1)
            if y1 > y0:
                band[y0:y1, x0:x1] |= np.abs(
                    np.arange(y0, y1, dtype=np.float64)[:, None] + .5 - ys[None, :]
                ) <= spaces[None, :]
    return band


def source_staff_intersection(staff, source_size, fields, *, staff_band=None):
    import numpy as np

    band = source_staff_band(staff, source_size) if staff_band is None else staff_band
    require(band.shape == (source_size[1], source_size[0]) and band.dtype == np.bool_,
        'MATERIAL_SOURCE_STAFF_BAND_FRAME')
    support = fields.get('liquid_union_support')
    if support is None:
        positive = np.zeros_like(band)
    else:
        require(support.shape == band.shape, 'MATERIAL_SOURCE_SUPPORT_FRAME')
        positive = support > 1 / 255
    return {'coordinate_space': 'CLEAN_PX', 'raster_size': source_size,
        'method': 'pixel-centre distance to each clean staff-line curve <= interpolated local staff space',
        'support_threshold': 1 / 255, 'comparison': '>',
        'source_support_pixels': int(positive.sum()), 'source_staff_band_pixels': int(band.sum()),
        'source_staff_band_intersection_pixels': int((positive & band).sum()),
        'exact_visible_ink': 'NOT_COMPUTED', 'recognition': 'NOT_COMPUTED'}


class SourcePathStaffObserver:
    """Bounded tile aggregation of tube support excluding every origin/end pool."""

    def __init__(self, staff_band):
        import numpy as np

        require(isinstance(staff_band, np.ndarray) and staff_band.ndim == 2
            and staff_band.dtype == np.bool_, 'MATERIAL_SOURCE_STAFF_BAND_FRAME')
        self.band = staff_band
        self.start = self.stop = None
        self.origin = self.tube = self.end_pool = None
        self.path_pixels = self.intersection_pixels = 0
        self.field_tile_calls = self.instance_pixel_evaluations = 0

    def _flush(self):
        if self.start is None:
            return
        import numpy as np

        path = self.tube & ~(self.origin | self.end_pool)
        self.path_pixels += int(np.count_nonzero(path))
        self.intersection_pixels += int(np.count_nonzero(path & self.band[self.start:self.stop]))
        self.start = None
        self.origin = self.tube = self.end_pool = None

    def __call__(self, instance, row, start, stop, components):
        import numpy as np

        height, width = self.band.shape
        require(type(start) is int and type(stop) is int and 0 <= start < stop <= height
            and type(components) is dict and set(components) == {'origin', 'tube', 'end_pool'}
            and type(instance) is dict and instance.get('plan') is row,
            'MATERIAL_SOURCE_PATH_TILE')
        shape = (stop - start, width)
        require(all(isinstance(components[name], np.ndarray)
            and components[name].shape == shape for name in components),
            'MATERIAL_SOURCE_PATH_COMPONENT_FRAME')
        if self.start != start:
            require(self.stop is None or self.stop == start, 'MATERIAL_SOURCE_PATH_TILE_ORDER')
            self._flush()
            self.start, self.stop = start, stop
            self.origin = np.zeros(shape, dtype=bool)
            self.tube = np.zeros(shape, dtype=bool)
            self.end_pool = np.zeros(shape, dtype=bool)
        for name, target in (('origin', self.origin), ('tube', self.tube), ('end_pool', self.end_pool)):
            target |= components[name] > 1 / 255
        self.field_tile_calls += 1
        self.instance_pixel_evaluations += (stop - start) * width

    def result(self):
        require(self.stop is None or self.stop == self.band.shape[0],
            'MATERIAL_SOURCE_PATH_TILE_ORDER')
        self._flush()
        return {'coordinate_space': 'CLEAN_PX', 'raster_size': [self.band.shape[1], self.band.shape[0]],
            'method': 'source tube support excluding all origin and terminal end-pool support',
            'support_threshold': 1 / 255, 'comparison': '>',
            'source_path_only_pixels': self.path_pixels,
            'source_staff_band_pixels': int(self.band.sum()),
            'source_path_only_staff_band_intersection_pixels': self.intersection_pixels,
            'field_tile_calls': self.field_tile_calls,
            'instance_pixel_evaluations': self.instance_pixel_evaluations,
            'exact_visible_ink': 'NOT_COMPUTED', 'recognition': 'NOT_COMPUTED'}
