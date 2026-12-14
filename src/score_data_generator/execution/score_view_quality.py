"""Exact projection membership wraps the shared candidate validation owner."""
from score_data_generator.contracts import canonical_sha256
from .quality_io import require, same
from .store import content_inventory


def validate_view_bundle(stage, metadata, parent, request, plan, runtime_identity,
                         contexts, verify_existing, resource_root, text_outliner, resource_reader, validate):
    entries = metadata.get("score_views")
    require(type(entries) is list, "SCORE_VIEW_MANIFEST_REQUIRED")
    specs = parent.get("score_views", [])
    same([entry["view_id"] for entry in entries], [spec["view_id"] for spec in specs], "REQUIRED_SCORE_VIEW_MEMBERSHIP")
    additional, checked_pages, checked_notes, checked_children = [], 0, 0, 0
    for entry, spec in zip(entries, specs, strict=True):
        folder = "views/" + spec["view_id"]
        require(set(entry) == {"view_id", "directory", "semantic", "part_order", "metadata"}
            and entry["directory"] == folder and entry["semantic"] == folder + "/semantic.json", "VIEW_MANIFEST_FIELDS")
        view_context = contexts["score_view_contexts"][spec["view_id"]] if contexts is not None else None
        item = entry["metadata"]
        quality = validate(stage / folder, item, parent, request, plan, runtime_identity,
            view_context, verify_existing, resource_root, text_outliner, resource_reader, view_spec=spec)
        from .quality_io import record
        semantic = record(stage / entry["semantic"])
        same(entry["part_order"], [p["part_id"] for p in semantic["parts"]], "VIEW_PART_ORDER_BINDING")
        if verify_existing:
            from .factory_verification import _verify_prepublication_quality
            _verify_prepublication_quality(item["quality"], quality)
        else:
            item["quality"] = quality
        additional.extend(folder + "/" + row["path"] for row in content_inventory(stage / folder))
        checked_pages += quality["checked_pages"]
        checked_notes += quality["checked_noteheads"]
        checked_children += quality["checked_children"]
    quality = validate(stage, metadata, parent, request, plan, runtime_identity, contexts,
        verify_existing, resource_root, text_outliner, resource_reader, additional_paths=additional)
    quality.update(validated_score_views_sha256=canonical_sha256(entries),
        checked_score_views=1 + len(entries), checked_part_view_pages=checked_pages,
        checked_part_view_noteheads=checked_notes, checked_part_view_children=checked_children)
    return quality
