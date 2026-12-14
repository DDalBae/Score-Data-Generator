"""Package-only material metadata and independent field/final RGB replay.

Pure policies/planners and bounded transport are shared. Pixel synthesis below
does not import a producer or trust its receipts as expected pixels.
"""
import re

from .contract import canonical_digest, require
from .paper_aging import source_binding, decode_clean
from score_data_generator.optics.paper_material_policy import BASE_ROLES, RGB_MAX_ERROR_LSB, pipeline_order


def _hashes(value, roles):
    require(type(value) is dict and set(value) == set(roles) and all(
        type(v) is str and re.fullmatch('[a-f0-9]{64}', v) for v in value.values()), 'PAPER_MATERIAL_FIELD_HASHES')


def validate_base_receipt(component, selected, source_size, paper_size_mm):
    require(type(component) is dict and set(component) == {'schema_version', 'policy', 'source_raster_size',
        'paper_size_mm', 'clean_image_sha256', 'source_field_sha256'}, 'PAPER_BASE_RECEIPT_SCHEMA')
    require(component['schema_version'] == 'source_paper_base_color_v1'
        and canonical_digest(component['policy']) == canonical_digest(selected)
        and component['source_raster_size'] == source_size and component['paper_size_mm'] == paper_size_mm,
        'PAPER_BASE_RECEIPT_BINDING')
    require(type(component['clean_image_sha256']) is str and re.fullmatch('[a-f0-9]{64}', component['clean_image_sha256']),
        'PAPER_BASE_CLEAN_HASH')
    _hashes(component['source_field_sha256'], BASE_ROLES)


def validate_composition_receipt(capture, paper_size_mm):
    from score_data_generator.optics.appearance_policy import appearance_roles
    from score_data_generator.optics.paper_aging_policy import frame
    policy = capture['optics']
    receipt = capture['appearance_parameters']['composition']
    from score_data_generator.optics.paper_material_policy import supports_show_through_material
    showing = (supports_show_through_material(policy)
        and policy['appearance'].get('show_through') is not None)
    require(type(receipt) is dict and set(receipt) == {'policy', 'clean_image_sha256', 'source_raster_size',
        'paper_size_mm', 'source_field_sha256', 'pipeline_order', 'background'}
        | ({'realization'} if policy['composition']['policy_id']=='paper-material-composition-v3' else set())
        | ({'show_through_source_binding'} if showing else set()), 'PAPER_MATERIAL_RECEIPT_SCHEMA')
    if policy['composition']['policy_id']=='paper-material-composition-v3':
        from score_data_generator.optics.material_recipes import realization_binding
        require(canonical_digest(receipt['realization'])==canonical_digest(realization_binding(policy)),
            'PAPER_MATERIAL_REALIZATION_BINDING')
    frame(capture['source_frame_size'], paper_size_mm)
    require(paper_size_mm == [210., 297.], 'PAPER_MATERIAL_A4_REQUIRED')
    require(canonical_digest(receipt['policy']) == canonical_digest(policy['composition'])
        and receipt['source_raster_size'] == capture['source_frame_size'] and receipt['paper_size_mm'] == paper_size_mm
        and receipt['pipeline_order'] == pipeline_order(policy['appearance'])
        and canonical_digest(receipt['background']) == canonical_digest(policy.get('background')),
        'PAPER_MATERIAL_RECEIPT_BINDING')
    require(type(receipt['clean_image_sha256']) is str and re.fullmatch('[a-f0-9]{64}', receipt['clean_image_sha256']),
        'PAPER_MATERIAL_CLEAN_HASH')
    _hashes(receipt['source_field_sha256'], appearance_roles(policy['appearance']))
    for name in ('paper_aging', 'paper_base'):
        component = capture['appearance_parameters']['components'].get(name)
        if component is not None:
            require(component['clean_image_sha256'] == receipt['clean_image_sha256']
                and all(receipt['source_field_sha256'].get(k) == v for k, v in component['source_field_sha256'].items()),
                'PAPER_MATERIAL_COMPONENT_FIELD_BINDING')
    liquid = capture['appearance_parameters']['components'].get('liquids')
    if liquid is not None:
        require(all(receipt['source_field_sha256'].get(k)==v for k,v in liquid['source_field_sha256'].items()),
            'PAPER_MATERIAL_LIQUID_FIELD_BINDING')
    if showing:
        component = capture['appearance_parameters']['components'].get('show_through')
        require(type(component) is dict
            and receipt['source_field_sha256']['show_through_attenuation'] == component.get('source_field_sha256')
            and canonical_digest(receipt['show_through_source_binding'])
                == canonical_digest(component.get('source_binding'))
                == canonical_digest(capture.get('show_through_source_binding')),
            'PAPER_MATERIAL_SHOW_THROUGH_COMPONENT_BINDING')


