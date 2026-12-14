"""Exact clean-content page pairs and synchronized source-UV inspection windows."""
from collections import OrderedDict
from hashlib import sha256
from html import escape
import json
import struct

from score_data_generator.filesystem.records import read_json
from score_data_generator.dataset.contract import require, canonical_digest


def pair_key(source, view, font, page, clean_bytes):
    return (source, view or "full_score", font, page, sha256(clean_bytes).hexdigest())


def add_page(pairs, *, source, view, font, page, clean, visual, staff, semantic, view_semantic=None, occupancy=None, density="not recorded", density_observation=None):
    key = pair_key(source, view, font, page, clean.read_bytes())
    if key not in pairs:
        pairs[key] = {"key": key, "clean": clean, "visual": visual, "staff": staff, "semantic": semantic,
            "view_semantic": semantic if view_semantic is None else view_semantic,
            "occupancy": occupancy or {"status": "NOT_RECORDED"}, "density": density,
            "density_observation": density_observation, "variants": OrderedDict(), "unpaired": []}
    else:
        require(all(canonical_digest(pairs[key][name]) == canonical_digest(value)
            for name, value in (("semantic", semantic), ("view_semantic", semantic if view_semantic is None else view_semantic),
                ("visual", visual), ("staff", staff))), "INSPECTION_MATCHED_PAGE_TRUTH")
    return pairs[key]


def add_variant(pair, image, transform_path, label):
    if not transform_path.is_file():
        pair["unpaired"].append((label, "EXACT_PAIR_NOT_AVAILABLE: no declared transform/clean-content binding"))
        return
    metadata = read_json(transform_path)
    if not {"composition_id", "font_id", "page_no", "clean_image_sha256", "transform"} <= metadata.keys():
        pair["unpaired"].append((label, "EXACT_PAIR_NOT_AVAILABLE: historical metadata lacks exact clean-content binding"))
        return
    key = pair["key"]
    require(metadata["composition_id"] == key[0] and metadata.get("view_id", "full_score") == key[1]
        and metadata["font_id"] == key[2] and metadata["page_no"] == key[3]
        and metadata["clean_image_sha256"] == key[4], "INSPECTION_EXACT_CLEAN_PAIR")
    payload = image.read_bytes()
    require(payload[:8] == b"\x89PNG\r\n\x1a\n", "INSPECTION_STORED_PNG")
    image_hash = sha256(payload).hexdigest()
    return pair["variants"].setdefault(image_hash, {"image": image, "metadata": metadata, "label": label,
        "image_size": list(struct.unpack(">II", payload[16:24])), "transform_path": transform_path})


def collect_capture_pairs(pairs, capture_sources):
    from score_data_generator.dataset.views_graph import selected_view
    summaries = []
    for source in capture_sources:
        source.collect()  # Bind the displayed PNGs/maps to complete actual bytes.
        record = source.record
        summaries.append((source.root, record["result"]))
        parents = {p["parent_id"]: p for p in source.parents}
        for row in source.rows:
            if row["sample_id"] != row["clean_parent_id"]:
                continue
            parent = parents[row["parent_id"]]
            clean = source.root / row["roles"]["image"]
            visual = read_json(source.root / row["roles"]["visual"])
            staff = read_json(source.root / row["roles"]["staff_truth"])
            semantic = read_json(source.root / parent["semantic"])
            selected = selected_view(parent, row.get("view_id"))
            view_semantic = read_json(source.root / selected["semantic"])
            render = next(r for r in selected["renders"] if r["font_id"] == row["font_id"])
            observations = [r for r in record["result"]["observations"] if r["clean_parent_id"] == row["sample_id"]]
            pair = add_page(pairs, source=row["parent_id"], view=row.get("view_id"), font=row["font_id"],
                page=row["page_no"], clean=clean, visual=visual, staff=staff, semantic=semantic,
                view_semantic=view_semantic,
                occupancy=observations[0]["page_occupancy"] if observations else None,
                density=observations[0].get("music_density", "not recorded") if observations else "not recorded",
                density_observation=render.get("music_density", [None] * len(render["page_order"]))[row["page_no"] - 1])
            for child in source.rows:
                if child["sample_id"] != row["sample_id"] and child["clean_parent_id"] == row["sample_id"]:
                    variant = add_variant(pair, source.root / child["roles"]["image"], source.root / child["roles"]["transform"],
                        child["sample_id"][len(child["clean_parent_id"]) + 1:])
                    if variant is not None:
                        variant["diagnostics"] = [(name, source.root / path) for name, path in child.get("paper_appearance", {}).items()]
    return summaries


