"""Publish one owned, staffless chart and its identity-capture companion."""
from __future__ import annotations

import io
from pathlib import Path

from score_data_generator.contracts.json_codec import canonical_json_bytes
from score_data_generator.filesystem.locations import protected_output_roots
from score_data_generator.filesystem.records import safe_mkdir_chain
from score_data_generator.filesystem.safety import directory, validate_external_root


def write_chord_grid_product(score, text_outliner, output_root):
    """Write once. A failure retains its directory; semantic ownership is unchanged."""
    from PIL import Image
    from score_data_generator.core.chord_grid import project_chord_grid
    from score_data_generator.dataset.chord_grid_product import FILES, observed_geometry
    from score_data_generator.dataset.contract import canonical_digest, digest
    from score_data_generator.rendering.chord_grid import chord_grid_svg
    from score_data_generator.rendering.raster import rasterize_general

    protected = protected_output_roots(Path(__file__).resolve().parents[3])
    root = validate_external_root(Path(output_root), protected)
    safe_mkdir_chain(root.parent)
    root.mkdir()
    _, owner = directory(root, 'new chart output')
    view = project_chord_grid(score)
    svg = chord_grid_svg(score, text_outliner)
    png, evidence = rasterize_general(svg)
    with Image.open(io.BytesIO(png)) as image:
        clean = observed_geometry(svg, image)
    neutral = dict(transform='identity', frame='CHILD_PX', clean_geometry_sha256=canonical_digest(clean),
        cells=clean['cells'], staff_surfaces=[])
    geometry = dict(source_semantic_sha256=view['source_semantic_sha256'], clean=clean, neutral=neutral)
    payloads = dict(view=canonical_json_bytes(view), geometry=canonical_json_bytes(geometry),
        svg=svg, image=png, neutral_image=png)
    for role, pixel in (('amodal_staff_coverage', 0), ('overlap_ignore', 0), ('sampling_valid_mask', 255)):
        stream = io.BytesIO()
        Image.new('L', tuple(clean['raster_size']), pixel).save(stream, 'PNG')
        payloads[role] = stream.getvalue()
    for role, payload in payloads.items():
        if directory(root, 'chart output')[1] != owner:
            raise ValueError('CHORD_GRID_OUTPUT_IDENTITY')
        with (root / FILES[role]).open('xb') as target:
            target.write(payload)
    receipt = dict(kind='staffless_chord_grid_product', source_semantic_sha256=view['source_semantic_sha256'],
        files={name: {'size_bytes': len(payloads[role]), 'sha256': digest(payloads[role])}
            for role, name in FILES.items()})
    if directory(root, 'chart output')[1] != owner:
        raise ValueError('CHORD_GRID_OUTPUT_IDENTITY')
    with (root / 'COMPLETE.json').open('xb') as target:
        target.write(canonical_json_bytes(receipt))
    return dict(source_semantic_sha256=view['source_semantic_sha256'],
        measures=len(view['measures']), raster=evidence, output_root=str(root))
