"""Append exact stored scene/crop pixels to the existing source-UV page viewer."""
from hashlib import sha256

from score_data_generator.dataset.contract import require
from score_data_generator.filesystem.records import read_json
from .inspection_pairs import pair_key


def collect_scene_pairs(pairs, capture_sources):
    for source in capture_sources:
        rows = {row["sample_id"]: row for row in source.rows}
        for scene in getattr(source, "scenes", []):
            geometry_path = source.root / scene["roles"]["geometry"]
            recorded = read_json(geometry_path)
            model, plan = recorded["geometry"], recorded["plan"]
            require(plan["scene_id"] == scene["scene_id"] and model["raster_size"] == scene["raster_size"],
                "INSPECTION_SCENE_IDENTITY")
            scene_diagnostics = [(name, source.root / scene["roles"][name])
                for name in ("surface_id", "coverage", "boundary_ignore", "directional_light_visibility")
                if name in scene["roles"]]
            for index, page in enumerate(scene["pages"]):
                clean = rows[page["clean_sample_id"]]
                clean_payload = (source.root / clean["roles"]["image"]).read_bytes()
                key = pair_key(scene["parent_id"], scene["view_id"], scene["font_id"], page["page_no"], clean_payload)
                require(key in pairs and key[-1] == page["clean_image_sha256"], "INSPECTION_SCENE_EXACT_CLEAN_PAIR")
                surface = model["surfaces"][index]
                require(surface["surface_id"] == page["surface_id"] == index + 1, "INSPECTION_SCENE_LEAF_ORDER")
                # These are viewer facts joined from actual scene descriptors,
                # not a synthesized single-page capture provenance document.
                metadata = {"transform": surface["map"], "algorithm_id": model["model"],
                    "preset": "thick_book_scene", "severity": plan["severity"], "seed": plan["seed"],
                    "sheet": plan["book"], "material": plan["material"]}
                if "capture_policy" in plan:
                    metadata["capture_policy"] = plan["capture_policy"]
                diagnostics = scene_diagnostics + [(name, source.root / path) for name, path in page["appearance"].items()]
                diagnostics.extend((name, source.root / path)
                    for name, path in page.get("geometric_visibility", {}).items())
                box = page["crop"]["box_xyxy"]
                variants = (("raw scene", scene["roles"]["image"], scene["raster_size"], [0, 0]),
                    ("exact stored crop", page["crop"]["image"], [box[2] - box[0], box[3] - box[1]], box[:2]))
                for label, path, size, offset in variants:
                    image = source.root / path
                    identity = sha256(image.read_bytes()).hexdigest()
                    pairs[key]["variants"].setdefault(identity, {"image": image, "metadata": metadata,
                        "label": label, "scene_label": scene["scene_id"] + " / " + label,
                        "image_size": size, "offset_px": offset, "transform_path": geometry_path,
                        "diagnostics": diagnostics})
