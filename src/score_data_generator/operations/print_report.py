"""Standalone print comparisons from public decoded samples, without native work."""
from __future__ import annotations

import base64
import html
import io
import json
from pathlib import Path

from score_data_generator.dataset.contract import require
from score_data_generator.filesystem.safety import directory, validate_external_root


def _text(value):
    return html.escape(str(value), quote=True)


def _png(array):
    # Optional image dependencies remain lazy, including for CLI --help.
    from PIL import Image
    with io.BytesIO() as stream:
        Image.fromarray(array).save(stream, format="PNG")
        return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode("ascii")


def signed_difference(control, effect):
    """White zero, red brighter, blue darker; fixed mean-RGB range -255..255."""
    import numpy as np
    require(control.dtype == effect.dtype == np.uint8 and control.shape == effect.shape
        and control.ndim == 3 and control.shape[2] == 3, "PRINT_REPORT_RGB_FRAME")
    delta = np.mean(effect.astype(np.int16) - control.astype(np.int16), axis=2)
    magnitude = np.rint(np.abs(delta)).astype(np.uint8)
    result = np.full(control.shape, 255, dtype=np.uint8)
    result[:, :, 1] -= magnitude
    result[:, :, 0] -= np.where(delta < 0, magnitude, 0).astype(np.uint8)
    result[:, :, 2] -= np.where(delta > 0, magnitude, 0).astype(np.uint8)
    return result


def _figure(array, caption, *, scale=None):
    width, height = array.shape[1], array.shape[0]
    dimensions = "" if scale is None else f' width="{width * scale}" height="{height * scale}"'
    style = "fit" if scale is None else "pixels"
    return (f'<figure><figcaption>{_text(caption)}</figcaption><img class="{style}"'
        f'{dimensions} alt="{_text(caption)}" src="{_png(array)}"></figure>')


def _crop(array, box):
    require(type(box) is list and len(box) == 4 and all(type(v) is int for v in box),
        "PRINT_REPORT_CROP_BOX")
    x0, y0, x1, y1 = box
    require(0 <= x0 < x1 <= array.shape[1] and 0 <= y0 < y1 <= array.shape[0],
        "PRINT_REPORT_CROP_FRAME")
    return array[y0:y1, x0:x1]


def render_print_pair(clean, control, effect):
    """Compute and render one checked pair; never trust a saved report as input.

    The original image is in CLEAN_PX. Control/effect/difference share the same
    camera grid, including for radial maps. ROI envelopes join those grids by
    source object identity; they do not imply pixel-aligned clean/camera crops.
    """
    from .print_comparison import compare_print_pair
    report = compare_print_pair(clean, control, effect)
    original, baseline, changed = clean["image"], control["image"], effect["image"]
    difference = signed_difference(baseline, changed)
    requested = report["effect_print"]
    body = [f'<section><h2>{_text(effect["sample_id"])}</h2>',
        '<p>Requested recipe: <code>' + _text(json.dumps(requested["requested_recipe"], sort_keys=True))
            + '</code></p><p>Resolved print policy: <code>'
            + _text(json.dumps(requested["normalized_print_policy"], sort_keys=True)) + '</code></p>',
        '<p>Active axes: ' + _text(requested["active_axes"]) + '. Stored print-stage observation: '
            + _text(requested["stored_print_stage"]["status"]) + '. Quality admission is reported separately.</p>',
        '<p>Full-page fit previews. Original: CLEAN_PX source grid. Control, '
        'effect and difference: the identical DEGRADED_PX camera grid. '
        'Source and camera sizes and maps may differ.</p><div class="pages">',
        _figure(original, "Original clean — source grid"),
        _figure(baseline, "Control — camera grid"),
        _figure(changed, "Effect — camera grid"),
        _figure(difference, "Signed difference — camera grid"), '</div>',
        '<p class="legend">Fixed signed scale for every pair and crop: mean RGB '
        '(effect minus control), 8-bit units. Blue = −255 (darker), white = 0, '
        'red = +255 (brighter). No per-effect contrast normalization or sharpening. '
        'Opposite channel changes can cancel in this mean; the JSON retains RGB statistics.</p>']
    for roi in report["rois"]:
        body.append(f'<h3>{_text(roi["family"])}</h3>')
        if roi["camera_bbox_xyxy"] is None or roi["source_bbox_xyxy"] is None:
            body.append(f'<p>{_text(roi["status"])}: no qualified source-owned crop.</p>')
            continue
        source_box, camera_box = roi["source_bbox_xyxy"], roi["camera_bbox_xyxy"]
        body.append('<p>Fixed source-owned ROI envelope; this is not exact glyph segmentation. '
            f'Original source box: {_text(source_box)}. Shared camera box: {_text(camera_box)}. '
            'The original and camera crops depict the same source-owned region in different grids.</p>')
        crops = [(_crop(original, source_box), "Original source crop"),
            (_crop(baseline, camera_box), "Control camera crop"),
            (_crop(changed, camera_box), "Effect camera crop"),
            (_crop(difference, camera_box), "Signed camera difference")]
        for scale in (1, 2, 4):
            body.append(f'<details{" open" if scale == 1 else ""}><summary>{scale}:1 pixel view '
                '(nearest-neighbor; one raster pixel spans this many CSS pixels)</summary><div class="crops">')
            body.extend(_figure(array, f"{caption}, {scale}×", scale=scale) for array, caption in crops)
            body.append('</div></details>')
    body.append('<details><summary>Requested recipe, resolved policy, source bindings and observations</summary><pre>')
    body.append(_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)))
    body.append('</pre></details></section>')
    return report, "".join(body)


