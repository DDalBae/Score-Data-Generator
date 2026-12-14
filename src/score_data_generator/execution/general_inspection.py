"""Explicit, read-only inspection of recorded Core-v1/v2/v3 truth; no SVG reparsing."""
from __future__ import annotations
from score_data_generator.contracts.score_schema import score_profile

from hashlib import sha256
from html import escape
import os
from pathlib import Path
import stat
from urllib.parse import quote

from score_data_generator.filesystem.records import read_json
from score_data_generator.filesystem.safety import check_chain, require, safe_parts
from score_data_generator.execution.inspection_breadth import (
    FILTER_SCRIPT, atlas_candidates, atlas_card, breadth_table, facets, facet_attribute,
    filters, ledger_table, relation_counts, support_matrix,
)
from score_data_generator.execution.inspection_geometry import display_number, display_points, SharedLayers
from score_data_generator.planning.capture_plan import capture_slot_id
from .inspection_output import prepare_inspection_output, write_inspection_output

_PALETTE = ("#b42318", "#175cd3", "#067647", "#9333ea", "#b54708", "#087e8b")
_STYLE = """
body{font:15px/1.5 system-ui,sans-serif;margin:24px;color:#192332;background:#f3f5f7}
h1,h2,h3{line-height:1.2}section{margin:28px 0}header,.summary,details{background:white;padding:14px;border-radius:8px}
.pages{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px;align-items:start}
figure{margin:0;background:white;border:1px solid #ccd3dc;border-radius:6px;padding:8px}
svg{display:block;width:100%;height:auto;background:white}.legend span{display:inline-block;margin-right:16px}
figcaption{padding:8px 0}code{overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border:1px solid #d0d5dd;padding:6px;text-align:left;vertical-align:top;overflow-wrap:anywhere}
details{margin-top:8px;overflow:auto}summary{cursor:pointer}label{margin-right:16px}
input#staff:not(:checked)~main .staff-layer,input#notes:not(:checked)~main .note-layer,
input#objects:not(:checked)~main .object-layer,input#relations:not(:checked)~main .relation-layer,
input#text:not(:checked)~main .text-layer,input#ledger:not(:checked)~main .ledger-layer,
input#scan:not(:checked)~main .variant-mild_scan,input#curve:not(:checked)~main .variant-smooth_page_warp{display:none}
input#capture:not(:checked)~main .capture-child,input#amodal:not(:checked)~main .amodal-layer,
input#ignore:not(:checked)~main .ignore-layer,input#valid:not(:checked)~main .valid-layer,
input#appearance:not(:checked)~main .appearance-layer,input#continuity:not(:checked)~main .continuity-layer{display:none}
input#groups:not(:checked)~main .group-layer,input#time:not(:checked)~main .time-layer{display:none}
.one-to-one{overflow:auto}.one-to-one svg{width:var(--native-width);max-width:none}
.notice{color:#694100}.rejected{border-left:4px solid #b42318}
.filters{display:flex;flex-wrap:wrap;gap:10px;background:#fff;padding:12px}.filters label{display:grid;font-size:12px;margin:0}
select{max-width:230px;padding:5px}section[hidden]{display:none}.atlas{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}
.atlas-card{border:1px solid #d0d5dd;background:white;padding:8px;overflow:hidden}.atlas-card h4{margin:5px 0}
.atlas-variants{display:flex;gap:8px;align-items:start}.atlas-variants>div{flex:1;min-width:0}.atlas svg{height:130px;width:100%}
.atlas small{font-size:10px;overflow-wrap:anywhere}h4{overflow-wrap:anywhere}
"""


def _text(value) -> str:
    return escape(str(value), quote=True)


def _color(voice) -> str:
    if not voice:
        return "#475467"
    return _PALETTE[int.from_bytes(sha256(str(voice).encode()).digest()[:4], "big") % len(_PALETTE)]


def _number(value) -> str:
    return display_number(value)


def _points(points) -> str:
    return display_points(points)


def _single(value, role):
    parts = safe_parts(value, role)
    require(len(parts) == 1, f"{role} must be one path component")
    return value


