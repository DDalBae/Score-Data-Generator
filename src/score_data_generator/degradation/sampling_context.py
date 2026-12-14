"""Invocation-local, exact-map sampling plans; no material or global cache."""
from dataclasses import dataclass
from hashlib import sha256
import io
from contextlib import nullcontext
from types import MappingProxyType
import sys

from score_data_generator.contracts import canonical_json_bytes


@dataclass(frozen=True)
class LevelSelection:
    sigma: float
    output: object
    i00: object
    right: object
    down: object
    tx: object
    ty: object
    regions: tuple = ()


@dataclass(frozen=True)
class DeepSamplingPlan:
    binding: str
    width: int
    height: int
    validity: object
    levels: tuple


def geometry_binding(transform, policy):
    return sha256(canonical_json_bytes({"map": transform.as_mapping(), "width": transform.width,
        "height": transform.height, "pixel_centers": "column+.5,row+.5", "filter": policy})).hexdigest()


def selected_filter_regions(i00, width, height, sigma):
    """Use bounded source tiles only when their full halos save source work."""
    import math
    import numpy as np
    if sigma < .02:
        return ()
    radius=min(8,max(1,math.ceil(3*sigma)))
    tile=128
    columns=(width+tile-1)//tile
    codes=((i00//width)//tile)*columns+(i00%width)//tile
    unique,counts=np.unique(codes,return_counts=True)
    bounds=[]
    area=0
    for code in unique:
        row,col=divmod(int(code),columns)
        x0,y0=col*tile,row*tile
        x1,y1=min(width,x0+tile+1),min(height,y0+tile+1)
        bounds.append((x0,y0,x1,y1))
        area+=(x1-x0+2*radius)*(y1-y0+2*radius)
    if area>=width*height*.65:
        return ()
    order=np.argsort(codes,kind="stable").astype(np.int32)
    order.flags.writeable=False
    edges=np.cumsum(counts)
    return tuple((*bound,order[start:end]) for bound,start,end in zip(bounds,np.r_[0,edges[:-1]],edges))


class CaptureSamplingContext:
    """One page's immutable RGB/coverage plus at most one exact geometric plan.

    Pigment, moisture and illumination values are deliberately not cached here.
    Replacing a plan releases the preceding geometry rather than growing a cache.
    """
    def __init__(self, *, metrics=None):
        self.metrics = metrics
        self._plan = self._source = self._reference = self._target = None
        self._source_sha = self._target_sha = None
        self._geometry_payloads = None

    def geometry_payloads(self, binding, build):
        """Own one exact page/map/lineage-bound set of serialized truth/targets.

        The caller binds all actual source, view, font, frame, target, document
        and lineage dependencies. Only immutable bytes are retained, at most
        32MiB including the mapping and keys. RGB/material belongs elsewhere.
        """
        if not isinstance(binding, str) or len(binding) != 64 or any(c not in "0123456789abcdef" for c in binding):
            raise ValueError("CAPTURE_GEOMETRY_PAYLOAD_BINDING")
        if self._geometry_payloads is not None and self._geometry_payloads[0] == binding:
            self.count("geometry_payload_reuses")
            return self._geometry_payloads[1]
        self._geometry_payloads = None
        values = build()
        if type(values) is not dict or not values or any(type(k) is not str or type(v) is not bytes for k, v in values.items()):
            raise ValueError("CAPTURE_GEOMETRY_PAYLOAD_BYTES")
        values = dict(values)
        result = MappingProxyType(values)
        entry = (binding, result)
        size = sys.getsizeof(entry) + sys.getsizeof(values) + sys.getsizeof(result) + sys.getsizeof(binding)
        size += sum(sys.getsizeof(k) + sys.getsizeof(v) for k, v in values.items())
        self.count("geometry_payload_builds")
        if size <= 32 * 1024 * 1024:
            self._geometry_payloads = entry
        else:
            self.count("geometry_payload_oversize_not_retained")
        return result

    def count(self, key, amount=1):
        if self.metrics is not None:
            self.metrics.count(key, amount)

    def measure(self, key):
        return self.metrics.measure(key) if self.metrics is not None else nullcontext()

    def source(self, image):
        import numpy as np
        from PIL import Image
        from .dried_pigment import srgb_to_linear
        # Public PIL callers remain supported without assuming object immutability.
        if not isinstance(image, bytes):
            self._geometry_payloads = None
            return image.convert("RGB"), None
        binding = sha256(image).hexdigest()
        if self._source_sha != binding:
            self._plan = self._target = None
            self._geometry_payloads = None
            self._target_sha = None
            with Image.open(io.BytesIO(image)) as opened:
                self._source = opened.convert("RGB")
            self._reference = srgb_to_linear(np.asarray(self._source)).astype(np.float32)
            self._reference.setflags(write=False)
            self._source_sha = binding
            self.count("clean_rgb_decodes")
        else:
            self.count("clean_rgb_reuses")
        return self._source, self._reference

    def targets(self, coverage, foreground):
        import numpy as np
        from PIL import Image
        binding = (sha256(coverage).hexdigest(), sha256(foreground).hexdigest())
        if self._target_sha != binding:
            arrays = []
            for data in (coverage, foreground):
                with Image.open(io.BytesIO(data)) as image:
                    array = np.asarray(image.convert("L"), dtype=np.float32) / 255
                array.setflags(write=False)
                arrays.append(array)
            self._target, self._target_sha = tuple(arrays), binding
            self.count("clean_support_decodes", 2)
        else:
            self.count("clean_support_reuses", 2)
        return self._target

    def deep_plan(self, transform):
        from .deep_raster import POLICY
        binding = geometry_binding(transform, POLICY)
        if self._plan is None or self._plan.binding != binding:
            self._plan = None
            with self.measure("inverse_sampling_plan"):
                self._plan = build_deep_plan(transform, binding, self)
            self.count("sampling_plan_builds")
        else:
            self.count("sampling_plan_reuses")
        return self._plan

    def sheet_plan(self, transform, *, reuse_locations=False):
        from .sheet_raster import SheetSamplingContext, SHEET_SAMPLING_POLICY
        from score_data_generator.geometry.page_map import sampling_policy
        binding = sha256(canonical_json_bytes({"map": transform.as_mapping(),
            "sampling_policy": sampling_policy(transform)})).hexdigest()
        if self._plan is None or self._plan.binding != binding:
            self._plan = None
            with self.measure("sheet_sampling_plan"):
                self._plan = SheetSamplingContext(transform,
                    counters=self.metrics.calls if self.metrics is not None else None)
            self.count("sampling_plan_builds")
        else:
            self.count("sampling_plan_reuses")
        if reuse_locations:
            from .sheet_location_cache import MAX_LOCATION_CACHE_BYTES
            budget=getattr(self,"sheet_location_cache_budget",0)
            self._plan.enable_location_cache(min(MAX_LOCATION_CACHE_BYTES,budget))
        return self._plan


def build_deep_plan(transform, binding, context):
    import math
    import numpy as np
    from .capture_spec import MAX_BATCH_ROWS
    from .deep_raster import local_minimum_scales
    w, h = transform.width, transform.height
    global_sigma = .35 * math.sqrt(max(0., transform.minimum_scale_bound**-2-1))
    levels = np.array([0., .20, .35, .50, .70, 1., max(1.40, global_sigma)])
    scales = local_minimum_scales(transform)
    sigmas = .35 * np.sqrt(np.maximum(0., scales**-2-1))
    cell_level = np.searchsorted(levels, sigmas, side="left").astype(np.uint8)
    source_x, source_y = np.empty((h, w)), np.empty((h, w))
    level_map = np.empty((h, w), dtype=np.uint8)
    validity = np.zeros((h, w), dtype=np.uint8)
    xs = np.arange(w, dtype=np.float64)[None, :] + .5
    mesh = transform.surface
    for row in range(0, h, MAX_BATCH_ROWS):
        end = min(h, row + MAX_BATCH_ROWS)
        ys = np.arange(row, end, dtype=np.float64)[:, None] + .5
        sx, sy = transform.inverse_arrays(xs, ys, counters=context.metrics.calls if context.metrics is not None else None)
        context.count("inverse_array_slabs")
        source_x[row:end], source_y[row:end] = sx, sy
        valid = (sx >= .5) & (sx <= w-.5) & (sy >= .5) & (sy <= h-.5)
        validity[row:end] = valid.astype(np.uint8) * 255
        i = np.clip(np.floor(sx/mesh.dx).astype(np.int32), 0, mesh.cols-1)
        j = np.clip(np.floor(sy/mesh.dy).astype(np.int32), 0, mesh.rows-1)
        level_map[row:end] = cell_level[j, i]
    selections = []
    for level in np.unique(level_map):
        selected = np.flatnonzero(((level_map == level) & (validity == 255)).ravel()).astype(np.int32)
        if not len(selected):
            continue
        xx = np.clip(source_x.ravel()[selected]-.5, 0, w-1)
        yy = np.clip(source_y.ravel()[selected]-.5, 0, h-1)
        x0, y0 = np.floor(xx).astype(np.int32), np.floor(yy).astype(np.int32)
        arrays = (selected, y0*w+x0, x0 < w-1, y0 < h-1, xx-x0, yy-y0)
        for array in arrays:
            array.setflags(write=False)
        sigma=float(levels[level])
        regions=selected_filter_regions(arrays[1],w,h,sigma)
        selections.append(LevelSelection(sigma, *arrays,regions))
    validity.setflags(write=False)
    return DeepSamplingPlan(binding, w, h, validity, tuple(selections))