def validate_metadata_binding(dataset, row, capture):
    clean = dataset.by_id.get(row['clean_parent_id'])
    require(clean is not None and row['parent_id'] == clean['parent_id'] and all(
        row[k] == clean[k] for k in ('split', 'split_family', 'font_id', 'page_id', 'page_no'))
        and row.get('view_id') == clean.get('view_id'), 'PAPER_MATERIAL_CLEAN_PARENT_BINDING')
    binding = source_binding(dataset, clean)
    validate_composition_receipt(capture, binding['paper_size_mm'])
    receipt = capture['appearance_parameters']['composition']
    require(binding['clean_image_sha256'] == receipt['clean_image_sha256'] == capture['clean_image_sha256']
        and binding['source_raster_size'] == receipt['source_raster_size'], 'PAPER_MATERIAL_ACTUAL_CLEAN_BINDING')
    return binding


def _density(linear, policy):
    import numpy as np
    from score_data_generator.optics.print_policy import ROLES, MAX_TILE
    h, w = linear.shape[:2]
    fields = {name: np.zeros((h, w), np.float32) for name in ROLES}
    if not policy['strength'] or not policy['density_loss']:
        return linear, fields
    output = np.empty_like(linear)
    for y in range(0, h, MAX_TILE):
        for x in range(0, w, MAX_TILE):
            part = np.s_[y:y+MAX_TILE, x:x+MAX_TILE]
            original = linear[part]
            ink = np.float32(1.) - original
            changed = np.clip(original + np.float32(policy['strength']) * (
                ink - ink * np.float32(1. - policy['density_loss'])), 0, 1)
            output[part] = changed
            difference = changed - original
            fields['print_lost_ink'][part] = np.maximum(difference.max(axis=2), 0)
            fields['print_added_ink'][part] = np.maximum(-difference.min(axis=2), 0)
    return output, fields


def _coffee(linear, policy, seed):
    import math
    import numpy as np
    from score_data_generator.optics.droplets import plan_droplets
    from score_data_generator.optics.appearance_policy import DROPLET_ROLES
    h, w = linear.shape[:2]
    fields = {name: np.zeros((h, w), np.float32) for name in DROPLET_ROLES}
    color = np.asarray((.31, .14, .047), np.float32)
    # Every planned absorption multiplies the current material, including
    # overlaps. Cumulative scalar opacity cannot replace this ordered product.
    for drop in plan_droplets(policy, seed=seed, source_size=[w, h]):
        box = drop['support_box_uv']
        x0, y0 = max(0, math.floor(box[0]*w)), max(0, math.floor(box[1]*h))
        x1, y1 = min(w, math.ceil(box[2]*w)), min(h, math.ceil(box[3]*h))
        cx, cy = drop['center_uv']; rx, ry = drop['radius_uv']
        q = (((np.arange(x0, x1)+.5)/w-cx)/rx)[None, :]**2 + (((np.arange(y0, y1)+.5)/h-cy)/ry)[:, None]**2
        inside = q < 1; q = np.minimum(q, 1)
        support = ((1-q)**2*(1+2*q)*inside*policy['strength']).astype(np.float32)
        rim = (729/16*q**4*(1-q)**2*inside*policy['drying_fraction']*policy['strength']).astype(np.float32)
        alpha = np.minimum(1, policy['concentration']*(.45*support+.55*rim)).astype(np.float32)
        region = np.s_[y0:y1, x0:x1]
        linear[region] *= (1-alpha[..., None]) + alpha[..., None]*color
        opacity = fields['droplet_pigment_opacity'][region]
        opacity[:] = 1-(1-opacity)*(1-alpha)
        for name, value in (('droplet_union_support', np.maximum(support, rim)),
                ('droplet_drying_rim', rim), ('droplet_moisture', support*policy['moisture'])):
            np.maximum(fields[name][region], value, out=fields[name][region])
    return linear, fields


