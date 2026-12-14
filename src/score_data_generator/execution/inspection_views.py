"""R8 view/source tables and stored page panels for the existing inspection."""
from score_data_generator.filesystem.records import read_json
from score_data_generator.filesystem.safety import require, safe_parts
from .inspection_breadth import atlas_candidates, atlas_card


def musical_source_table(visual, table):
    rows = []
    for harmony in visual.get("harmonies", ()):
        rows.append(("harmony", harmony["harmony_id"], harmony.get("displayed_text", ""),
            harmony["anchor"], harmony["duration"], ", ".join(f["source_svg_id"] for f in harmony["fragments"])))
    for token in visual.get("printed_tokens", ()):
        rows.append(("multiRest", token["token_id"], str(token["measure_count"]) + " measures",
            " → ".join(token["source_measure_ids"]), token["duration"],
            "source silence: " + ", ".join(token["source_event_ids"])))
    return ('<details><summary>Harmony time and printed multiRest source measures</summary>'
        + table(("Role", "Source/token ID", "Printed value", "Musical time / ordered source bars", "Total rational duration", "Actual/source ownership"), rows)
        + '</details>') if rows else ""


def projected_panels(sample, metadata, destination, pool, panel, link, text, table, geometry, number):
    from score_data_generator.notation.repeat_display import repeat_control_index
    from score_data_generator.notation.ensemble_display import is_view as ensemble_view
    from score_data_generator.notation.ossia import view_index as ossia_view
    sections = []
    for view in metadata.get("score_views", []):
        view_id = view["view_id"]
        require((view_id in {"compact_satb", "part_002_uncompressed", *(f"{kind}_{i:03d}" for kind in ("part", "tab") for i in range(1, 9))}
            or repeat_control_index(view_id) is not None or ensemble_view(view_id) or ossia_view(view_id) is not None)
            and view["directory"] == "views/" + view_id and view["semantic"] == view["directory"] + "/semantic.json",
            "inspection score-view path mismatch")
        root = sample.joinpath(*safe_parts(view["directory"], "inspection score-view directory"))
        score = read_json(root / "semantic.json")
        projection = score["view_projection"]
        require(projection["view_id"] == view_id and view["part_order"] == projection["selected_part_ids"], "inspection score-view identity mismatch")
        anchor = "view-" + score["score_id"] + "-" + view_id
        full_anchor = "source-" + score["score_id"]
        label = "Compact SATB" if view_id == "compact_satb" else "TAB" if view_id.startswith("tab_") else "Part"
        sections.append(f'<h3 id="{text(anchor)}">{label} view {text(view_id)} · {text(", ".join(p["label"] for p in score["parts"]))}</h3>'
            f'<p><a href="#{text(full_anchor)}">Full score of this composition</a> · '
            f'<a href="{text(link(root / "semantic.json", destination))}">Exact projection/source-bar mapping</a>. '
            'This view has the same music family and split as the full score.</p>')
        sections.append(table(("Semantic staff", "Source staff number", "View-local number"),
            ((s["staff_id"], dict(projection["source_staff_numbers"])[s["staff_id"]], s["number"]) for s in score["staves"])))
        item = view["metadata"]
        atlas, seen = [], set()
        for render in item["renders"]:
            font = render["font_id"]
            require(render["directory"] == "fonts/" + font, "inspection view font path mismatch")
            font_root = root.joinpath(*safe_parts(render["directory"], "inspection view font"))
            document = read_json(font_root / "document.json")
            for page in render["pages"]:
                prefix = f'page_{page["page_no"]:03d}'
                visual = read_json(font_root / (prefix + ".visual.json"))
                staff = read_json(font_root / (prefix + ".staff.json"))
                sections.append(f'<h4>{text(font)} · part page {page["page_no"]}</h4><div class="pages">')
                sources = (("raw SVG", font_root / "render" / (prefix + ".raw.svg")),
                    ("final SVG", font_root / "render" / (prefix + ".svg")),
                    ("visual JSON", font_root / (prefix + ".visual.json")),
                    ("alignment JSON", font_root / (prefix + ".alignment.json")))
                sections.append(panel(font_root / "raster" / (prefix + ".png"), visual, staff, "clean", destination,
                    pool=pool, sources=sources, target_root=font_root / (prefix + ".staff_targets"),
                    continuation=[f for c in document["chains"] for f in c["fragments"] if f["page_no"] == page["page_no"]]))
                variants = [("clean", font_root / "raster" / (prefix + ".png"), visual)]
                for child in item["children"]:
                    if child["font_id"] != font or child["page_no"] != page["page_no"]:
                        continue
                    child_root = root.joinpath(*safe_parts(child["directory"], "inspection view child"))
                    truth = read_json(child_root / "truth.json")
                    sections.append(panel(child_root / "page.png", truth["visual_truth"], truth["staff_truth"],
                        child.get("capture_id", child["preset"]), destination, pool=pool, details=False,
                        sources=(("exact child truth JSON", child_root / "truth.json"), ("transform JSON", child_root / "transform.json")),
                        target_root=child_root / "staff_targets", appearance=[(n, child_root / "appearance" / (n + ".png"))
                            for n in child.get("appearance_maps", ())], continuation=truth.get("document_fragments", ()),
                        strong_metrics=child.get("strong_geometry_quality"), paper_metrics=child.get("paper_geometry_quality"),
                        disposition=child.get("supervision_disposition")))
                    variants.append((child.get("capture_id", child["preset"]), child_root / "page.png", truth["visual_truth"]))
                sections.append('</div>')
                for name, kind, identity, shape in atlas_candidates(visual, staff):
                    if (font, name) in seen or shape.get("kind") == "NOT_COMPUTED":
                        continue
                    seen.add((font, name))
                    atlas.append(atlas_card(view_id + " / " + font + " / " + name, kind, identity, variants,
                        destination, link, geometry, number, sources=(("full semantic source", sample / "semantic.json"),
                            ("view semantic source", root / "semantic.json"), ("visual JSON", font_root / (prefix + ".visual.json")),
                            ("alignment JSON", font_root / (prefix + ".alignment.json")))))
        if atlas:
            sections.append('<details><summary>Actual part-view symbol atlas</summary><div class="atlas">'
                + ''.join(atlas) + '</div></details>')
    return "".join(sections)
