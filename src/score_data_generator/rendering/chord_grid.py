"""Render ordered source harmony labels without allocating musical events or staves."""
from xml.etree import ElementTree as ET

from score_data_generator.core.chord_grid import project_chord_grid
from .text_outline import SVG


def chord_grid_svg(score, text_outliner):
    grid = project_chord_grid(score)
    bars = grid['measures']
    columns = min(4, len(bars))
    margin, cell_width = 28, 180
    rows = [bars[i:i + columns] for i in range(0, len(bars), columns)]
    heights = [42 + 34 * max(1, max(len(b['harmonies']) for b in row)) for row in rows]
    width, height = 2 * margin + columns * cell_width, 2 * margin + sum(heights)
    root = ET.Element(SVG + 'svg', dict(width=str(width), height=str(height), viewBox=f'0 0 {width} {height}',
        **{'data-view-kind': 'chord_grid', 'data-source-sha256': grid['source_semantic_sha256']}))
    ET.SubElement(root, SVG + 'rect', dict(x='0', y='0', width=str(width), height=str(height), fill='white'))
    y = margin
    for row, row_height in zip(rows, heights, strict=True):
        for i, bar in enumerate(row):
            x = margin + i * cell_width
            group = ET.SubElement(root, SVG + 'g', {'class': 'chord-grid-measure', 'id': bar['measure_id']})
            ET.SubElement(group, SVG + 'rect', dict(x=str(x), y=str(y), width=str(cell_width),
                height=str(row_height), stroke='black', fill='none'))
            label = ET.SubElement(group, SVG + 'g', {'class': 'mNum'})
            ET.SubElement(label, SVG + 'text', dict(x=str(x + 10), y=str(y + 23),
                **{'font-size': '16'})).text = bar['display_number']
            for j, chord in enumerate(bar['harmonies']):
                owner = ET.SubElement(group, SVG + 'g', {'class': 'harm', 'id': chord['harmony_id']})
                ET.SubElement(owner, SVG + 'text', dict(x=str(x + 10), y=str(y + 53 + 34 * j),
                    **{'font-size': '26'})).text = chord['text']
        y += row_height
    text_outliner.outline(root, text_outliner.qualify_chord_grid(grid))
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)
