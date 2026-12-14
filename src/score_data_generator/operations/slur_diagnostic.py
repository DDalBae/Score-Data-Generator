"""Bounded read-only stored-SVG slur experiment; zero Verovio loads.

This does not admit a parent or replace any historical output. The caller
supplies the preserved diagnostic source and a new task-owned output root.
"""
import argparse
import html
import json
from pathlib import Path
import time

from score_data_generator.notation.final_slur import FINAL_SLUR_DIRECTIONS, final_slur_policy
from score_data_generator.rendering.slur_repair import repair_slur_svg
from score_data_generator.rendering.raster import rasterize_general


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("DIAGNOSTIC_OUTPUT_MUST_BE_NEW")
    args.output.mkdir(parents=True)
    from PIL import Image
    rows = []
    started = time.perf_counter()
    for parent in sorted(args.source.iterdir()):
        semantic = parent / "semantic.json"
        if not semantic.is_file():
            continue
        score = json.loads(semantic.read_bytes())
        for font in sorted(parent.iterdir()):
            if not (font / "render/page_001.svg").is_file():
                continue
            original = (font / "render/page_001.svg").read_bytes()
            with Image.open(font / "raster/page_001.png") as image:
                size = image.size
            for direction in FINAL_SLUR_DIRECTIONS:
                target = args.output / parent.name / font.name / direction
                target.mkdir(parents=True)
                tick = time.perf_counter()
                row = {"score_id": score["score_id"], "font_id": font.name, "direction": direction,
                    "original_png": str(font / "raster/page_001.png"), "source_final_svg": str(font / "render/page_001.svg"),
                    "native_load_calls": 0, "semantic_source": str(semantic)}
                try:
                    actual, evidence = repair_slur_svg(original, score, final_slur_policy(direction), size)
                    (target / "final.svg").write_bytes(actual)
                    png, raster = rasterize_general(actual)
                    (target / "final.png").write_bytes(png)
                    row.update(evidence=evidence, status=evidence["status"], raster_evidence=raster,
                        final_svg=str(target / "final.svg"), final_png=str(target / "final.png"))
                except ValueError as exc:
                    row.update(status="REJECTED_GEOMETRY_LIMIT", reason=str(exc))
                row["wall_seconds"] = time.perf_counter() - tick
                (target / "evidence.json").write_text(json.dumps(row, indent=2), encoding="utf-8")
                rows.append(row)
                print(json.dumps({k: row[k] for k in ("score_id", "font_id", "direction", "status", "wall_seconds")}), flush=True)
                if row["status"] == "PASSED":
                    break
    result = {"scope": "STORED_SVG_DIAGNOSTIC_NOT_PARENT_ACCEPTANCE", "native_load_calls": 0,
        "wall_seconds": time.perf_counter() - started, "rows": rows}
    (args.output / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    blocks = []
    for row in rows:
        images = [f'<figure><figcaption>{label}</figcaption><img src="{html.escape(Path(row[key]).as_uri())}"></figure>'
            for key, label in (("original_png", "Preserved original"), ("final_png", "Actual diagnostic final PNG")) if key in row]
        blocks.append(f'<h2>{html.escape(row["score_id"])} / {row["font_id"]} / {row["direction"]}: {row["status"]}</h2>'
            + '<div>' + ''.join(images) + '</div>')
    (args.output / "comparison.html").write_text('<!doctype html><meta charset="utf-8"><title>Slur contour diagnostics</title>'
        '<style>body{font:16px sans-serif;margin:24px}div{display:flex}figure{width:48%;margin:1%}img{width:100%}</style>'
        '<h1>Stored-SVG contour diagnostics: zero native loads; no parent admission</h1>' + ''.join(blocks), encoding="utf-8")


if __name__ == "__main__":
    main()
