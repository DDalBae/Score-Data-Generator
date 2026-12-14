"""Source/catalog-bound AGE metadata and independent package field/RGB replay.

No capture renderer, producer, native engine, font or original RUN is used.
The narrow RGB proxy replays source multiplication before sampling; it is not
a calibrated paper model or an arbitrary optical-effect reconstruction.
"""
import hashlib
import re

from .contract import canonical_digest, require
from .page_policy import page_size_mm, selected_page_policy
from score_data_generator.optics.paper_aging_policy import (
    ROLES, RGB_MAX_ERROR_LSB, frame, settings, receipt_schema)


def validate_receipt(component, selected, source_size, paper_size_mm):
    require(type(component) is dict and set(component) == {'schema_version', 'policy',
        'source_raster_size', 'paper_size_mm', 'clean_image_sha256', 'source_field_sha256', 'settings'},
        'PAPER_AGING_RECEIPT_SCHEMA')
    physical = frame(source_size, paper_size_mm)
    require(component['schema_version'] == receipt_schema(selected)
        and canonical_digest(component['policy']) == canonical_digest(selected)
        and canonical_digest(component['source_raster_size']) == canonical_digest(source_size)
        and canonical_digest(component['paper_size_mm']) == canonical_digest(physical)
        and canonical_digest(component['settings']) == canonical_digest(settings(selected)),
        'PAPER_AGING_RECEIPT_BINDING')
    hashes = component['source_field_sha256']
    require(type(hashes) is dict and set(hashes) == set(ROLES)
        and all(type(value) is str and re.fullmatch('[a-f0-9]{64}', value)
                for value in [component['clean_image_sha256'], *hashes.values()]),
        'PAPER_AGING_RECEIPT_HASHES')


def source_binding(dataset, clean_row):
    require(clean_row['sample_id'] == clean_row['clean_parent_id']
        and clean_row['variant'] == 'clean' and clean_row['roles']['transform'] is None,
        'PAPER_AGING_SOURCE_NOT_CLEAN')
    parent = dataset.parents.get(clean_row['parent_id'])
    require(parent is not None and clean_row['split'] == parent['split']
        and clean_row['split_family'] == parent['split_family'], 'PAPER_AGING_SOURCE_PARENT')
    physical = page_size_mm(selected_page_policy(parent, clean_row.get('view_id')))
    frame(clean_row['raster_size'], physical)
    return {'clean_sample_id': clean_row['sample_id'],
        'clean_image_sha256': dataset.files[clean_row['roles']['image']]['sha256'],
        'source_raster_size': clean_row['raster_size'], 'paper_size_mm': physical}


def validate_metadata_binding(dataset, row, capture):
    clean = dataset.by_id.get(row['clean_parent_id'])
    require(clean is not None and row['parent_id'] == clean['parent_id']
        and all(row[key] == clean[key] for key in ('split', 'split_family', 'font_id', 'page_id', 'page_no'))
        and row.get('view_id') == clean.get('view_id'), 'PAPER_AGING_CLEAN_PARENT_BINDING')
    binding = source_binding(dataset, clean)
    component = capture['appearance_parameters']['components']['paper_aging']
    require(binding['clean_image_sha256'] == component['clean_image_sha256'] == capture['clean_image_sha256']
        and binding['source_raster_size'] == component['source_raster_size'] == capture['source_frame_size']
        and binding['paper_size_mm'] == component['paper_size_mm'], 'PAPER_AGING_SOURCE_FRAME_BINDING')
    return binding


def decode_clean(dataset, binding):
    import io
    import numpy as np
    from PIL import Image
    from score_data_generator.optics.paper_aging_field import require_neutral_rgb8
    clean = dataset.by_id[binding['clean_sample_id']]
    payload = dataset.payload(clean['roles']['image'])
    require(hashlib.sha256(payload).hexdigest() == binding['clean_image_sha256'],
        'PAPER_AGING_ACTUAL_CLEAN_CONTENT')
    with Image.open(io.BytesIO(payload)) as image:
        require(image.format == 'PNG' and image.mode == 'RGB'
            and list(image.size) == binding['source_raster_size'], 'PAPER_AGING_ACTUAL_CLEAN_FRAME')
        return require_neutral_rgb8(np.array(image), binding['source_raster_size'])


def replay_paper_aging(dataset, row, capture, stored, output_rgb, transform):
    import numpy as np
    from score_data_generator.optics.paper_aging_field import source_fields, source_hashes
    from .field_transport import project_fields

    binding = validate_metadata_binding(dataset, row, capture)
    rgb = decode_clean(dataset, binding)
    policy = capture['optics']['appearance']['paper_aging']
    fields = source_fields(binding['source_raster_size'], policy, binding['paper_size_mm'])
    actual_hashes = source_hashes(fields)
    component = capture['appearance_parameters']['components']['paper_aging']
    require(actual_hashes == component['source_field_sha256'], 'PAPER_AGING_ACTUAL_SOURCE_FIELDS')
    # Independent decode/multiplication/encoding, rather than producer output.
    code = rgb.astype(np.float64) / 255.
    linear = np.where(code <= .04045, code / 12.92, ((code + .055) / 1.055) ** 2.4).astype(np.float32)
    del code, rgb
    for channel, name in enumerate(tuple(ROLES)[1:]):
        linear[..., channel] = linear[..., channel] * (np.float32(1.) - fields[name])
    projected, coverage = project_fields((*fields.values(), linear), transform)
    del fields, linear
    for name, expected in zip(ROLES, projected[:4], strict=True):
        encoded = np.rint(expected * 255).clip(0, 255).astype(np.uint8)
        require(name in stored and np.array_equal(encoded, stored[name]), 'PAPER_AGING_ACTUAL_PROJECTED_FIELD:' + name)
    require(np.array_equal(np.rint(coverage * 255).clip(0, 255).astype(np.uint8), stored['leaf_coverage']),
        'PAPER_AGING_ACTUAL_COVERAGE')
    sampled = projected[4]
    sampled += (1 - coverage)[..., None] * np.asarray((.20, .19, .17), dtype=np.float32)
    final = np.clip(sampled, 0, 1)
    encoded = np.where(final <= .0031308, final * 12.92, 1.055 * final ** (1 / 2.4) - .055)
    encoded = np.rint(encoded * 255).clip(0, 255).astype(np.uint8)
    require(output_rgb.dtype == np.uint8 and output_rgb.shape == encoded.shape, 'PAPER_AGING_FINAL_RGB_FRAME')
    difference = np.abs(output_rgb.astype(np.int16) - encoded.astype(np.int16))
    maximum = [int(v) for v in difference.max(axis=(0, 1))]
    require(max(maximum) <= RGB_MAX_ERROR_LSB, 'PAPER_AGING_FINAL_RGB_PROXY')
    return {'status': 'ACTUAL_FIELD_REPLAYED', 'final_rgb_status': 'FINAL_RGB_PROXY_REPLAYED',
        'clean_sample_id': binding['clean_sample_id'], 'source_field_sha256': actual_hashes,
        'projected_pixels_per_field': int(coverage.size), 'fields_compared': len(ROLES),
        'rgb_pixels_compared': int(coverage.size), 'rgb_max_error_lsb_per_channel': maximum,
        'rgb_ceiling_lsb': RGB_MAX_ERROR_LSB, 'rgb_exact_match': not bool(difference.any()),
        'exact_visible_ink': 'NOT_COMPUTED', 'physical_chemistry_calibration': 'NOT_COMPUTED'}
