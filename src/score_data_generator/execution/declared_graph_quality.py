"""Prepublication closure with the independent declared-notation reader joins.

Reuses the already checked actual page graphs; no SVG parse, raster or native
render occurs. Captured graphs are the exact immutable payloads whose content
was checked by the shared capture owner immediately before this join.
"""
from .quality_io import record


def validate_declared_graphs(stage, semantic, metadata, pages_by_font, source=None):
    from score_data_generator.dataset.graph import validate_graph_links
    from score_data_generator.dataset.views_graph import validate_source_projection
    from score_data_generator.dataset.tablature_graph import validate_tablature_sample
    if source is not None:
        validate_source_projection(source, semantic)
    for render in metadata["renders"]:
        font = render["font_id"]
        folder = stage / "fonts" / font
        document = record(folder / "document.json")
        engraving = record(folder / "engraving.json")
        pages = pages_by_font[font]
        order = [p["visual_truth"]["page_id"] for p in pages]
        for number, context in enumerate(pages, 1):
            visual, alignment, staff = context["visual_truth"], context["alignment"], context["staff_truth"]
            row = {"parent_id": semantic["score_id"], "split": semantic["split"], "page_id": visual["page_id"]}
            validate_graph_links(semantic, visual, alignment, document, row, order, _engraving=engraving)
            if "part_labels" in engraving.get("page_layout", {}):
                from score_data_generator.dataset.part_labels import validate_label_membership, single_line_staff_required
                unit_context = {"staff": staff} if single_line_staff_required(semantic) else {}
                validate_label_membership(semantic, engraving, visual, alignment, **unit_context)
            if "tablature" in semantic:
                targets = record(folder / f"page_{number:03d}.staff_targets" / "metadata.json")
                validate_tablature_sample(semantic, visual, alignment, staff, targets, None, engraving=engraving)
            for child in metadata["children"]:
                if (child["font_id"], child["page_no"]) != (font, number):
                    continue
                directory = stage / child["directory"]
                truth = record(directory / "truth.json")
                transform = record(directory / "transform.json")
                validate_graph_links(semantic, truth["visual_truth"], alignment, document, row, order,
                    _engraving=engraving)
                if "tablature" in semantic:
                    targets = record(directory / "staff_targets" / "metadata.json")
                    validate_tablature_sample(semantic, truth["visual_truth"], alignment,
                        truth["staff_truth"], targets, transform, engraving=engraving)
