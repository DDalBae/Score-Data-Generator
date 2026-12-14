"""Independent admission of an exact accepted clean page."""
from dataclasses import dataclass
from contextlib import nullcontext
from score_data_generator.dataset.contract import MASK_ROLES, canonical_digest, digest, require, read_file


@dataclass(frozen=True)
class VerifiedCleanPage:
    row: dict
    sample: dict
    targets: object
    parent: dict
    resource_binding: dict
    page_meta: dict
    clean_png: bytes
    geometry_source: object = None


def load_verified_clean_page(source, dataset, row, *, metrics=None, geometry_reuse=False):
    sample, targets, parent, resource_binding, page_meta = input_page(source, dataset, row, metrics=metrics)
    geometry_source = None
    if geometry_reuse:
        from .geometry_inputs import GeometryInputs
        with metrics.measure("geometry_input_snapshot") if metrics is not None else nullcontext():
            geometry_source = GeometryInputs.from_inputs(sample["staff_truth"], sample["visual"], sample["document"], targets)
        if metrics is not None:
            metrics.count("geometry_input_snapshots" if geometry_source is not None else "geometry_input_oversize_fallbacks")
    return VerifiedCleanPage(row, sample, targets, parent, resource_binding, page_meta,
                             dataset.payload(row["roles"]["image"]), geometry_source)


def input_page(source, dataset, row, *, metrics=None):
    """Rebuild missing foreground from exact final SVG, never from thresholded RGB."""
    from score_data_generator.dataset.sample import load_sample
    from score_data_generator.rendering.svg_index import SvgIndex
    from score_data_generator.rendering.raster import rasterize_general
    from score_data_generator.supervision.staff_targets import clean_staff_targets
    dataset.cache.clear()
    with metrics.measure("clean_graph_and_array_readback") if metrics is not None else nullcontext():
        sample = load_sample(dataset, row, decode_images=True)
    image_path = row["roles"]["image"]
    source_root = source.file_roots[image_path]
    source_store = next(s for s in source.sources if s.root == source_root)
    parent = next(p for p in source_store.selected if p["score_id"] == row["parent_id"])
    base = "samples/" + row["parent_id"]
    record = source_store.result["outcomes"][row["parent_id"]]["metadata"]
    view_id = row.get("view_id", "full_score")
    if view_id != "full_score":
        view = next(v for v in record["score_views"] if v["view_id"] == view_id)
        base += "/" + view["directory"]
        record = view["metadata"]
    render = next(r for r in record["renders"] if r["font_id"] == row["font_id"])
    page = next(p for p in render["pages"] if p["page_no"] == row["page_no"])
    final_path = source_root / base / "fonts" / row["font_id"] / "render" / f'page_{row["page_no"]:03d}.svg'
    final = read_file(source_root, final_path.relative_to(source_root).as_posix())
    require(digest(final) == page["raster_evidence"]["final_svg_sha256"], "CAPTURE_INPUT_FINAL_SVG_CHANGED")
    with metrics.measure("clean_svg_raster_replay") if metrics is not None else nullcontext():
        actual_png, evidence = rasterize_general(final)
    require(actual_png == dataset.payload(image_path) and evidence == page["raster_evidence"],
        "CAPTURE_INPUT_RASTER_REPLAY")
    with metrics.measure("final_svg_index") if metrics is not None else nullcontext():
        index = SvgIndex(final, tuple(row["raster_size"]))
    with metrics.measure("isolated_support_raster") if metrics is not None else nullcontext():
        targets = clean_staff_targets(index, sample["staff_truth"])
    require(canonical_digest(targets.metadata) == canonical_digest(sample["staff_metadata"]), "CAPTURE_INPUT_STAFF_METADATA_REPLAY")
    for role in MASK_ROLES:
        require(getattr(targets, role + "_png") == dataset.payload(row["roles"][role]), "CAPTURE_INPUT_STAFF_ARRAY_REPLAY")
    projected_parent = {**parent, **({"score_view_id": view_id} if view_id != "full_score" else {})}
    return sample, targets, projected_parent, source_store.plan["resource_binding"], page

