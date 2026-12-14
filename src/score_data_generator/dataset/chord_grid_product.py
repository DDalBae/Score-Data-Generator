"""A staffless chord chart is a source-bound supplement to its complete lead sheet."""
from __future__ import annotations

import io
import math
from xml.etree import ElementTree as ET

from .contract import canonical_digest, digest, read_file, require, root_directory

GRID_PACKAGE = 'sdg_portable_chord_grid_dataset'
# Both images explicitly use the same three masks under the neutral identity map.
FILES = {'view': 'view.json', 'geometry': 'geometry.json', 'svg': 'final.svg',
    'image': 'clean.png', 'neutral_image': 'neutral.png', 'amodal_staff_coverage': 'coverage.png',
    'overlap_ignore': 'overlap.png', 'sampling_valid_mask': 'valid.png'}
MEDIA = {'json': 'application/json', 'svg': 'image/svg+xml', 'png': 'image/png'}


def _roles(parent_id):
    return {role: f'samples/{parent_id}/chord_grid/{name}' for role, name in FILES.items()}


def collect_products(source, selection):
    require(type(selection) is dict and selection, 'CHORD_GRID_SELECTION')
    parents = {p['parent_id']: p for p in source.parents}
    require(set(selection) <= set(parents), 'CHORD_GRID_PARENT_SELECTION')
    assets, charts = {}, []
    for parent_id, root in selection.items():
        root = root_directory(root)
        parent = parents[parent_id]
        require(parent['family'] == 'lead_sheet', 'CHORD_GRID_PARENT_FAMILY')
        from score_data_generator.contracts.json_codec import parse_json_strict
        receipt = parse_json_strict(read_file(root, 'COMPLETE.json', max_bytes=64*1024, single_link=True))
        source_hash = canonical_digest(parse_json_strict(source.read_payload(parent['semantic'])))
        require(type(receipt) is dict and set(receipt) == {'kind', 'source_semantic_sha256', 'files'}
            and receipt['kind'] == 'staffless_chord_grid_product' and receipt['source_semantic_sha256'] == source_hash
            and type(receipt['files']) is dict and set(receipt['files']) == set(FILES.values()),
            'CHORD_GRID_COMPLETE_BINDING')
        roles = _roles(parent_id)
        for role, name in FILES.items():
            payload = read_file(root, name, single_link=True)
            path = roles[role]
            require(path not in source.files and path not in assets, 'CHORD_GRID_PATH_COLLISION')
            measured = {'size_bytes': len(payload), 'sha256': digest(payload)}
            require(measured == receipt['files'][name], 'CHORD_GRID_COMPLETE_CONTENT')
            assets[path] = (root, name, dict(path=path, **measured, media_type=MEDIA[name.rsplit('.', 1)[-1]]))
        charts.append(dict(parent_id=parent_id, split=parent['split'], roles=roles))
    return assets, charts


def validate_links(charts, parents, files):
    require(type(charts) is list and charts and len(charts) <= len(parents), 'CHORD_GRID_LIST')
    references, seen = set(), set()
    for entry in charts:
        require(type(entry) is dict and set(entry) == {'parent_id', 'split', 'roles'}, 'CHORD_GRID_SCHEMA')
        parent = parents.get(entry['parent_id'])
        require(parent and parent['family'] == 'lead_sheet' and parent['split'] == entry['split']
            and entry['parent_id'] not in seen, 'CHORD_GRID_PARENT')
        require(entry['roles'] == _roles(entry['parent_id']), 'CHORD_GRID_MEMBERSHIP')
        seen.add(entry['parent_id'])
        for role, path in entry['roles'].items():
            require(path in files and files[path]['media_type'] == MEDIA[FILES[role].rsplit('.', 1)[-1]],
                'CHORD_GRID_ROLE_MEDIA')
            references.add(path)
    return references


def counts(charts):
    return {'chord_grid_clean_images': len(charts), 'chord_grid_neutral_children': len(charts),
        'chord_grid_mask_bindings': len(charts) * 6}


def _image(payload, mode, size):
    from PIL import Image
    with Image.open(io.BytesIO(payload)) as image:
        require(image.format == 'PNG' and image.mode == mode and list(image.size) == size,
            'CHORD_GRID_RASTER_FRAME')
        image.load()
        return image.copy()