def _mapped_centers(metadata, width, height):
    # Grid only selects review centers. It never resamples, filters or warps PNGs.
    # Coordinates are evaluated by the actual declared map, not linear guessed
    # correspondences between unrelated thumbnails.
    if metadata is None:
        forward = lambda x, y: (x, y)
    else:
        mapping = metadata["transform"]
        if mapping.get("kind") in {"world_triangle_sheet_perspective_v1", "world_triangle_sheet_radial_camera_v1"}:
            from score_data_generator.geometry.page_map import page_map_from_mapping
            forward = page_map_from_mapping(mapping).forward
        else:
            from score_data_generator.degradation.capture_dispatch import decode_capture_map
            forward = decode_capture_map(mapping).forward
    return [[list(forward(width * u / 32, height * v / 32)) for u in range(33)] for v in range(33)]


def paired_pages(pairs, destination, link, table, text):
    from .inspection_breadth import music_facets
    panels, all_options = [], {key: set() for key in (
        "source", "family", "view", "font", "page", "density", "texture", "tuplet", "voice", "layout", "occupancy", "geometry", "material", "effect", "severity")}
    for pair in pairs.values():
        if not pair["variants"] and not pair["unpaired"]:
            continue
        source, view, font, page, clean_hash = pair["key"]
        visual, semantic = pair["visual"], pair["semantic"]
        width, height = visual["raster_size"]
        variants = [{"image": pair["clean"], "metadata": None, "label": "clean"}, *pair["variants"].values()]
        materials = {v["metadata"].get("algorithm_id", "not recorded") for v in variants[1:]}
        occupancy = pair["occupancy"]
        density = pair["density"]
        metadata = [v["metadata"] for v in variants[1:]]
        effects = {m["preset"] for m in metadata} | {liquid["effect"] for m in metadata
            for liquid in m.get("material", {}).get("liquids", m.get("liquids", []))}
        effects.update(effect for m in metadata for effect in m.get("observed_effects", ()))
        for m in metadata:
            if "material" in m:
                from score_data_generator.materials.policy import wet_state
                materials.update((m["material"]["policy_id"], m["material"]["history"]))
                materials.update(wet_state(row["moisture"]) for row in m["material"]["liquids"])
        values = {"source": [source], "family": [semantic.get("family", "not recorded")], "view": [view], "font": [font], "page": [str(page)],
            **{key: sorted(value) for key, value in music_facets(pair["view_semantic"], density=density,
                observations=[pair["density_observation"]]).items()}, "layout": [str(occupancy.get("profile", "NOT_RECORDED"))],
            "occupancy": [str(occupancy.get("status", "NOT_RECORDED"))], "material": sorted(materials),
            "geometry": sorted({m["preset"] for m in metadata}),
            "effect": sorted(effects), "severity": sorted({m["severity"] for m in metadata})}
        for key, options in values.items():
            all_options[key].update(options)
        identity = "pair-" + sha256(json.dumps(pair["key"]).encode()).hexdigest()[:20]
        cells = []
        for number, variant in enumerate(variants):
            url = text(link(variant["image"], destination))
            label = variant["label"]
            details = ""
            if variant["metadata"] is not None:
                metadata = variant["metadata"]
                material = "Deep residual paper" if metadata.get("material_policy") == "deep_residual_paper_v1" else "Dried-fiber v2" if metadata.get("material_policy") == "dried_fiber_paper_v2" else (
                    "Paper v1" if metadata.get("algorithm_id") == "paper_uv_crumple_dried_liquid_v1" else "World sheet" if "material" in metadata else "Capture")
                effects = list(dict.fromkeys(liquid["effect"] for liquid in metadata.get("material", {}).get("liquids", metadata.get("liquids", []))))
                label = material + " / " + metadata["preset"] + " / " + metadata["severity"]
                if variant.get("scene_label"):
                    label += " / " + variant["scene_label"]
                if effects:
                    label += " / " + " + ".join(effects)
                if metadata.get("profile") == "single-page-optics-v1":
                    names = {"flat_page": "Flat page", "thick_book_leaf": "Curved page", "macro_crumple": "Folded page",
                        "local_corner_curl": "Local corner curl",
                        "droplets": "scattered droplets", "illumination": "illumination", "sleeve": "sleeve reflection",
                        "lens": "lens haze", "sensor": "sensor capture"}
                    label = " / ".join(names.get(effect, effect) for effect in metadata["observed_effects"])
                    label += " / " + metadata["stratum"].replace("_", " ") + " / " + variant["label"]
                if "material" in metadata:
                    from score_data_generator.materials.policy import wet_state
                    policy = metadata["material"]
                    states = sorted({wet_state(liquid["moisture"]) for liquid in policy["liquids"]})
                    label += " / " + policy["history"] + " / " + (" + ".join(states) if states else "dry unpigmented paper")
                details = '<details><summary>Actual capture parameters</summary>' + table(("Parameter", "Recorded value"),
                    [(key, metadata[key]) for key in ("preset", "severity", "seed", "view", "material_policy",
                        "algorithm_id", "liquids", "ink_attenuation", "sheet", "material", "profile", "stratum", "optics",
                        "optical_quality") if key in metadata]) + '</details>'
            centers = _mapped_centers(variant["metadata"], width, height)
            offset = variant.get("offset_px", [0, 0])
            centers = [[[p[0] - offset[0], p[1] - offset[1]] for p in line] for line in centers]
            encoded = escape(json.dumps(centers, separators=(",", ":")), quote=True)
            image_width, image_height = variant.get("image_size", [width, height])
            diagnostics = variant.get("diagnostics", [])
            if diagnostics:
                details += '<details><summary>Stored diagnostic arrays — not RGB or semantic ink</summary><ul>' + ''.join(
                    '<li><a href="' + text(link(path, destination)) + '" target="_blank">' + text(name) + '</a></li>'
                    for name, path in diagnostics) + '</ul></details>'
            cells.append(f'<article class="paired-image" data-centers="{encoded}" data-width="{image_width}" data-height="{image_height}"><h4><span class="effect-label">{text(label)}</span>'
                f'<span class="blind-label" hidden>Image {number + 1}</span></h4>'
                f'<a href="{url}" target="_blank"><img class="pair-full" src="{url}" loading="lazy" alt="Stored full page {number + 1}"></a>'
                f'<div class="pair-window" tabindex="0"><img src="{url}" width="{image_width}" height="{image_height}" '
                'loading="lazy" alt="Stored pixels at one image pixel per CSS pixel"></div>' + details + '</article>')
        panels.append(f'<section id="{identity}" class="page-pair" data-pair-facets="{escape(json.dumps(values), quote=True)}" '
            f'data-width="{width}" data-height="{height}"><h3>{text(source)} / {text(view)} / {text(font)} / page {page}</h3>'
            f'<details><summary>Exact source pairing</summary><p>Exact clean SHA256: <code>{clean_hash}</code>. Full pages use stored PNGs; lower windows are 1:1 CSS pixels. '
            'Move the source-UV position below to compare the same paper location. Review-center spacing is 1/32 page; '
            'each center uses its exact transform. Images retain original geometry.</p></details>'
            '<label>Source U <input class="pair-u" type="range" min="0" max="32" value="16"></label>'
            '<label>Source V <input class="pair-v" type="range" min="0" max="32" value="16"></label>'
            '<label>Linked view scale <select class="pair-zoom"><option value="1">100% — original 1:1</option>'
            '<option value="2">200% — display enlargement</option><option value="0.5">50% — display reduction</option></select></label>'
            '<label><input class="pair-blind" type="checkbox"> Hide effect names</label>'
            + '<details><summary>Actual occupancy and page content</summary>'
            + table(("Metric", "Actual recorded value"), sorted(occupancy.items())) + '</details>'
            + ('<details><summary>Source time and actual printed density</summary>'
                + table(("Metric", "Actual recorded value"), sorted(pair["density_observation"].items())) + '</details>'
                if pair["density_observation"] else '')
            + (table(("Excluded from exact comparison", "Reason"), pair["unpaired"]) if pair["unpaired"] else '')
            + '<div class="paired-strip">' + ''.join(cells) + '</div></section>')
    if not panels:
        return ""
    controls = ''.join('<label>' + text(key.title()) + '<select data-pair-filter="' + key + '"><option value="">All</option>'
        + ''.join('<option value="' + text(v) + '">' + text(v) + '</option>' for v in sorted(options)) + '</select></label>'
        for key, options in all_options.items())
    return '<h2 id="exact-page-comparisons">Exact-page clean and capture comparison</h2><div class="filters">' + controls + '</div>' + ''.join(panels) + PAIR_STYLE + PAIR_SCRIPT


