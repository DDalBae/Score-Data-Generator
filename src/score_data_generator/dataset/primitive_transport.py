"""Independent primitive replay from packaged clean geometry and a checked map.

Only pure map queries are shared with generation. This reader never calls the
producer's geometry/truth warpers. Points have no interpolated segment; polygon
boundaries include their closing edge. Historical diagram callers retain their
previous optional-metadata contract, while new bend records require all fields.
"""
import math

from .contract import canonical_digest, require

PAPER_KINDS = frozenset({"paper_uv_spline_capture_v1", "paper_uv_projected_spline_capture_v2",
                         "paper_uv_deep_residual_spline_v1"})
PAGE_KINDS = frozenset({"world_triangle_sheet_perspective_v1", "world_triangle_sheet_radial_camera_v1"})


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _points(value, message):
    require(type(value) in (list, tuple) and 1 <= len(value) <= 32768
        and all(type(p) in (list, tuple) and len(p) == 2 and all(_finite(v) for v in p)
                for p in value), message)
    return value


def _box(value, message):
    require(type(value) in (list, tuple) and len(value) == 4 and all(_finite(v) for v in value)
        and value[0] <= value[2] and value[1] <= value[3], message)
    return value


def clean_linear_geometry(geometry, *, prefix="CAPTURE_PRIMITIVE", conservative_bbox=False):
    """Validate actual linear points and their stroke-expanded clean envelope."""
    require(type(geometry) is dict and geometry.get("frame") == "CLEAN_PX"
        and geometry.get("kind") in {"point", "polyline", "polygon"}, prefix+"_CLEAN_KIND_FRAME")
    points = _points(geometry.get("points"), prefix+"_CLEAN_POINTS")
    kind = geometry["kind"]
    require(len(points) == 1 if kind == "point" else len(points) >= (3 if kind == "polygon" else 2),
            prefix+"_CLEAN_CARDINALITY")
    if kind == "polygon":
        require(len({tuple(p) for p in points}) >= 3, prefix+"_CLEAN_POLYGON")
    stroke = geometry.get("stroke_width_upper_bound_px", geometry.get("stroke_width_px", 0))
    join = geometry.get("stroke_join_cap_extent_factor", 1)
    approximation = geometry.get("approximation", {})
    require(type(approximation) is dict, prefix+"_CLEAN_PAINT_BOUND")
    error = approximation.get("max_error_px", 0)
    require(_finite(stroke) and stroke >= 0 and _finite(join) and join >= 1
        and _finite(error) and error >= 0, prefix+"_CLEAN_PAINT_BOUND")
    box = _box(geometry.get("bbox_xyxy"), prefix+"_CLEAN_BBOX")
    margin = stroke*join/2 + error
    expected = [min(p[0] for p in points)-margin, min(p[1] for p in points)-margin,
                max(p[0] for p in points)+margin, max(p[1] for p in points)+margin]
    if conservative_bbox:
        # Actual native SVG source boxes may conservatively include paint
        # beyond the sampled centerline/stroke calculation.  The compact
        # reader separately binds those boxes to final-SVG shape inventory.
        require(box[0] <= expected[0]+1e-6 and box[1] <= expected[1]+1e-6
            and box[2] >= expected[2]-1e-6 and box[3] >= expected[3]-1e-6,
            prefix+"_CLEAN_BBOX")
    else:
        require(all(abs(a-b) <= 1e-6 for a,b in zip(box,expected)), prefix+"_CLEAN_BBOX")