def source_material(rgb, optics, paper_size_mm, seeds, *, surface=None, liquid_receipt=None,
                    liquid_observer=None, donor_rgb8=None):
    """Independent fixed-order source computation, before any geometry sampling."""
    import numpy as np
    from score_data_generator.optics.policy import normalize_optics
    from score_data_generator.optics.paper_aging_field import require_neutral_rgb8
    policy = normalize_optics(optics)
    require('composition' in policy, 'PAPER_MATERIAL_COMPOSITION_REQUIRED')
    size = [rgb.shape[1], rgb.shape[0]]
    require_neutral_rgb8(rgb, size)
    code = rgb.astype(np.float64)/255.
    linear = np.where(code <= .04045, code/12.92, ((code+.055)/1.055)**2.4).astype(np.float32)
    appearance = policy['appearance']; fields = {}
    if appearance.get('print') is not None:
        linear, values = _density(linear, appearance['print']); fields.update(values)
    if appearance.get('paper_aging') is not None:
        from score_data_generator.optics.paper_aging_field import source_fields
        from score_data_generator.optics.paper_aging_policy import ROLES
        values = source_fields(size, appearance['paper_aging'], paper_size_mm)
        for channel, name in enumerate(tuple(ROLES)[1:]):
            linear[..., channel] *= np.float32(1.) - values[name]
        fields.update(values)
    if appearance.get('paper_base') is not None:
        from score_data_generator.optics.paper_color import source_fields
        values = source_fields(size, appearance['paper_base'], paper_size_mm)
        for channel, name in enumerate(BASE_ROLES):
            linear[..., channel] *= np.float32(1.) - values[name]
        fields.update(values)
    if appearance.get('show_through') is not None:
        from score_data_generator.optics.show_through_field import source_attenuation, apply_to_front
        require(donor_rgb8 is not None, 'PAPER_MATERIAL_SHOW_THROUGH_DONOR_REQUIRED')
        require_neutral_rgb8(donor_rgb8, size)
        attenuation, _ = source_attenuation(donor_rgb8, appearance['show_through'], paper_size_mm)
        linear = apply_to_front(linear, attenuation)
        fields['show_through_attenuation'] = attenuation
    else:
        require(donor_rgb8 is None, 'PAPER_MATERIAL_SHOW_THROUGH_UNREQUESTED_DONOR')
    if appearance['droplets'] is not None:
        linear, values = _coffee(linear, appearance['droplets'], seeds['droplets']); fields.update(values)
    if appearance.get('liquids') is not None:
        from score_data_generator.materials.episode_field import source_fields
        require(surface is not None,'PAPER_MATERIAL_ACTUAL_SURFACE_REQUIRED')
        values,actual = source_fields(size,appearance['liquids'],surface,observe_tile=liquid_observer)
        if liquid_receipt is not None:
            require(canonical_digest(actual)==canonical_digest(liquid_receipt),'LIQUID_ACTUAL_FIELD_OBSERVATIONS')
        for channel,color in enumerate(('red','green','blue')):
            linear[...,channel] *= np.float32(1)-values['liquid_'+color+'_loss']
        fields.update(values)
    if appearance['illumination'] is not None:
        from score_data_generator.optics.illumination_field import illumination_fields
        selected=appearance['illumination'];h,w=linear.shape[:2]
        if selected['strength']:
            require(surface is not None,'PAPER_MATERIAL_ACTUAL_SURFACE_REQUIRED')
            _,normal=surface.frame_uv_arrays((np.arange(w,dtype=np.float64)[None,:]+.5)/w,
                (np.arange(h,dtype=np.float64)[:,None]+.5)/h)
            visibility,gain=illumination_fields(selected,np.asarray(normal,np.float32),(h,w))
            linear=(linear*gain[...,None]).astype(np.float32)
            fields.update(illumination_direct_visibility=visibility.astype(np.float32),illumination_gain_over_two=(gain/2).astype(np.float32))
        else:
            fields.update(illumination_direct_visibility=np.ones((h,w),np.float32),illumination_gain_over_two=np.full((h,w),.5,np.float32))
    return linear, fields


