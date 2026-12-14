"""A bounded, shared-camera two-leaf book with explicit stack/cover surfaces.

The two printed leaves remain disjoint in projection. The historical policy
requires both leaves to be fully frontmost. An explicit partial policy adds
an attached opaque cover flap and shared depth/light queries; no printed leaf
is fitted, mirrored, or resized independently.
"""
from __future__ import annotations

import math
from dataclasses import replace
from statistics import median

from .sheet_camera import SheetCamera
from .sheet_surface import SheetSurface
from .sheet_map import SheetMap
from .sheet_construction import build_sheet_surface, book_edge_height

SCENE_MODEL = "shared_camera_adjacent_book_v1"
PARTIAL_SCENE_MODEL = "shared_camera_partial_book_v1"


def _rotation(yaw, pitch):
    y, p = math.radians(yaw), math.radians(pitch)
    cy, sy, cp, sp = math.cos(y), math.sin(y), math.cos(p), math.sin(p)
    return ((cy, 0., sy), (sp*sy, cp, -sp*cy), (-cp*sy, sp, cp*cy))


def _side(leaf, bottom_z, camera):
    # Top of the fore-edge is the actual last row of the printed surface.
    top = tuple(leaf.position_uv(u, 1.) for u in leaf.u_nodes)
    bottom = tuple((p[0], p[1], bottom_z) for p in top)
    projected_top = [camera.project(p) for p in top]
    projected_bottom = [camera.project(p) for p in bottom]
    thickness = [math.dist(a,b) for a,b in zip(projected_top,projected_bottom)]
    normal_thickness = []
    for i,(a,b) in enumerate(zip(projected_top,projected_bottom)):
        first,last = projected_top[max(0,i-1)],projected_top[min(len(top)-1,i+1)]
        dx,dy = last[0]-first[0],last[1]-first[1]
        normal_thickness.append(abs(dx*(b[1]-a[1])-dy*(b[0]-a[0]))/math.hypot(dx,dy))
    # Procedural stack texture v follows projected thickness normal to its u
    # edge, rather than inheriting printed page dimensions. The additional
    # norm term limits oblique shear to six pixels per procedural texel.
    source_height = max(2,math.ceil(max(median(normal_thickness),max(thickness)/6)))
    physical_height = sum(a[2]-b[2] for a,b in zip(top,bottom))/len(top)
    return SheetSurface(leaf.source_width, source_height, leaf.width_mm, physical_height,
        leaf.u_nodes, (0., 1.), top + bottom)


def _opaque_quad(vertices, camera):
    """Unprinted solid cover face; UV only indexes a constant material."""
    a,b,c,d = vertices
    p,q,r = (camera.project(v) for v in (a,b,c))
    if (q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0]) < 0:
        a,b,c,d = b,a,d,c  # Only this unprinted, two-sided solid face's chart.
    width = max(2,math.ceil(math.dist(camera.project(a),camera.project(b))/2))
    height = max(2,math.ceil(math.dist(camera.project(a),camera.project(c))/2))
    return SheetSurface(width,height,math.dist(a,b),math.dist(a,c),(0.,1.),(0.,1.),(a,b,c,d))


def _cover_flap(cover, leaf, policy, camera):
    """Raised cover panel and physical outer hinge, bound to the existing cover.

    The panel is a world rectangle above the chosen printed leaf, with its
    outer edge connected to the bottom cover by a second opaque quadrilateral.
    No image-space mask or source-music geometry participates in construction.
    """
    side = policy["side"]
    sign = 1 if side == "left" else -1
    outer = min(p[0] for p in leaf.vertices_mm) if side == "left" else max(p[0] for p in leaf.vertices_mm)
    edge = min(p[0] for p in cover.vertices_mm) if side == "left" else max(p[0] for p in cover.vertices_mm)
    x0,x1 = outer-2*sign,outer+policy["width_mm"]*sign
    z = max(p[2] for p in leaf.vertices_mm)+policy["clearance_mm"]
    lo,hi = min(p[1] for p in cover.vertices_mm),max(p[1] for p in cover.vertices_mm)
    flap = _opaque_quad(((x0,lo,z),(x1,lo,z),(x0,hi,z),(x1,hi,z)),camera)
    hinge = _opaque_quad(((edge,lo,-6.),(x0,lo,z),(edge,hi,-6.),(x0,hi,z)),camera)
    return [(6,"cover_flap",flap),(7,"cover_hinge",hinge)]