def observed_geometry(svg_bytes, image):
    """Read actual outlined labels, bar frames and nonwhite pixel envelopes."""
    from PIL import ImageChops
    root = ET.fromstring(svg_bytes)
    width, height = image.size
    require(root.get('viewBox') == f'0 0 {width} {height}' and root.get('width') == str(width)
        and root.get('height') == str(height), 'CHORD_GRID_FRAME_SIZE')
    gray = image.convert('L')
    cells = []
    for bar in (e for e in root if e.get('class') == 'chord-grid-measure'):
        frame = bar[0]
        x, y, w, h = [int(frame.attrib[k]) for k in ('x','y','width','height')]
        require(0 <= x < x+w <= width and 0 <= y < y+h <= height, 'CHORD_GRID_BAR_BOX')
        blocks = [g for g in bar if g.get('class') in ('mNum', 'harm')]
        bases = [tuple(map(float, g[0].attrib['data-baseline'].split())) for g in blocks]
        require(all(len(b) == 4 and all(math.isfinite(n) for n in b) and x < b[0] <= b[2] < x+w
            and b[1] == b[3] and y < b[1] < y+h for b in bases)
            and all(a[1] < b[1] for a, b in zip(bases, bases[1:])), 'CHORD_GRID_BASELINES')
        labels = []
        for i, (group, baseline) in enumerate(zip(blocks, bases, strict=True)):
            # Outlined letters ascend from their baselines; use the prior
            # label's complete descent to separate consecutive ink regions.
            low = y+2 if i == 0 else math.ceil(bases[i-1][1]+5)
            high = y+h-2 if i+1 == len(blocks) else math.ceil(baseline[1]+5)
            require(y < low < high < y+h, 'CHORD_GRID_INK_LANE')
            left = x + 2
            box = ImageChops.invert(gray.crop((left, low, x+w-2, high))).getbbox()
            require(box is not None, 'CHORD_GRID_EMPTY_LABEL_INK')
            a,b,c,d = box
            labels.append(dict(owner_id=group.get('id', bar.get('id')), text=group[0].attrib['data-text'],
                bbox_xyxy=[left+a,low+b,left+c,low+d]))
        cells.append(dict(measure_id=bar.attrib['id'], box_xyxy=[x,y,x+w,y+h], labels=labels))
    return dict(raster_size=[width,height], cells=cells, staff_surfaces=[])


def load_grid(dataset, entry, *, decode_images=True):
    from .chord_grid import validate_chord_grid
    roles = entry['roles']
    source = dataset.json(dataset.parents[entry['parent_id']]['semantic'])
    view, geometry = dataset.json(roles['view']), dataset.json(roles['geometry'])
    svg = dataset.payload(roles['svg'])
    validate_chord_grid(source, view, svg)
    require(type(geometry) is dict and set(geometry) == {'source_semantic_sha256', 'clean', 'neutral'},
        'CHORD_GRID_GEOMETRY')
    clean = geometry['clean']
    size = clean.get('raster_size')
    require(geometry['source_semantic_sha256'] == canonical_digest(source)
        and set(clean) == {'raster_size','cells','staff_surfaces'} and clean['staff_surfaces'] == []
        and type(size) is list and len(size) == 2 and all(type(n) is int and n > 0 for n in size)
        and size[0]*size[1] <= dataset.max_image_pixels, 'CHORD_GRID_GEOMETRY_FRAME')
    require(geometry['neutral'] == dict(transform='identity', frame='CHILD_PX',
        clean_geometry_sha256=canonical_digest(clean), cells=clean['cells'], staff_surfaces=[]),
        'CHORD_GRID_NEUTRAL_GEOMETRY')
    require(dataset.files[roles['neutral_image']]['sha256'] == dataset.files[roles['image']]['sha256'],
        'CHORD_GRID_NEUTRAL_PIXELS')
    if decode_images:
        clean_bytes = dataset.payload(roles['image'])
        require(clean_bytes == dataset.payload(roles['neutral_image']), 'CHORD_GRID_NEUTRAL_PIXELS')
        image = _image(clean_bytes, 'RGB', size)
        require(clean == observed_geometry(svg, image), 'CHORD_GRID_ACTUAL_LABEL_GEOMETRY')
        for role, pixel in (('amodal_staff_coverage', 0), ('overlap_ignore', 0), ('sampling_valid_mask', 255)):
            mask = _image(dataset.payload(roles[role]), 'L', size)
            require(mask.getextrema() == (pixel,pixel), 'CHORD_GRID_MASK_SEMANTICS')
    return {'view': view, 'geometry': geometry}