class PrimitiveTransport:
    """One sample's map, never persisted or keyed by an unbound PASS flag."""
    def __init__(self, mapping, *, page_map=None, legacy_paper=False,
                 conservative_clean_bbox=False):
        self.mapping, self.legacy = mapping, legacy_paper
        self.conservative_clean_bbox = conservative_clean_bbox
        self.page_map = None
        kind = mapping.get("kind")
        if kind in PAGE_KINDS:
            from score_data_generator.geometry.page_map import page_map_from_mapping
            self.page_map = page_map if page_map is not None else page_map_from_mapping(mapping)
            require(canonical_digest(self.page_map.as_mapping()) == canonical_digest(mapping),
                    "CAPTURE_PRIMITIVE_MAP_BINDING")
            self.scale = self.page_map.scale_bound
            self.curvature = None
            self.width, self.height = self.page_map.width, self.page_map.height
        else:
            require(kind in PAPER_KINDS or legacy_paper and kind is None, "CAPTURE_PRIMITIVE_MAP_KIND")
            self.scale, self.curvature = mapping["scale_upper_bound"], mapping["curvature_upper_bound"]
            self.width = mapping.get("width", mapping["surface"]["width"])
            self.height = mapping.get("height", mapping["surface"]["height"])
            require(_finite(self.curvature) and self.curvature >= 0, "CAPTURE_PRIMITIVE_MAP_CURVATURE")
        require(_finite(self.scale) and self.scale > 0, "CAPTURE_PRIMITIVE_MAP_SCALE")

    def validate(self, clean, captured, *, prefix="CAPTURE_PRIMITIVE"):
        def check(condition, suffix):
            require(condition, prefix+suffix)
        check(type(clean) is dict and type(captured) is dict and clean.get("frame") == "CLEAN_PX"
              and captured.get("frame") == "DEGRADED_PX", "_FRAME")
        kind = clean.get("kind")
        envelope = kind == "conservative_envelope"
        check(kind in {"point", "polyline", "polygon", "conservative_envelope"}
              and captured.get("kind") == kind, "_CLEAN_PRIMITIVE")
        if envelope:
            x0,y0,x1,y1 = _box(clean.get("bbox_xyxy"), prefix+"_CLEAN_BBOX")
            vertices = [(x0,y0),(x1,y0),(x1,y1),(x0,y1),(x0,y0)]
        else:
            clean_linear_geometry(clean, prefix=prefix,
                conservative_bbox=self.conservative_clean_bbox)
            vertices = list(clean["points"])
            if kind == "polygon" and vertices[0] != vertices[-1]:
                vertices.append(vertices[0])
        check("contours" not in clean and "contours" not in captured, "_CONTOUR_COUNT")
        approximation = captured.get("approximation")
        check(type(approximation) is dict, "_SAMPLING")
        step_key = "requested_max_step_px" if self.page_map is not None else "max_clean_segment_px"
        maximum = approximation.get(step_key)
        if not self.legacy:
            check(set(approximation) == {"method", "max_error_px", "max_clean_segment_px", "global_curvature_bound"}
                  | ({"requested_max_step_px"} if self.page_map is not None else set()), "_SAMPLING_FIELDS")
        actual_curvature = approximation.get("global_curvature_bound")
        check(_finite(maximum) and 0 < maximum <= 4
              and (actual_curvature is None if self.curvature is None else
                   _finite(actual_curvature) and actual_curvature == self.curvature), "_SAMPLING")
        if self.page_map is not None:
            check(approximation.get("method") == self.page_map.transport_method
                  and approximation.get("max_clean_segment_px") is None, "_SAMPLING")
            source_points = vertices if kind == "point" else self.page_map.sample_source_polyline(vertices, max_step=maximum)
            expected = [self.page_map.forward(*p) for p in source_points]
            remainder = 0 if kind == "point" else self.page_map.transport_error_bound(maximum)
        else:
            from .paper_capture import paper_forward
            check(approximation.get("method") == "spline_control_second_difference_global_remainder_bound", "_SAMPLING")
            step = min(maximum, math.sqrt(.4/self.curvature)) if self.curvature else maximum
            source_points = [vertices[0]]
            for a,b in zip(vertices,vertices[1:]):
                count = max(1, math.ceil(math.dist(a,b)/step))
                check(len(source_points)+count <= 32768, "_POINT_BUDGET")
                source_points.extend([a[0]+(b[0]-a[0])*i/count, a[1]+(b[1]-a[1])*i/count]
                                     for i in range(1,count+1))
            expected = [paper_forward(self.mapping,*p) for p in source_points]
            remainder = 0 if kind == "point" else self.curvature*maximum**2/8
        observed = _points(captured.get("points"), prefix+"_FORWARD_POINTS")
        check(len(observed) == len(expected)
              and all(math.dist(a,b) <= 1e-6 for a,b in zip(expected,observed)), "_FORWARD_POINTS")
        error = clean.get("approximation", {}).get("max_error_px", 0)*self.scale + remainder
        actual_error = approximation.get("max_error_px")
        check(_finite(actual_error) and abs(actual_error-error) <= 1e-9, "_ERROR_BOUND")
        stroke = clean.get("stroke_width_upper_bound_px", clean.get("stroke_width_px", 0))
        join = clean.get("stroke_join_cap_extent_factor", 1)
        margin = error + (0 if envelope else stroke*join*self.scale/2)
        box = [min(p[0] for p in expected)-margin, min(p[1] for p in expected)-margin,
               max(p[0] for p in expected)+margin, max(p[1] for p in expected)+margin]
        actual_box = _box(captured.get("bbox_xyxy"), prefix+"_FORWARD_BBOX")
        check(all(abs(a-b) <= 1e-6 for a,b in zip(box,actual_box)), "_FORWARD_BBOX")
        outside = box[2] < 0 or box[3] < 0 or box[0] > self.width or box[1] > self.height
        clipped = box[0] < 0 or box[1] < 0 or box[2] > self.width or box[3] > self.height
        metadata = {"bbox_kind": "conservative_envelope", "sampling_mask_is_not_visible_ink": True,
                    "clipping": "OUTSIDE_PAGE" if outside else "CLIPPED" if clipped else "NONE"}
        if stroke:
            metadata.update(stroke_width_upper_bound_px=stroke*self.scale, stroke_width_bound_px=stroke*self.scale,
                            stroke_width_scope="forward_stroke_conservative_bound_not_constant_width")
            if "stroke_width_px" in clean:
                metadata["clean_stroke_width_px"] = clean["stroke_width_px"]
        if envelope:
            metadata["scope"] = "forward_sampled_bbox_boundary_not_silhouette"
        for key,value in metadata.items():
            check(self.legacy and key not in captured or captured.get(key) == value, "_PAINT_CLIPPING_METADATA")
        changed = {"points", "frame", "bbox_xyxy", "approximation", *metadata}
        if stroke:
            changed.add("stroke_width_px")
            check("stroke_width_px" not in captured, "_PAINT_CLIPPING_METADATA")
        check(all(captured.get(k) == v for k,v in clean.items() if k not in changed), "_SOURCE_METADATA")
        if not self.legacy:
            expected_keys = (set(clean) | set(metadata) | {"points", "frame", "bbox_xyxy", "approximation"})
            if stroke:
                expected_keys.discard("stroke_width_px")
            check(set(captured) == expected_keys, "_GEOMETRY_FIELDS")