def _link(path: Path, destination: Path) -> str:
    check_chain(path, "inspection linked file")
    require(stat.S_ISREG(path.lstat().st_mode), "inspection linked target must be regular")
    try:
        relative = Path(os.path.relpath(path, destination.parent)).as_posix()
        return quote(relative, safe="/.-_")
    except ValueError:  # An explicitly chosen destination can be on another drive.
        return path.as_uri()


def _geometry(geometry, color, title) -> str:
    kind = geometry.get("kind")
    if kind == "NOT_COMPUTED":
        return ""
    attributes = f'fill="none" stroke="{color}" stroke-width=".8" vector-effect="non-scaling-stroke"'
    points = geometry.get("points", [])
    if points and kind == "point":
        x, y = points[0]
        shape = f'<circle cx="{_number(x)}" cy="{_number(y)}" r="2.5" {attributes}/>'
    elif points:
        tag = "polyline" if kind == "polyline" else "polygon"
        shape = f'<{tag} points="{_points(points)}" {attributes}/>'
    elif geometry.get("bbox_xyxy"):
        x0, y0, x1, y1 = geometry["bbox_xyxy"]
        shape = (f'<rect x="{_number(x0)}" y="{_number(y0)}" width="{_number(x1-x0)}" '
                 f'height="{_number(y1-y0)}" {attributes}/>')
    else:
        return ""
    scope = geometry.get("scope", "scope not recorded")
    return f'<g><title>{_text(title)} | {_text(kind)} | {_text(geometry.get("frame"))} | {_text(scope)}</title>{shape}</g>'