def _leaf_with_edge_lift(size, severity, seed, sheet, lift_mm, *, counters=None):
    """Resolve physical edge-height intent against the actual arclength mesh."""
    def construct(angle):
        if counters is not None:
            counters["book_full_mesh_builds"]=counters.get("book_full_mesh_builds",0)+1
        return build_sheet_surface("thick_book_leaf",*size,severity=severity,seed=seed,
            sheet={**sheet,"free_edge_angle_degrees":angle})
    def height(angle):
        if counters is not None:
            counters["book_scalar_section_evaluations"]=counters.get("book_scalar_section_evaluations",0)+1
        return book_edge_height(severity=severity,sheet={**sheet,"free_edge_angle_degrees":angle})
    if type(seed) is not int or not 0<=seed<2**63: raise ValueError("SHEET_SEED")
    if lift_mm == 0:
        return construct(0.)
    z0 = height(0.)
    if height(35.)-z0 < lift_mm:
        raise ValueError("BOOK_SCENE_FREE_EDGE_LIFT_DOMAIN")
    lo,hi = 0.,35.
    for _ in range(36):
        angle = (lo+hi)/2
        if height(angle)-z0 < lift_mm:
            lo = angle
        else:
            hi = angle
    return construct((lo+hi)/2)


def build_book_scene(plan, source_sizes, *, counters=None):
    """Return the stable portable wire form of a validated scene."""
    return build_compiled_book_scene(plan,source_sizes,counters=counters)[0]


def build_compiled_book_scene(plan, source_sizes, *, counters=None):
    """Return wire metadata and its already validated maps in surface order.

    Invocation-local callers can retain the exact constructed maps without
    serializing and parsing their own geometry. External metadata still needs
    independent model reconstruction and exact wire binding.
    """
    if len(source_sizes) != 2:
        raise ValueError("BOOK_SCENE_TWO_SOURCE_FRAMES")
    book, policy = plan["book"], plan["camera"]
    leaves = []
    for index, size in enumerate(source_sizes):
        height_mm = 210. * size[1] / size[0]
        leaf = _leaf_with_edge_lift(size,plan["severity"],(plan["seed"] + index) % (2**63),
            {"width_mm": 210., "height_mm": height_mm,
                "gutter_side": "right" if index == 0 else "left",
                "opening_angle_degrees": book["opening_angle_degrees"],
                "gutter_width_mm": book["gutter_width_mm"]},book["free_edge_lift_mm"],counters=counters)
        offset = (-1 if index == 0 else 1) * book["gutter_width_mm"] / 2
        stack = book["left_stack_mm" if index == 0 else "right_stack_mm"]
        leaves.append(leaf.rigidly_placed(translation=(offset, 0., stack)))
    points = [p for leaf in leaves for p in leaf.vertices_mm]
    minx, maxx = min(p[0] for p in points)-5, max(p[0] for p in points)+5
    miny, maxy = min(p[1] for p in points)-5, max(p[1] for p in points)+5
    cover = SheetSurface(512, 512, maxx-minx, maxy-miny, (0., 1.), (0., 1.),
        ((minx,miny,-6.),(maxx,miny,-6.),(minx,maxy,-6.),(maxx,maxy,-6.)))
    # Physical scale is the maximum clean pixel density: framing only adds
    # canvas, and cannot silently lower the selected clean resolution.
    ppm = max(size[0]/210. for size in source_sizes)
    camera = SheetCamera(rotation=_rotation(policy["yaw_degrees"], policy["pitch_degrees"]),
        origin_mm=(0.,0.,0.), distance_mm=policy["distance_mm"], pixels_per_mm=ppm,
        principal_point_px=(0.,0.))
    candidates = [(1,"left_leaf",leaves[0]),(2,"right_leaf",leaves[1]),(3,"cover",cover),
        (4,"left_page_stack",_side(leaves[0], -3.,camera)),(5,"right_page_stack",_side(leaves[1], -3.,camera))]
    capture_policy = plan.get("capture_policy")
    if capture_policy is not None and capture_policy["cover_occlusion"]["side"] != "none":
        occlusion = capture_policy["cover_occlusion"]
        candidates += _cover_flap(cover,leaves[0 if occlusion["side"] == "left" else 1],occlusion,camera)
    projected = [camera.project(p) for _,_,surface in candidates for p in surface.vertices_mm]
    lo = [min(p[k] for p in projected) for k in range(2)]
    hi = [max(p[k] for p in projected) for k in range(2)]
    pad = policy["padding_mm"] * ppm
    camera = replace(camera, principal_point_px=(pad-lo[0],pad-lo[1]),
        width=math.ceil(hi[0]-lo[0]+2*pad),height=math.ceil(hi[1]-lo[1]+2*pad))
    if camera.width*camera.height > 16_000_000:
        raise ValueError("BOOK_SCENE_OUTPUT_PIXEL_BOUND")
    surfaces, mappings = [], []
    for identity, role, surface in candidates:
        # A declared front-facing scene requires the fore-edges to face the
        # camera too; reject an unsuitable camera instead of flipping its UV.
        try:
            mapping = SheetMap(surface,camera)
        except ValueError as exc:
            raise ValueError("BOOK_SCENE_"+role+":"+str(exc)) from exc
        surfaces.append({"surface_id":identity,"role":role,"map":mapping.as_mapping()})
        mappings.append(mapping)
    left = [camera.project(p) for p in leaves[0].vertices_mm]
    right = [camera.project(p) for p in leaves[1].vertices_mm]
    gap = min(p[0] for p in right)-max(p[0] for p in left)
    if gap <= 1.:
        raise ValueError("BOOK_SCENE_LEAF_PROJECTION_SEPARATION")
    result = {"model":SCENE_MODEL,"camera":camera.as_mapping(),"surfaces":surfaces,
        "source_sizes":[list(s) for s in source_sizes],"raster_size":[camera.width,camera.height],
        "global_leaf_separation_px":gap,"leaf_visibility_contract":"two_disjoint_front_facing_amodal_leaves",
        "occlusion_policy":"nearest_positive_camera_depth_center_with_boundary_ignore",
        "stack_geometry":"actual_leaf_fore_edge_to_world_bottom_plane",
        "cast_shadow":"NOT_COMPUTED","visible_glyph_ink":"NOT_COMPUTED"}
    if capture_policy is not None:
        result.update(model=PARTIAL_SCENE_MODEL,capture_policy=capture_policy,
            leaf_visibility_contract="injective_amodal_leaves_with_depth_ordered_bounded_cover_occlusion",
            occlusion_policy="shared_frontmost_subpixel_quadrature_with_categorical_center_ids",
            cast_shadow="directional_world_triangle_visibility" if capture_policy["cast_shadow"] else "DISABLED_BY_REQUEST",
            cover_attachment="raised_opaque_cover_panel_with_outer_hinge_to_existing_cover")
    return result,tuple(mappings)