def validate_object_transport(clean, captured, transport, *, prefix="CAPTURE_OBJECT"):
    """Replay a source-owned object collection; absence or duplicate IDs fail closed."""
    def indexed(graph):
        rows = graph["objects"]
        result = {row["visual_id"]: row for row in rows}
        require(len(result) == len(rows), prefix+"_DUPLICATE_OWNER")
        return result
    before, after = indexed(clean), indexed(captured)
    require(before.keys() == after.keys(), prefix+"_MEMBERSHIP")
    for identity, original in before.items():
        child = after[identity]
        require(all(child.get(k) == v for k, v in original.items()
            if k not in {"geometry", "visibility", "clean_visibility"}), prefix+"_OWNER")
        transport.validate(original["geometry"], child["geometry"], prefix=prefix)
    return len(before)


def validate_tie_transport(clean, captured, transport):
    """Replay each clean tie owner and its actual captured fragment geometry.

    Source/clean validation owns musical endpoints and local ink coverage. This
    check preserves that exact page's fragment membership, including legitimate
    empty rows, and independently transports its geometry through the checked
    map. Condensed aliases retain each source relation even for a shared glyph.
    """
    require(clean.get("coordinate_space") == "CLEAN_PX"
        and captured.get("coordinate_space") == "DEGRADED_PX"
        and all(clean.get(key) == captured.get(key)
            for key in ("score_id", "page_id", "page_no", "view_id")), "TIE_CAPTURE_PARENT")

    def indexed(graph):
        rows = [row for row in graph["relations"] if row["kind"] == "tie"]
        result = {row["relation_id"]: row for row in rows}
        require(len(result) == len(rows), "TIE_CAPTURE_DUPLICATE_OWNER")
        return result

    before, after = indexed(clean), indexed(captured)
    require(before.keys() == after.keys(), "TIE_CAPTURE_MEMBERSHIP")
    fragment_count = 0
    for identity, original in before.items():
        child = after[identity]
        require({key: value for key, value in original.items() if key != "fragments"}
            == {key: value for key, value in child.items() if key != "fragments"},
            "TIE_CAPTURE_SOURCE_OWNER")
        fragments, moved = original["fragments"], child["fragments"]
        require(type(fragments) is list and type(moved) is list, "TIE_CAPTURE_FRAGMENT_MEMBERSHIP")
        clean_ids = [fragment["fragment_id"] for fragment in fragments]
        child_ids = [fragment["fragment_id"] for fragment in moved]
        require(len(set(clean_ids)) == len(clean_ids) and len(set(child_ids)) == len(child_ids),
            "TIE_CAPTURE_DUPLICATE_FRAGMENT")
        require(clean_ids == child_ids, "TIE_CAPTURE_FRAGMENT_MEMBERSHIP")
        for fragment, captured_fragment in zip(fragments, moved, strict=True):
            if "visibility" in fragment:
                from .repeat_ownership import validate_captured_carrier_metadata
                validate_captured_carrier_metadata(fragment, captured_fragment, "TIE_CAPTURE_FRAGMENT_OWNER")
            else:
                require({key: value for key, value in fragment.items() if key != "geometry"}
                    == {key: value for key, value in captured_fragment.items() if key != "geometry"},
                    "TIE_CAPTURE_FRAGMENT_OWNER")
            transport.validate(fragment["geometry"], captured_fragment["geometry"],
                prefix="TIE_CAPTURE_FRAGMENT")
            fragment_count += 1
    return fragment_count