def replay_material(dataset, row, capture, stored, output_rgb, transform):
    import numpy as np
    from score_data_generator.optics.paper_color import field_hashes, background_linear
    from .field_transport import project_fields
    binding = validate_metadata_binding(dataset, row, capture)
    rgb = decode_clean(dataset, binding)
    composition_id = capture['optics']['composition']['policy_id']
    from score_data_generator.optics.paper_material_policy import (POLICY_SHOW_THROUGH_CORNER,
        supports_show_through_material)
    donor_rgb8 = None
    donor_binding = None
    if (supports_show_through_material(capture['optics'])
            and capture['optics']['appearance'].get('show_through') is not None):
        from .show_through import validate_metadata_binding as validate_donor_binding
        donor_binding = validate_donor_binding(dataset, row, capture)
        donor_clean = dataset.by_id[donor_binding['clean_sample_id']]
        donor_source = source_binding(dataset, donor_clean)
        require(donor_source['clean_image_sha256'] == donor_binding['clean_image_sha256']
            and donor_source['source_raster_size'] == donor_binding['raster_size']
            and donor_source['paper_size_mm'] == donor_binding['paper_size_mm'],
            'PAPER_MATERIAL_SHOW_THROUGH_DONOR_FRAME')
        donor_rgb8 = decode_clean(dataset, donor_source)
    runoff = composition_id == 'paper-material-composition-runoff-v1'
    staff = staff_band = path_observer = None
    if runoff:
        from .material_observation import source_staff_band as make_staff_band, SourcePathStaffObserver

        clean = dataset.by_id[binding['clean_sample_id']]
        staff_data = dataset.json(clean['roles']['staff_truth'])
        staff = staff_data.get('staff_truth', staff_data)
        staff_band = make_staff_band(staff, binding['source_raster_size'])
        path_observer = SourcePathStaffObserver(staff_band)
    linear, fields = source_material(rgb, capture['optics'], binding['paper_size_mm'], capture['component_seeds'],
        surface=transform.surface,liquid_receipt=capture['appearance_parameters']['components'].get('liquids'),
        liquid_observer=path_observer, donor_rgb8=donor_rgb8)
    del donor_rgb8
    hashes = field_hashes(fields)
    require(hashes == capture['appearance_parameters']['composition']['source_field_sha256'],
        'PAPER_MATERIAL_ACTUAL_SOURCE_FIELDS')
    observations = {}
    if composition_id in ('paper-material-composition-v3', 'paper-material-composition-runoff-v1'):
        from .material_observation import source_staff_intersection
        if staff is None:
            clean = dataset.by_id[binding['clean_sample_id']]
            staff_data = dataset.json(clean['roles']['staff_truth'])
            staff = staff_data.get('staff_truth', staff_data)
        observations['source_staff_observation'] = source_staff_intersection(
            staff, binding['source_raster_size'], fields, staff_band=staff_band)
        if runoff:
            observations['source_path_only_staff_observation'] = path_observer.result()
    del rgb
    # Preserve the shared portable transport's eight-array ceiling. No new
    # sampler or algebraic product of separately sampled fields is introduced.
    names = tuple(fields)
    for start in range(0, len(names), 8):
        selected = names[start:start+8]
        projected, coverage = project_fields(tuple(fields[name] for name in selected), transform)
        for name, expected in zip(selected, projected, strict=True):
            encoded = np.rint(expected*255).clip(0, 255).astype(np.uint8)
            require(name in stored and np.array_equal(encoded, stored[name]), 'PAPER_MATERIAL_ACTUAL_PROJECTED_FIELD:'+name)
        del projected
    del fields
    (sampled,), coverage = project_fields((linear,), transform)
    require(np.array_equal(np.rint(coverage*255).clip(0,255).astype(np.uint8), stored['leaf_coverage']),
        'PAPER_MATERIAL_ACTUAL_COVERAGE')
    # sampled already contains coverage: multiply only the outside background.
    sampled += (1-coverage)[..., None]*background_linear(capture['optics'].get('background'))
    scalar_replay = {}
    if composition_id == POLICY_SHOW_THROUGH_CORNER:
        # This closed policy has no lens or active sensor effect. Reconstruct
        # the existing logical-grid integration after the single shared map,
        # including its preclip saturation diagnostic, from package bytes.
        from score_data_generator.optics.filters import sensor_integrate

        signal = sensor_integrate(sampled, [transform.width, transform.height])
        saturation = np.any(signal >= 1, axis=2).astype(np.uint8) * 255
        require('sensor_saturation' in stored
            and np.array_equal(saturation, stored['sensor_saturation']),
            'PAPER_MATERIAL_ACTUAL_SENSOR_SATURATION')
        scalar_replay = {'scalar_max_error_lsb': {
            **{name: 0 for name in names}, 'leaf_coverage': 0, 'sensor_saturation': 0},
            'scalar_ceiling_lsb': 0}
        final = np.clip(signal, 0, 1).astype(np.float32)
    else:
        final = np.clip(sampled, 0, 1)
    encoded = np.where(final <= .0031308, final*12.92, 1.055*final**(1/2.4)-.055)
    encoded = np.rint(encoded*255).clip(0,255).astype(np.uint8)
    require(output_rgb.dtype == np.uint8 and output_rgb.shape == encoded.shape, 'PAPER_MATERIAL_FINAL_RGB_FRAME')
    difference = np.abs(output_rgb.astype(np.int16)-encoded.astype(np.int16))
    maximum = [int(v) for v in difference.max(axis=(0,1))]
    require(max(maximum) <= RGB_MAX_ERROR_LSB, 'PAPER_MATERIAL_FINAL_RGB_PROXY')
    return {'status':'ACTUAL_FIELD_REPLAYED', 'final_rgb_status':'FINAL_RGB_PROXY_REPLAYED',
        'clean_sample_id':binding['clean_sample_id'], 'source_field_sha256':hashes,
        'projected_pixels_per_field':int(coverage.size), 'fields_compared':len(names),
        'rgb_pixels_compared':int(coverage.size), 'rgb_max_error_lsb_per_channel':maximum,
        'rgb_ceiling_lsb':RGB_MAX_ERROR_LSB, 'rgb_exact_match':not bool(difference.any()),
        **scalar_replay,
        'exact_visible_ink':'NOT_COMPUTED', 'physical_chemistry_calibration':'NOT_COMPUTED',
        **({'donor_clean_sample_id':donor_binding['clean_sample_id']} if donor_binding is not None else {}),
        **observations}
