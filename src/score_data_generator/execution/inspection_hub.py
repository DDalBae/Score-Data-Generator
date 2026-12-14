"""One recorded-source atlas across explicit runs, using their existing PNGs."""
from types import SimpleNamespace
from score_data_generator.filesystem.records import read_json
from score_data_generator.filesystem.safety import require, safe_parts
from score_data_generator.planning.capture_plan import capture_slot_id

from .general_inspection import _geometry, _link, _number, _panel, _single, _STYLE, _table, _text
from .inspection_breadth import (FILTER_SCRIPT, atlas_candidates, atlas_card, atlas_anchor, facet_attribute,
    facets, filters, support_matrix)
from .inspection_output import prepare_inspection_output, write_inspection_output


def write_inspection_hub(runs, destination, *, first_accepted=False, job_reports=(), report_links=(), capture_sources=()):
    """Read-only HTML for explicit (root, result) pairs; counts stay per run."""
    roots, destination, parent_identity = prepare_inspection_output(
        [root for root, _ in runs] + [root for root, _ in job_reports] + [source.root for source in capture_sources], destination)
    sections, inventories, all_facets, seen, quicklinks = [], [], [], set(), []
    from .inspection_pairs import add_page, add_variant, collect_capture_pairs, paired_pages
    pairs = {}
    selected_sources = {}
    for ordinal, ((root, _), (_, result)) in enumerate(zip(roots, runs), 1):
        require(result.get("schema_version") in {f"omr_factory_run_core_v{i}" for i in range(1, 7)},
            "inspection requires a recorded factory run result")
        label = f"Run {ordinal}: {root.name}"
        from score_data_generator.planning.notation_support import notation_support
        recorded_plan = None
        if (root / "RUN.json").exists():
            record = read_json(root / "RUN.json")["plan"]
            require(record["plan_id"] == result["plan_id"], "inspection notation request plan differs")
            recorded_plan = SimpleNamespace(parents=record["parents"])
        observations = notation_support(result, recorded_plan)
        observed_rows = [(r["feature"], r["request_status"], r["accepted_distinct_sources"],
            r["observed_scenes"], r["request_outcomes"]) for r in observations
            if r["request_outcomes"] or r["accepted_distinct_sources"]]
        inventories.append(f'<details><summary>{_text(label)} · {_text(result.get("status"))}</summary>'
            f'<a href="{_text(_link(root / "run_result.json", destination))}">Exact recorded run result</a>'
            + _table(("Recorded count", "Value"), sorted(result.get("counts", {}).items()))
            + support_matrix(result, _table)
            + _table(("Notation", "Request disposition", "Independent accepted sources", "Exact family/font/view", "Source request outcomes"), observed_rows)
            + '</details>')
        for sample_id, outcome in result["outcomes"].items():
            _single(sample_id, "inspection sample identity")
            require(outcome["sample_id"] == sample_id, "inspection outcome identity differs")
            if outcome["status"] != "PASSED":
                sections.append(f'<section class="rejected"><h2>{_text(label)} / {_text(sample_id)}</h2>'
                    + _table(("Recorded outcome", "Reason", "Attempts"), [(outcome["status"], outcome.get("reason_code"),
                        outcome.get("attempts", []))]) + '</section>')
                continue
            sample = root / "samples" / sample_id
            semantic = read_json(sample / "semantic.json")
            require(semantic["score_id"] == sample_id, "inspection source identity differs")
            if first_accepted and sample_id in selected_sources:
                require(selected_sources[sample_id] == semantic, "inspection repeated source music differs")
                continue
            selected_sources[sample_id] = semantic
            metadata = outcome["metadata"]
            values, cards, links, pages = facets(semantic, metadata), [], [], []
            products = [("full_score", sample, metadata)]
            view_semantics = {"full_score": semantic}
            for view in metadata.get("score_views", []):
                view_id = view["view_id"]
                require(view_id in {"compact_satb", *(f"{kind}_{i:03d}" for kind in ("part", "tab") for i in range(1, 9))}
                    and view["directory"] == "views/" + view_id and view["semantic"] == view["directory"] + "/semantic.json",
                    "inspection score-view path mismatch")
                product_root = sample.joinpath(*safe_parts(view["directory"], "inspection score-view directory"))
                score = read_json(product_root / "semantic.json")
                require(score["score_id"] == sample_id and score["view_projection"]["view_id"] == view_id
                    and score["view_projection"]["selected_part_ids"] == view["part_order"], "inspection score-view identity mismatch")
                products.append((view_id, product_root, view["metadata"]))
                view_semantics[view_id] = score
            for view_id, product_root, product in products:
                for render in product["renders"]:
                    font = _single(render["font_id"], "inspection font identity")
                    require(render["directory"] == "fonts/" + font, "inspection font directory differs")
                    font_root = product_root / "fonts" / font
                    for page in render["pages"]:
                        number = page["page_no"]
                        require(type(number) is int and number > 0, "inspection page number must be positive")
                        prefix = f"page_{number:03d}"
                        visual = read_json(font_root / (prefix + ".visual.json"))
                        staff = read_json(font_root / (prefix + ".staff.json"))
                        image = font_root / "raster" / (prefix + ".png")
                        pair = add_page(pairs, source=sample_id, view=view_id, font=font, page=number,
                            clean=image, visual=visual, staff=staff, semantic=semantic, view_semantic=view_semantics[view_id],
                            occupancy=page.get("page_occupancy"),
                            density_observation=page.get("music_density"),
                            density=next((p.get("complexity", "not recorded") for p in recorded_plan.parents
                                if p["score_id"] == sample_id), "not recorded") if recorded_plan else "not recorded")
                        sources = (("semantic source", sample / "semantic.json"),
                            ("view semantic source", product_root / "semantic.json"),
                            ("visual JSON", font_root / (prefix + ".visual.json")),
                            ("alignment JSON", font_root / (prefix + ".alignment.json")))
                        links.append(f'<li>{_text(view_id)} / {_text(font)} / page {number}: '
                            + ' · '.join(f'<a href="{_text(_link(path, destination))}">{_text(name)}</a>'
                                for name, path in (("actual clean PNG", image), *sources)) + '</li>')
                        variants = [("clean", image, visual)]
                        panels = [_panel(image, visual, staff, "clean", destination, details=False, sources=sources, image_only=True)]
                        slots = set()
                        for child in product["children"]:
                            if child["font_id"] != font or child["page_no"] != number:
                                continue
                            slot = capture_slot_id(child)
                            require(slot not in slots and child["directory"] == f"fonts/{font}/{slot}/{prefix}",
                                "inspection child path or identity differs")
                            slots.add(slot)
                            child_root = product_root.joinpath(*safe_parts(child["directory"], "inspection child"))
                            truth = read_json(child_root / "truth.json")
                            add_variant(pair, child_root / "page.png", child_root / "transform.json", slot)
                            variants.append((slot, child_root / "page.png", truth["visual_truth"]))
                            panels.append(_panel(child_root / "page.png", truth["visual_truth"], truth["staff_truth"],
                                slot, destination, details=False, sources=(("exact child truth", child_root / "truth.json"),),
                                strong_metrics=child.get("strong_geometry_quality"), paper_metrics=child.get("paper_geometry_quality"),
                                disposition=child.get("supervision_disposition"), image_only=True))
                        pages.append('<details><summary>' + _text(view_id + " / " + font + " / page " + str(number))
                            + ' · actual same-clean full pages and 1:1</summary><div class="pages">' + ''.join(panels) + '</div></details>')
                        for name, kind, identity, geometry in atlas_candidates(visual, staff):
                            values["symbol"].add(name)
                            key = (sample_id if kind == "fragment" else "first_feature", view_id, font, name)
                            if key in seen or geometry.get("kind") == "NOT_COMPUTED":
                                continue
                            seen.add(key)
                            title = view_id + " / " + font + " / " + name
                            cards.append(atlas_card(title, kind, identity,
                                variants, destination, _link, _geometry, _number, sources=sources))
                            if "glissando:" in name or "trill_extender" in name or "fingering:" in name and "left" in name:
                                quicklinks.append(f'<li><a href="#{atlas_anchor(title, identity)}">{_text(sample_id)} / {_text(title)}</a></li>')
            all_facets.append(values)
            sections.append(f'<section id="run-{ordinal}-source-{_text(sample_id)}" data-facets="{facet_attribute(values)}">'
                f'<h2>{_text(label)} / {_text(sample_id)}</h2><p>Recorded accepted source. '
                'Every full-score and part-view page is linked below; relation cells retain source ownership and every recorded bounded-span fragment.</p>'
                '<details><summary>Actual full-score and part-view pages and sources</summary><ul>' + ''.join(links) + '</ul></details>'
                + ''.join(pages)
                + '<div class="atlas">' + ''.join(cards) + '</div></section>')
    from .inspection_jobs import job_table
    for capture_root, result in collect_capture_pairs(pairs, capture_sources):
        inventories.append('<details><summary>Capture reuse: ' + _text(capture_root.name) + '</summary>'
            + _table(("Recorded result", "Value"), [(k, v) for k, v in result.items() if k not in {"observations"}])
            + '<a href="' + _text(_link(capture_root / "CAPTURE.json", destination)) + '">Exact capture plan and product</a></details>')
    if any(getattr(source, "scenes", ()) for source in capture_sources):
        from .inspection_scenes import collect_scene_pairs
        collect_scene_pairs(pairs, capture_sources)
    paired = paired_pages(pairs, destination, _link, _table, _text)
    jobs = ''.join(job_table(root, result, destination, _table, _link, _text) for root, result in job_reports)
    from .inspection_reports import report_panels
    reports = report_panels(report_links, destination, _table, _link, _text)
    single_page = bool(capture_sources) and not runs and all(
        source.record["source"].get("capture_plan", {}).get("profile") == "single-page-optics-v1"
        for source in capture_sources)
    if single_page:
        body = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Single-page score photographs</title><style>' + _STYLE + '</style><body>'
            '<h1>Single-page score photographs</h1><p>Stored full pages and linked 100% / 200% windows. '
            'Choose a position on the page to inspect the same source location in every photograph.</p>'
            + paired + '<details><summary>Source records and validation reports</summary>'
            + jobs + reports + ''.join(inventories) + '</details></body></html>')
        return write_inspection_output(body, roots, destination, parent_identity)
    body = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Recorded source and symbol atlas</title><style>' + _STYLE + '</style><body><h1>Recorded source and symbol atlas</h1>'
        + ('<p><a href="#exact-page-comparisons">Jump to exact-page comparisons</a> · '
            '<a href="#source-atlas">Jump to source notation and views</a></p>' if paired else '')
        + '<p>This hub reads recorded outcomes and links existing actual PNG pixels. It does not perform fresh integrity or quality verification. '
        'Registered support, accepted observation, and rejected outcomes remain separate. Counts stay per run; repeated sources are not summed as new music.</p>'
        + ('<p>Source product selection: first accepted run in argument order. Later copies of the same source are omitted from the atlas; recorded run counts remain unchanged.</p>' if first_accepted else '')
        + '<p>Atlas crops are viewBox windows onto existing PNGs, with source IDs and geometry envelopes. No glyphs or example images are regenerated.</p>'
        + ('<details open><summary>Direct links: glissando, trill continuation and left-hand fingering</summary><ul>'
        + ''.join(quicklinks) + '</ul></details>' if quicklinks else '')
        + jobs + ('<details open><summary>Recorded comparison and validation reports</summary>' + reports + '</details>' if reports else '')
        + ''.join(inventories) + paired + (filters(all_facets) if all_facets else '') + '<main id="source-atlas">' + ''.join(sections)
        + '</main>' + (FILTER_SCRIPT if all_facets else '') + '</body></html>')
    return write_inspection_output(body, roots, destination, parent_identity)