def _table(headers, rows) -> str:
    head = "".join(f"<th>{_text(value)}</th>" for value in headers)
    body = "".join("<tr>" + "".join(f"<td>{_text(value)}</td>" for value in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _panel(image, visual, staff, label, destination, mask=None, *, pool=None, details=True, sources=(),
           target_root=None, appearance=(), continuation=(), strong_metrics=None, paper_metrics=None, disposition=None,
           image_only=False) -> str:
    width, height = visual["raster_size"]
    require(width > 0 and height > 0, "inspection raster dimensions must be positive")
    href = _link(image, destination)
    if image_only:
        links = ' · '.join(f'<a href="{_text(_link(path, destination))}">{_text(name)}</a>' for name, path in sources)
        metrics = ('<p>Paper supervision: ' + _text(disposition) + '. Appearance supports, amodal staff and sampling validity '
            'are separate. Visible staff ink: NOT_COMPUTED.</p>') if paper_metrics else ''
        return (f'<figure><figcaption><strong>{_text(label)}</strong> · <a href="{_text(href)}">Actual PNG</a></figcaption>'
            f'<p>{links}</p>{metrics}<button type="button" onclick="this.closest(\'figure\').classList.toggle(\'one-to-one\')">Toggle 1:1 scroll/crop view</button>'
            f'<svg xmlns="http://www.w3.org/2000/svg" style="--native-width:{width}px" viewBox="0 0 {width} {height}" '
            f'role="img" aria-label="{_text(label)} actual full page"><image href="{_text(href)}" width="{width}" height="{height}"/></svg></figure>')
    page_id = visual.get("page_id", staff.get("page_id", ""))
    score_id = page_id.rsplit("_p", 1)[0] if page_id else ""
    def short(title):
        value = str(title)
        if page_id:
            value = value.replace(page_id, "[page]")
        if score_id:
            value = value.replace(score_id, "[score]")
        return value
    def layer(name, content):
        return pool.layer(name, content) if pool is not None else f'<g class="{name}">{content}</g>'
    layers, relation_rows, ownership_rows, text_rows = [], [], [], []
    staff_marks = []
    for surface in staff["surfaces"]:
        title = f'{surface["surface_id"]}; display staff={surface["display_staff_id"]}; system={surface["system_id"]}; lines={surface["line_count"]}'
        for curve in surface["ordered_line_curves_px"]:
            staff_marks.append(f'<polyline points="{_points(curve)}" fill="none" stroke="#14805e" stroke-width=".7"><title>{_text(short(title))}</title></polyline>')
    layers.append(layer("staff-layer", "".join(staff_marks)))
    note_marks, centers = [], {}
    for note in staff["notehead_staff_alignment"]:
        x, y = note["center_px"]
        centers[note["tone_id"]] = (x, y)
        centers.setdefault(note["event_id"], (x, y))
        pitch = note.get("pitch_geometry", {})
        row = (note["tone_id"], note["event_id"], note.get("voice_id"), note.get("semantic_staff_id"),
               note.get("display_staff_id"), note.get("system_id"), pitch.get("status"),
               pitch.get("expected_staff_step"), pitch.get("observed_staff_step"))
        ownership_rows.append(row)
        note_marks.append(f'<circle cx="{_number(x)}" cy="{_number(y)}" r="3" fill="none" stroke="{_color(note.get("voice_id"))}" stroke-width="1.2"><title>{_text(short(" | ".join(map(str, row))))}</title></circle>')
    layers.append(layer("note-layer", "".join(note_marks)))
    is_ledger = lambda item: item.get("class_key") == "ledger_line" or item.get("ontology_id", "").endswith("/ledger_line")
    layers.append(layer("object-layer", "".join(_geometry(item["geometry"], _color(item.get("voice_id")),
        short(f'{item["visual_id"]}; {item.get("ontology_id")}; voice={item.get("voice_id")}; display={item.get("display_staff_id")}'))
        for item in visual["objects"] if not is_ledger(item))))
    ledger_roles = {row["visual_id"]: row.get("ink_role", "not recorded")
                    for row in staff.get("ledger_alignment", {}).get("unique_ink", ())}
    layers.append(layer("ledger-layer", "".join(_geometry(item["geometry"], "#087e8b",
        short(f'{item["visual_id"]}; actual ledger; role={ledger_roles.get(item["visual_id"], "not recorded")}; display={item.get("display_staff_id")}'))
        for item in visual["objects"] if is_ledger(item))))
    relation_marks = []
    for relation in visual["relations"]:
        endpoints = relation.get("note_ids") or relation.get("event_ids", [])
        endpoint_text = ", ".join(endpoints)
        fragments = relation.get("fragments", [])
        color = _color(relation.get("voice_id"))
        title = f'{relation["relation_id"]}; {relation["kind"]}; endpoints={endpoint_text}'
        for fragment in fragments:
            relation_marks.append(_geometry(fragment["geometry"], color, short(title + "; " + fragment["fragment_id"])))
        if endpoints and endpoints[0] in centers and endpoints[-1] in centers:
            relation_marks.append(f'<polyline points="{_points([centers[endpoints[0]], centers[endpoints[-1]]])}" fill="none" stroke="{color}" stroke-width=".8" stroke-dasharray="3 3"><title>{_text(short(title))}; endpoint connector (not symbol outline)</title></polyline>')
        relation_rows.append((relation["relation_id"], relation["kind"], relation.get("voice_id"), endpoint_text,
            ", ".join(fragment["fragment_id"] for fragment in fragments),
            "; ".join(f'{fragment["geometry"].get("kind")} / {fragment["geometry"].get("frame")} / {fragment["geometry"].get("scope", "not recorded")}' for fragment in fragments),
            relation.get("ratio"), relation.get("beam_levels"), relation.get("beam_breaks")))
    layers.append(layer("relation-layer", "".join(relation_marks)))
    text_marks = []
    for region in visual.get("text_regions", []):
        geometry = region.get("geometry", {"kind": "NOT_COMPUTED"})
        text_marks.append(_geometry(geometry, "#bf0d95", f'{region["region_id"]}; {region.get("text")}; {region.get("role")}'))
        text_rows.append((region["region_id"], region.get("text"), region.get("role"), region.get("target_disposition"),
                          geometry.get("kind"), geometry.get("scope")))
    layers.append(layer("text-layer", "".join(text_marks)))
    group_marks, time_marks = [], []
    for group in visual.get("staff_groups", ()):
        for fragment in group["fragments"]:
            group_marks.append(_geometry(fragment["geometry"], "#076690", short(group["group_id"] + ":" + group["symbol"])))
            group_marks.extend(_geometry(row["geometry"], "#076690", short(group["group_id"] + ":" + row["text"]))
                for row in fragment.get("labels", ()))
        for join in group.get("bar_through_alignment", ()):
            group_marks.extend(_geometry(g, "#076690", short(group["group_id"] + ":bar_through"))
                for g in join["actual_geometry"])
    for control in visual.get("time_controls", ()):
        time_marks.extend(_geometry(f["geometry"], "#a33106", short(control["control_id"] + ":" + str(control["anchor"])))
            for f in control["fragments"])
    for key, identity in (("harmonies", "harmony_id"), ("printed_tokens", "token_id")):
        for row in visual.get(key, ()):
            time_marks.extend(_geometry(f["geometry"], "#a33106", short(row[identity])) for f in row["fragments"])
    layers.append(layer("group-layer", "".join(group_marks)))
    layers.append(layer("time-layer", "".join(time_marks)))
    layers.append(layer("continuity-layer", "".join(_geometry(fragment["geometry"], "#dd6500",
        fragment["fragment_id"] + " / " + fragment.get("boundary_role", "recorded fragment")) for fragment in continuation)))
    mask_sources = []
    if target_root is not None:
        for role, name, color in (("amodal", "amodal_staff_coverage", "#008860"),
                                  ("ignore", "overlap_ignore", "#ff3030"),
                                  ("valid", "sampling_valid_mask", "#227ddd")):
            mask_sources.append((role, name, target_root / (name + ".png"), color))
    mask_sources.extend(("appearance", name, path, "#df7700") for name, path in appearance)
    for role, name, path, color in mask_sources:
        url = _text(_link(path, destination))
        identity = "mask-" + sha256((url + role).encode()).hexdigest()[:20]
        layers.append(layer(role + "-layer", f'<defs><mask id="{identity}" maskUnits="userSpaceOnUse" x="0" y="0" width="{width}" height="{height}" style="mask-type:luminance">'
            f'<image href="{url}" width="{width}" height="{height}"/></mask></defs>'
            f'<rect width="{width}" height="{height}" fill="{color}" opacity=".65" mask="url(#{identity})"><title>{_text(name)}</title></rect>'))
    mask_link = f' · <a href="{_text(_link(mask, destination))}">valid mask</a>' if mask else ""
    scopes = sorted({f'{row["geometry"].get("kind")} / {row["geometry"].get("scope", "not recorded")}' for row in visual["objects"]})
    source_links = ' · '.join(f'<a href="{_text(_link(path, destination))}">{_text(name)}</a>' for name, path in sources)
    extra_class = " capture-child" if label not in {"clean", "mild_scan", "smooth_page_warp"} else ""
    target_links = " · ".join(f'<a href="{_text(_link(path, destination))}">{_text(name)}</a>' for _, name, path, _ in mask_sources)
    panel = (f'<figure class="variant-{_text(label)}{extra_class}"><figcaption><strong>{_text(label)}</strong> · <a href="{_text(href)}">image</a>{mask_link}<br>'
        f'Frame: {_text(visual.get("coordinate_space"))}. Visible staff ink: {_text(staff.get("visible_staff_ink", {}).get("status", "NOT_COMPUTED"))}.</figcaption>'
        f'<p>Exact recorded source: {source_links}. Tooltip [page] = <code>{_text(page_id)}</code>; [score] = <code>{_text(score_id)}</code>.</p>'
        f'<p>{target_links}</p><button type="button" onclick="this.closest(\'figure\').classList.toggle(\'one-to-one\')">Toggle 1:1 scroll/crop view</button>'
        f'<svg xmlns="http://www.w3.org/2000/svg" style="--native-width:{width}px" role="img" aria-label="{_text(label)} overlays" viewBox="0 0 {_number(width)} {_number(height)}">'
        f'<image href="{_text(href)}" width="{_number(width)}" height="{_number(height)}"/>' + "".join(layers) + '</svg>'
    )
    if strong_metrics:
        panel += '<p>Final measured staff bow: ' + _text(strong_metrics["max_staff_bow_staff_spaces"]) + ' staff spaces; '
        panel += _text(strong_metrics["target_status"]) + '. This is not visibility or model accuracy.</p>'
    if paper_metrics:
        panel += '<p>Paper supervision: ' + _text(disposition) + '. Surface and liquid fields are appearance diagnostics; '
        panel += 'amodal staff, overlap-ignore and sampling validity remain separate. Visible staff ink: NOT_COMPUTED.</p>'
        panel += '<details><summary>Recorded actual paper geometry and liquid observations</summary>' + _table(
            ("Measure", "Recorded value"), sorted(paper_metrics.items())) + '</details>'
    if not details:
        return panel + '<p>Stable tone, voice, staff, relation and ledger identities are listed once in the clean panel. This child uses its own recorded geometry and exact truth link above.</p></figure>'
    from .inspection_views import musical_source_table
    return (panel + musical_source_table(visual, _table) +
        '<details><summary>Staff ownership and pitch observations</summary>' + _table(
            ("Tone", "Event", "Voice", "Semantic staff", "Display staff", "System", "Recorded pitch status", "Expected step", "Observed step"), ownership_rows) + '</details>'
        '<details><summary>Beam, tuplet and other relation IDs / endpoints / fragments</summary>' + _table(
            ("Relation", "Kind", "Voice", "Endpoints", "Fragments on this page", "Geometry kind / frame / scope", "Ratio", "Beam levels", "Beam breaks"), relation_rows) + '</details>'
        '<details><summary>Separate relation row / fragment counts and actual ledger linkage</summary>'
        + _table(("Kind", "Relation rows", "Actual fragments"), relation_counts(visual)) + ledger_table(staff, _table) + '</details>'
        '<details><summary>Geometry scope and text regions</summary><p>' + _text("; ".join(scopes)) + '</p>' + _table(
            ("Region", "Text", "Role", "Disposition", "Geometry", "Scope"), text_rows) + '</details></figure>')


def write_inspection(output_root: Path, result: dict, destination: Path) -> Path:
    """Create exactly one new HTML file, linking existing payloads without verifying them.

    The caller enforces its protected-root policy. This function rejects destinations
    within sample/staging payloads, does not create directories, and never overwrites.
    """
    roots, destination, parent_identity = prepare_inspection_output([output_root], destination)
    root = roots[0][0]
    require(result.get("schema_version") in {"omr_factory_run_core_v1", "omr_factory_run_core_v2", "omr_factory_run_core_v3", "omr_factory_run_core_v4", "omr_factory_run_core_v5", "omr_factory_run_core_v6"}, "inspection requires a recorded factory run result")
    sections, voices, rejected, all_facets, atlas_seen = [], set(), [], [], set()
    pool = SharedLayers()
    for sample_id, outcome in result["outcomes"].items():
        _single(sample_id, "inspection sample identity")
        require(outcome["sample_id"] == sample_id, "inspection outcome identity differs")
        if outcome["status"] != "PASSED":
            rejected.append((sample_id, outcome["status"], outcome.get("reason_code"),
                "; ".join(f'{row.get("attempt")}: {row.get("status")} / {row.get("reason_code")}' for row in outcome.get("attempts", []))))
            continue
        metadata = outcome["metadata"]
        sample = root / "samples" / sample_id
        semantic = read_json(sample / "semantic.json")
        voices.update(row["voice_id"] for row in semantic["voices"])
        sample_facets = facets(semantic, metadata)
        all_facets.append(sample_facets)
        section_start = len(sections)
        sections.append("")  # Populate actual-emitted symbol filters after reading pages.
        sections.append(breadth_table(metadata, _table))
        expanded = score_profile(semantic) in {"notated", "vocal", "unpitched", "grouped", "musical"}
        capture = "capture_quality" in metadata
        atlas = []
        children = {(row["font_id"], row["page_no"], capture_slot_id(row)): row for row in metadata["children"]}
        require(len(children) == len(metadata["children"]), "inspection child identity is duplicated")
        consumed_children = set()
        for render in metadata["renders"]:
            font = _single(render["font_id"], "inspection font identity")
            require(render["directory"] == "fonts/" + font, "inspection font directory differs")
            document = read_json(sample / "fonts" / font / "document.json") if capture else None
            if document is not None:
                sections.append('<details><summary>Document continuation chains and state</summary>' + _table(
                    ("Semantic relation", "Kind", "Ordered printed fragments"),
                    ((c["relation_id"], c["kind"], " → ".join(f'p{f["page_no"]} / {f["boundary_role"]} / {f.get("part_id") or f.get("display_staff_id")}' for f in c["fragments"]))
                        for c in document["chains"])) + f'<a href="{_text(_link(sample / "fonts" / font / "document.json", destination))}">Exact document/state JSON</a></details>')
            for page in render["pages"]:
                number = page["page_no"]
                require(type(number) is int and number > 0, "inspection page number must be positive")
                prefix = f"page_{number:03d}"
                font_root = sample / "fonts" / font
                visual = read_json(font_root / f"{prefix}.visual.json")
                staff = read_json(font_root / f"{prefix}.staff.json")
                sample_facets["symbol"].update(row.get("class_key", row.get("ontology_id", "unknown")) for row in visual["objects"])
                sample_facets["symbol"].update("ledger_line / " + row.get("ink_role", "not recorded")
                    for row in staff.get("ledger_alignment", {}).get("unique_ink", ()))
                sample_facets["symbol"].update("relation / " + row.get("notation_feature_key", row["kind"]) for row in visual["relations"])
                sample_facets["symbol"].update("text / " + row.get("role", "unknown") for row in visual["text_regions"])
                sample_facets["symbol"].update(name for name, kind, _, _ in atlas_candidates(visual, staff)
                    if kind in {"time_controls", "staff_groups", "harmonies", "printed_tokens"})
                sections.append(f'<h3>{_text(font)} · page {number}</h3><div class="pages">')
                clean_image = font_root / "raster" / f"{prefix}.png"
                sections.append(_panel(clean_image, visual, staff, "clean", destination, pool=pool,
                    sources=(("visual JSON", font_root / f"{prefix}.visual.json"),
                             ("staff JSON", font_root / f"{prefix}.staff.json"),
                             ("raw SVG", font_root / "render" / f"{prefix}.raw.svg"),
                             ("final SVG", font_root / "render" / f"{prefix}.svg")),
                    target_root=font_root / (prefix + ".staff_targets") if capture else None,
                    continuation=[f for c in document["chains"] for f in c["fragments"] if f["page_no"] == number] if document else ()))
                variants = [("clean", clean_image, visual)]
                for preset in [key[2] for key in children if key[:2] == (font, number)]:
                    child = children.get((font, number, preset))
                    if child is None:
                        continue
                    consumed_children.add((font, number, preset))
                    expected = f"fonts/{font}/{preset}/{prefix}"
                    require(child["directory"] == expected, "inspection child directory differs")
                    child_root = sample.joinpath(*safe_parts(expected, "inspection child path"))
                    truth = read_json(child_root / "truth.json")
                    sections.append(_panel(child_root / "page.png", truth["visual_truth"], truth["staff_truth"], preset,
                        destination, (child_root / "staff_targets/sampling_valid_mask.png" if capture else child_root / "valid_mask.png"), pool=pool, details=False,
                        sources=(("exact child truth JSON", child_root / "truth.json"),) +
                            ((("transform/appearance JSON", child_root / "transform.json"),) if capture else ()),
                        target_root=child_root / "staff_targets" if capture else None,
                        appearance=[(name, child_root / "appearance" / (name + ".png")) for name in child.get("appearance_maps", ())],
                        continuation=truth.get("document_fragments", ()), strong_metrics=child.get("strong_geometry_quality"),
                        paper_metrics=child.get("paper_geometry_quality"), disposition=child.get("supervision_disposition")))
                    variants.append((preset, child_root / "page.png", truth["visual_truth"]))
                sections.append("</div>")
                if expanded:
                    for name, kind, object_id, geometry in atlas_candidates(visual, staff):
                        if (font, name) in atlas_seen or geometry.get("kind") == "NOT_COMPUTED":
                            continue
                        atlas_seen.add((font, name))
                        atlas.append(atlas_card(font + " / " + name, kind, object_id, variants, destination,
                            _link, _geometry, _number, sources=(("semantic source", sample / "semantic.json"),
                                ("visual JSON", font_root / f"{prefix}.visual.json"),
                                ("alignment JSON", font_root / f"{prefix}.alignment.json"))))
        require(consumed_children == set(children), "inspection contains an unsupported or unowned child")
        sections[section_start] = (f'<section id="source-{_text(sample_id)}" data-facets="{facet_attribute(sample_facets)}"><h2>{_text(sample_id)}</h2>'
            f'<p>Split: {_text(metadata.get("split"))}; family: {_text(semantic.get("family", "not recorded"))}; '
            f'split lineage: {_text(metadata.get("split_family"))}. Recorded quality: {_text(metadata.get("quality", {}).get("status", "not recorded"))}.</p>'
            f'<p><a href="{_text(_link(sample / "semantic.json", destination))}">Exact recorded semantic source</a></p>')
        if metadata.get("score_views"):
            sections[section_start] += '<p>Required part views: ' + ' · '.join(
                f'<a href="#view-{_text(sample_id)}-{_text(v["view_id"])}">{_text(v["view_id"])}</a>' for v in metadata["score_views"]) + '</p>'
            from .inspection_views import projected_panels
            sections.append(projected_panels(sample, metadata, destination, pool, _panel, _link, _text, _table, _geometry, _number))
        if atlas:
            sections.append('<details><summary>Actual symbol atlas: first recorded instance per font and emitted feature</summary>'
                '<p>These are viewBox windows onto existing clean/scan/curve pages, not generated examples or new image files. '
                'A blue envelope is a geometry scope, not a tight ink silhouette. IDs and links identify the exact source page.</p>'
                '<div class="atlas">' + ''.join(atlas) + '</div></details>')
        sections.append("</section>")
    control_names = (("scan", "Show scan images"), ("curve", "Show curve images"),
         ("staff", "Staff surfaces"), ("notes", "Voice-colored noteheads"), ("objects", "Other symbol geometry"),
         ("ledger", "Ledger strokes"), ("relations", "Relations / endpoints"), ("text", "Text regions"))
    if result["schema_version"] in {"omr_factory_run_core_v3", "omr_factory_run_core_v4", "omr_factory_run_core_v5", "omr_factory_run_core_v6"}:
        control_names += (("capture", "Show capture images"), ("amodal", "Amodal staff coverage"),
            ("ignore", "Staff/foreground overlap-ignore"), ("valid", "Defined sampling domain"),
            ("appearance", "Appearance diagnostic fields"), ("continuity", "Continuation roles"),
            ("groups", "Part/staff-group sources"), ("time", "Musical-time controls"))
    controls = "".join(f'<input type="checkbox" id="{key}"><label for="{key}">{label}</label>' for key, label in control_names)
    legend = "".join(f'<span style="color:{_color(voice)}">● {_text(voice)}</span>' for voice in sorted(voices))
    body = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Recorded generator data inspection</title><style>' + _STYLE + '</style><body><header><h1>Recorded generator data inspection</h1>'
        '<p class="notice">This view reads recorded results; it does not perform a fresh integrity or quality verification. Use verify-run for an explicit check. Images remain linked to the existing run; no images are copied.</p>'
        f'<p>Plan: {_text(result.get("plan_id"))} · recorded status: {_text(result.get("status"))}</p>' + _table(("Recorded count", "Value"), sorted(result.get("counts", {}).items())) + '</header>'
        + support_matrix(result, _table)
        + ('<details><summary>R5 capture/staff actual support and coverage debt</summary><p>Final-SVG truth export, not image recognition. Amodal coverage and overlap-ignore are supervision; sampling validity and appearance diagnostics are separate. Visible staff ink and rendered contribution: NOT_COMPUTED. No training admission, OCR or model training.</p>'
            + _table(("Observed product", "Value"), sorted(result["coverage"]["capture"].items()))
            + f'<a href="{_text(_link(root / "staff_view.jsonl", destination))}">Actual loader JSONL index</a></details>' if "capture" in result.get("coverage", {}) else '')
        + '<p>Default view: clean images without overlays. Enable scan/curve images or individual geometry layers below. '
        'Hover enabled geometry for IDs, ownership and scope. Dashed lines connect relation endpoints; they are not symbol outlines. Envelope boxes are not tight glyph outlines.</p>'
        '<p class="notice">Display-only approximation: overlay polylines are simplified and coordinates rounded to 3 decimals with at most 0.02 pixel deviation. '
        'Accepted truth and images are unchanged; use each exact JSON link for full coordinates. Only byte-identical display layers share inline definitions; child equivalence is never assumed.</p>'
        f'<p class="legend">{legend}</p>' + filters(all_facets) + pool.definitions() + controls + '<main>'
        '<section class="rejected"><h2>Rejected and failed parents</h2>' + _table(("Sample", "Status", "Reason", "Attempts"), rejected) + '</section>'
        + "".join(sections) + '</main>' + FILTER_SCRIPT + '</body></html>')
    return write_inspection_output(body, roots, destination, parent_identity)