def scene_center_visibility(geometry,*,mappings=None):
    """Reconstruct categorical frontmost IDs/depth/UV, never filter them."""
    import numpy as np
    from .sheet_locations import sheet_raster_locations
    w,h = geometry["raster_size"]
    identity = np.zeros((h,w),dtype=np.uint8)
    depth = np.full((h,w),np.inf)
    uv = np.full((h,w,2),np.nan,dtype=np.float32)
    if mappings is None:
        mappings=tuple(SheetMap.from_mapping(row["map"]) for row in geometry["surfaces"])
    for row,mapping in zip(geometry["surfaces"],mappings,strict=True):
        if mapping.as_mapping()!=row["map"]:raise ValueError("SCENE_COMPILED_MAP_BINDING")
        sx,sy,z,triangle = sheet_raster_locations(mapping)
        selected = (triangle >= 0) & (z < depth)
        identity[selected] = row["surface_id"]
        depth[selected] = z[selected]
        if row["surface_id"] in (1,2):
            uv[...,0][selected] = sx[selected]/mapping.source_width
            uv[...,1][selected] = sy[selected]/mapping.source_height
        else:
            uv[selected] = np.nan
    boundary = np.zeros((h,w),dtype=bool)
    boundary[1:] |= identity[1:] != identity[:-1]
    boundary[:-1] |= identity[:-1] != identity[1:]
    boundary[:,1:] |= identity[:,1:] != identity[:,:-1]
    boundary[:,:-1] |= identity[:,:-1] != identity[:,1:]
    # Coverage here is categorical geometric occupancy. Fractional printed
    # leaf coverage is separately exported by the shared directional sampler.
    return identity, (identity != 0).astype(np.uint8)*255, boundary.astype(np.uint8)*255, depth, uv
