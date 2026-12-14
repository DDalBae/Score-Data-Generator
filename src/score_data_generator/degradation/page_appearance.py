"""Paper effects composed in source UV before exactly one geometric sampler."""
from score_data_generator.optics.appearance_policy import normalize_appearance,appearance_roles
from score_data_generator.optics.radiance import linear_rgb
from score_data_generator.optics.validation import seed as validate_seed


def apply_page_appearance(rgb_linear,appearance,*,world_points=None,world_normals=None,
                          camera_position_mm=None,world_tangents=None,paper_size_mm=None,seeds,counters=None,
                          light_observer=None,donor_rgb8=None,show_through_source_binding=None,
                          clean_image_sha256=None,world_surface=None):
    image=linear_rgb(rgb_linear,bound=1.);policy=normalize_appearance(appearance)
    if type(seeds) is not dict or not {'droplets','illumination','sleeve'}<=set(seeds):raise ValueError('OPTICS_APPEARANCE_SEEDS')
    selected={name:validate_seed(seeds[name]) for name in ('droplets','illumination','sleeve')}
    fields={};receipts={}
    if 'print' in policy:
        from score_data_generator.optics.print_policy import print_seed
        from .print_transfer import apply_print
        selected['print'] = print_seed(selected['droplets'])
        if 'print' in seeds and (type(seeds['print']) is not int or seeds['print'] != selected['print']):
            raise ValueError('PRINT_SEED_BINDING')
        image, values, receipt = apply_print(image, policy['print'], seed=selected['print'],
            paper_size_mm=paper_size_mm, counters=counters)
        fields.update(values); receipts['print'] = receipt
    if policy.get('paper_aging') is not None:
        import re
        from score_data_generator.optics.paper_aging_policy import settings, receipt_schema
        from score_data_generator.optics.paper_aging_field import source_fields, source_hashes, apply_losses
        if type(clean_image_sha256) is not str or not re.fullmatch('[a-f0-9]{64}', clean_image_sha256):
            raise ValueError('PAPER_AGING_CLEAN_CONTENT_BINDING')
        size = [image.shape[1], image.shape[0]]
        values = source_fields(size, policy['paper_aging'], paper_size_mm)
        image = apply_losses(image, values)
        fields.update(values)
        receipts['paper_aging'] = {'schema_version': receipt_schema(policy['paper_aging']),
            'policy': policy['paper_aging'], 'source_raster_size': size,
            'paper_size_mm': list(paper_size_mm), 'clean_image_sha256': clean_image_sha256,
            'source_field_sha256': source_hashes(values), 'settings': settings(policy['paper_aging'])}
    if policy.get('paper_base') is not None:
        from score_data_generator.optics.paper_color import source_fields, field_hashes
        size = [image.shape[1], image.shape[0]]
        values = source_fields(size, policy['paper_base'], paper_size_mm)
        image = image.copy()
        for channel, value in enumerate(values.values()):
            image[..., channel] *= 1. - value
        fields.update(values)
        receipts['paper_base'] = {'schema_version': 'source_paper_base_color_v1',
            'policy': policy['paper_base'], 'source_raster_size': size,
            'paper_size_mm': list(paper_size_mm), 'clean_image_sha256': clean_image_sha256,
            'source_field_sha256': field_hashes(values)}
    if policy.get('show_through') is not None:
        import hashlib
        import numpy as np
        from score_data_generator.optics.show_through_field import source_attenuation, apply_to_front
        if donor_rgb8 is None or show_through_source_binding is None:
            raise ValueError('SHOW_THROUGH_DONOR_BINDING_REQUIRED')
        attenuation, settings = source_attenuation(donor_rgb8, policy['show_through'], paper_size_mm)
        image = apply_to_front(image, attenuation)
        fields['show_through_attenuation'] = attenuation
        receipts['show_through'] = {
            'policy': policy['show_through'], 'source_binding': show_through_source_binding,
            'source_raster_size': [attenuation.shape[1], attenuation.shape[0]],
            'paper_size_mm': list(paper_size_mm),
            'source_field_sha256': hashlib.sha256(attenuation.astype('<f4', copy=False).tobytes(order='C')).hexdigest(),
            'settings': settings,
            'scope': 'source_paper_attenuation_proxy_not_donor_glyph_or_visible_ink'}
    elif donor_rgb8 is not None or show_through_source_binding is not None:
        raise ValueError('SHOW_THROUGH_UNEXPECTED_DONOR')
    if policy['droplets'] is not None:
        from .dispersed_droplets import apply_droplets
        if policy['droplets'].get('policy_id') in ('mixed-compact-splatter-v2','area-sampled-compact-splatter-v1'):
            from .splatter_instances import apply_splatter as apply_droplets
        image,values,receipt=apply_droplets(image,policy['droplets'],seed=selected['droplets'],counters=counters)
        fields.update(values);receipts['droplets']=receipt
    if policy.get('liquids') is not None:
        from score_data_generator.materials.episode_field import source_fields,apply_absorption
        if world_surface is None:
            raise ValueError('LIQUID_EPISODE_ACTUAL_SURFACE_REQUIRED')
        values,receipt=source_fields([image.shape[1],image.shape[0]],policy['liquids'],world_surface)
        image=apply_absorption(image,values)
        fields.update(values);receipts['liquids']=receipt
    if policy['illumination'] is not None:
        from .page_illumination import apply_illumination
        illumination_extra={}
        if policy['illumination'].get('policy_id') in ('procedural-shadow-instances-v2','metric-shadow-instances-v1'):
            from .shadow_instances import apply_illumination_v2 as apply_illumination
            if policy['illumination'].get('policy_id')=='metric-shadow-instances-v1':
                illumination_extra['paper_size_mm']=paper_size_mm
        image,values,receipt=apply_illumination(image,policy['illumination'],world_normals=world_normals,
            seed=selected['illumination'],counters=counters,**illumination_extra)
        fields.update(values);receipts['illumination']=receipt
    if policy['sleeve'] is not None:
        from .sleeve_reflection import apply_sleeve
        extra={}
        if policy['sleeve'].get('policy_id')=='thin-sleeve-pose-v2':
            from .sleeve_pose import apply_sleeve_v2 as apply_sleeve
            extra['world_tangents']=world_tangents
            if light_observer is not None:extra['light_observer']=light_observer
        image,values,receipt=apply_sleeve(image,policy['sleeve'],world_points=world_points,world_normals=world_normals,
            camera_position_mm=camera_position_mm,seed=selected['sleeve'],counters=counters,**extra)
        fields.update(values);receipts['sleeve']=receipt
    image=linear_rgb(image)
    return image,fields,{'schema_version':'source_uv_page_appearance_v1','policy':policy,'seeds':selected,
        'source_raster_size':[image.shape[1],image.shape[0]],'frame':'SOURCE_PAPER_UV',
        'roles':appearance_roles(policy),'components':receipts,'linear_radiance_bound':16.,
        'geometric_displacement':'NONE','visible_glyph_ink':'NOT_COMPUTED'}