def render_document(package_id, sections):
    """Fixed local-only document shell; sections are produced by render_print_pair."""
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        'img-src data:; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
        '<title>Source-bound print study</title><style>'
        'body{font:16px/1.5 system-ui,sans-serif;margin:24px;background:#f4f5f7;color:#18212b}'
        'h1,h2,h3{line-height:1.25}section{padding:20px;margin:24px 0;background:white;border:1px solid #d8dee7}'
        '.pages{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px}'
        'figure{margin:0}figcaption{font-size:14px;margin:6px 0}.fit{width:100%;height:auto;display:block}'
        '.crops{display:flex;gap:20px;overflow:auto;padding:12px 0}.crops figure{flex:none}'
        '.pixels{display:block;max-width:none;image-rendering:pixelated;image-rendering:crisp-edges}'
        'details{margin:12px 0}summary{cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}'
        '.legend{padding:12px;background:#eef2f7}@media(max-width:850px){.pages{grid-template-columns:repeat(2,minmax(0,1fr))}}'
        '</style></head><body><h1>Source-bound print study</h1><p>Package: '
        + _text(package_id) + '</p><p>Observed raster print proxy changes are separate from quality admission, '
        'visible-ink truth, calibrated printer physics and recognition accuracy. '
        'UNKNOWN and NOT_COMPUTED remain explicit. PNG previews contain the decoded pixels; '
        'source images and truth are never rewritten.</p>' + ''.join(sections) + '</body></html>')


def write_print_study(package, control_id, effect_ids, output):
    """Read a portable package and publish a bounded, new comparison directory.

    One clean and control stay live; effects are loaded and released one at a
    time through the existing validation session. No source or producer access
    is required. Package metadata and sample reads retain public-reader checks.
    """
    require(type(control_id) is str and bool(control_id), "PRINT_REPORT_CONTROL_ID")
    require(type(effect_ids) in (list, tuple) and 1 <= len(effect_ids) <= 10
        and all(type(i) is str and bool(i) for i in effect_ids)
        and len(set(effect_ids)) == len(effect_ids) and control_id not in effect_ids,
        "PRINT_REPORT_EFFECT_IDS")
    package = Path(package).absolute()
    repository = Path(__file__).resolve().parents[3]
    output = validate_external_root(Path(output).absolute(), (package, repository))
    require(not output.exists(), "PRINT_REPORT_OUTPUT_EXISTS")
    from score_data_generator.dataset.reader import Dataset
    dataset = Dataset(package)
    require(control_id in dataset.by_id and all(i in dataset.by_id for i in effect_ids),
        "PRINT_REPORT_UNKNOWN_SAMPLE")
    clean_id = dataset.by_id[control_id]["clean_parent_id"]
    require(control_id != clean_id, "PRINT_REPORT_CONTROL_MUST_BE_CAPTURE")
    reader = dataset.validation_session()
    clean, control = reader.load_sample(clean_id), reader.load_sample(control_id)
    reports, sections = [], []
    for identity in effect_ids:
        effect = reader.load_sample(identity)
        report, section = render_print_pair(clean, control, effect)
        reports.append(report)
        sections.append(section)
        del effect
    document = {"schema_version": "source-print-study-report-v1",
        "package_id": dataset.manifest["package_id"], "comparisons": reports,
        "presentation": {"signed_difference": "mean_RGB_effect_minus_control_u8",
            "fixed_difference_range": [-255, 255], "crop_scales": [1, 2, 4],
            "crop_resampling": "nearest_neighbor", "per_effect_contrast_normalization": False,
            "original_grid": "CLEAN_PX", "pair_grid": "DEGRADED_PX"},
        "training_admitted": False, "recognition_prediction": False}
    encoded = json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    page = render_document(dataset.manifest["package_id"], sections)
    # Recheck the output ancestry after the read phase. Exclusive creation also
    # rejects an existing report rather than replacing prior evidence.
    validate_external_root(output, (package, repository))
    from score_data_generator.filesystem.records import safe_mkdir_chain
    safe_mkdir_chain(output.parent)
    output.mkdir(exist_ok=False)
    for name, contents in (("report.json", encoded), ("index.html", page)):
        directory(output, "print report directory")
        with (output / name).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(contents)
    return {"status": "PRINT_STUDY_REPORTED", "package_id": dataset.manifest["package_id"],
        "comparisons": len(reports), "report_json": str(output / "report.json"),
        "report_html": str(output / "index.html"), "native_load_calls": 0}