PAIR_STYLE = """<style>
.paired-strip{display:flex;gap:1rem;overflow-x:auto}.paired-image{flex:0 0 420px;min-width:0}
.paired-image h4{min-height:3em}.pair-full{width:420px;height:auto;display:block}
.pair-window{width:420px;height:360px;overflow:scroll;border:1px solid #677;margin-top:.6rem}
.pair-window img{max-width:none!important;max-height:none!important;display:block;object-fit:fill}
.page-pair input[type=range]{width:180px}.page-pair{margin:1.5rem 0;padding:1rem;border:1px solid #bbb}
</style>"""

PAIR_SCRIPT = """<script type="module">
const pairs=[...document.querySelectorAll('.page-pair')];
for(const pair of pairs){
 const u=pair.querySelector('.pair-u'),v=pair.querySelector('.pair-v'),zoom=pair.querySelector('.pair-zoom');
 const cells=[...pair.querySelectorAll('.paired-image')];
 const grids=cells.map(c=>JSON.parse(c.dataset.centers));
 function move(){cells.forEach((c,i)=>{const p=grids[i][+v.value][+u.value],w=c.querySelector('.pair-window'),img=w.querySelector('img');
  img.style.width=(+c.dataset.width*+zoom.value)+'px';img.style.height=(+c.dataset.height*+zoom.value)+'px';
  w.scrollLeft=p[0]*+zoom.value-w.clientWidth/2;w.scrollTop=p[1]*+zoom.value-w.clientHeight/2;});}
 u.addEventListener('input',move);v.addEventListener('input',move);
 zoom.addEventListener('change',move);
 cells.forEach((c,i)=>c.querySelector('.pair-full').addEventListener('click',event=>{
  event.preventDefault();const r=event.currentTarget.getBoundingClientRect();
  const x=(event.clientX-r.left)/r.width*+c.dataset.width,y=(event.clientY-r.top)/r.height*+c.dataset.height;
  let best=Infinity,bu=16,bv=16;grids[i].forEach((line,b)=>line.forEach((p,a)=>{const d=(p[0]-x)**2+(p[1]-y)**2;
   if(d<best){best=d;bu=a;bv=b;}}));u.value=bu;v.value=bv;move();}));
 pair.querySelector('.pair-blind').addEventListener('change',event=>{
  pair.querySelectorAll('.effect-label').forEach(e=>e.hidden=event.target.checked);
  pair.querySelectorAll('.paired-image details').forEach(e=>e.hidden=event.target.checked);
  pair.querySelectorAll('.blind-label').forEach(e=>e.hidden=!event.target.checked);});
 pair.querySelectorAll('.pair-window img').forEach(img=>img.addEventListener('load',move));
 move();
}
const selectors=[...document.querySelectorAll('[data-pair-filter]')];
function filter(){pairs.forEach(pair=>{const values=JSON.parse(pair.dataset.pairFacets);
 pair.hidden=selectors.some(s=>s.value&&!values[s.dataset.pairFilter].includes(s.value));});}
selectors.forEach(s=>s.addEventListener('change',filter));filter();
</script>"""
