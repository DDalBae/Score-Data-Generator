"""Temporal sample joins using existing staff, map and optical array validators."""
from copy import deepcopy
from .contract import require,canonical_digest,digest,MASK_ROLES


def staff_from_visual(visual):
    return {'schema_version':'omr_temporal_staff_truth_v1','page_id':visual['page_id'],
        'coordinate_space':'RASTER_PIXEL','latent_geometry_status':'FINAL_SVG_DERIVED',
        'frames':deepcopy(visual['frames']),'surfaces':deepcopy(visual['surfaces']),
        'notehead_staff_alignment':deepcopy(visual['notes']),
        'visible_staff_ink':{'status':'NOT_COMPUTED'}}


def transported_visual(visual,transform,staff):
    from score_data_generator.geometry.capture_transport import warp_capture_modern_truth
    result=warp_capture_modern_truth(visual,transform)
    result.update(schema_version='omr_local_time_capture_visual_v1',coordinate_frame='DEGRADED_PX',
        surfaces=deepcopy(staff['surfaces']),notes=deepcopy(staff['notehead_staff_alignment']),
        latent_geometry_status='FORWARD_TRANSFORMED_FINAL_SVG_GEOMETRY')
    return result


def validate_sample_payloads(dataset,row,clean,semantic,document,visual,*,decode_images):
    from .local_time_visual import validate_svg_binding
    roles=row['roles'];is_clean=row['sample_id']==row['clean_parent_id']
    staff=dataset.json(roles['staff_truth']);metadata=dataset.json(roles['staff_metadata'])
    observed=dataset.json(roles['visual']);alignment=dataset.json(roles['alignment'])
    transform=dataset.json(roles['transform'])
    expected_staff=staff_from_visual(visual)
    clean_sha=dataset.files[clean['roles']['image']]['sha256']
    require(alignment=={'semantic_sha256':canonical_digest(semantic),'visual_sha256':canonical_digest(visual),
        'note_ids':[r['note_id'] for r in visual['notes']],'rest_ids':[r['event_id'] for r in visual['rests']],
        'coordinate_frame':'CLEAN_PX'},'TEMPORAL_ALIGNMENT')
    require(roles['raw_svg']==clean['roles']['raw_svg'] and roles['final_svg']==clean['roles']['final_svg'],
        'TEMPORAL_CHILD_NATIVE_REFERENCE')
    capture_map=None
    if is_clean:
        require(transform is None and canonical_digest(staff)==canonical_digest(expected_staff)
            and canonical_digest(observed)==canonical_digest(visual),'TEMPORAL_CLEAN_GEOMETRY')
    else:
        from .optical_capture import validate_optical_capture,validate_optical_request
        from score_data_generator.geometry.staff_transport import warp_staff_truth_v3
        require(transform['clean_parent_id']==clean['sample_id'] and transform['clean_image_sha256']==clean_sha
            and transform['composition_id']==row['parent_id'] and transform['split']==row['split']
            and transform['split_family']==row['split_family'] and transform['view_id']==row['view_id']
            and transform['font_id']=='bravura' and transform['page_no']==row['page_no'],'TEMPORAL_CAPTURE_LINEAGE')
        validate_optical_request(transform,{'profile':'single-page-optics-v1','preset':'flat_page','severity':'mild',
            'view':'raw_camera','stratum':'medium'})
        capture_map=validate_optical_capture(transform,staff,return_transform=True,
            _session=getattr(dataset,'session',None),_source_binding=clean_sha)
        wanted_staff=warp_staff_truth_v3(expected_staff,capture_map)
        require(canonical_digest(staff)==canonical_digest(wanted_staff),'TEMPORAL_TRANSPORTED_STAFF')
        require(canonical_digest(observed)==canonical_digest(transported_visual(visual,capture_map,wanted_staff)),
            'TEMPORAL_TRANSPORTED_ALL_GEOMETRY')
    require(metadata['schema_version']=='omr_staff_targets_v3' and metadata['page_id']==row['page_id']
        and metadata['raster_size']==row['raster_size'] and metadata['coordinate_space']==row['coordinate_frame']
        and metadata['training_admitted'] is False and metadata['recognition_prediction'] is False,
        'TEMPORAL_STAFF_TARGET_METADATA')
    require(metadata['staff_instance_count']==len(staff['surfaces']) and metadata['line_instance_count']==5*len(staff['surfaces']),
        'TEMPORAL_STAFF_TARGET_COUNTS')
    require(metadata['payload_sha256']=={k:dataset.files[roles[k]]['sha256'] for k in MASK_ROLES},'TEMPORAL_TARGET_PAYLOAD_BINDING')
    require(metadata['final_svg_sha256']==visual['final_svg_sha256'],'TEMPORAL_TARGET_SVG')
    from score_data_generator.supervision.staff_sources import staff_stroke_sources
    from score_data_generator.rendering.svg_index import SvgIndex
    index=SvgIndex(dataset.payload(clean['roles']['final_svg']),tuple(visual['raster_size']))
    require(canonical_digest(metadata['source_strokes'])==canonical_digest(staff_stroke_sources(index,expected_staff)),
        'TEMPORAL_ACTUAL_STAFF_STROKES')
    if not is_clean:
        require(canonical_digest(metadata['clean_to_degraded_frame'])==canonical_digest(transform['transform'])
            and metadata['clean_target_sha256']=={k:dataset.files[clean['roles'][k]]['sha256'] for k in MASK_ROLES},'TEMPORAL_TARGET_FRAME')
    arrays={}
    import struct
    payloads={k:dataset.payload(roles[k]) for k in ('image',*MASK_ROLES)}
    for key,payload in payloads.items():
        require(payload[:16]==b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR' and len(payload)>=33,'TEMPORAL_PNG_HEADER')
        header=struct.unpack('>IIBBBBB',payload[16:29])
        require(list(header[:2])==row['raster_size'] and header[2:]==(8,2 if key=='image' else 0,0,0,0),'TEMPORAL_PNG_FRAME')
    if decode_images:
        import numpy as np
        from .sample import _array
        arrays={k:_array(payloads[k],'RGB' if k=='image' else 'L',row['raster_size']) for k in ('image',*MASK_ROLES)}
        coverage,overlap,valid=(arrays[k] for k in MASK_ROLES)
        require(np.any(coverage) and all(np.all((a==0)|(a==255)) for a in (overlap,valid))
            and not np.any((overlap!=0)&(coverage==0)) and not np.any((coverage!=0)&(valid==0)),'TEMPORAL_TARGET_ARRAYS')
        require(metadata['pixel_counts']=={'amodal_staff_support':int(np.count_nonzero(coverage)),
            'overlap_ignore':int(np.count_nonzero(overlap)),'sampling_valid':int(np.count_nonzero(valid))},'TEMPORAL_TARGET_ARRAY_COUNTS')
        if not is_clean:
            from .optical_capture import validate_optical_arrays
            appearance={k:_array(dataset.payload(p),'L',row['raster_size']) for k,p in row['appearance'].items()}
            validate_optical_arrays(transform,appearance,valid!=0,_transform=capture_map)
            arrays['appearance']=appearance
            # The selected neutral planar camera is a whole-pixel translation.
            # Compare the actual arrays independently, without calling a raster
            # producer or accepting the saved quality receipt as pixel proof.
            w,h=visual['raster_size'];dx,dy=capture_map.forward(0,0)
            ix,iy=round(dx),round(dy)
            require(abs(dx-ix)<1e-8 and abs(dy-iy)<1e-8 and ix>=0 and iy>=0
                and all(abs(a-b)<1e-8 for x,y in ((w,0),(0,h),(w,h),(w/2,h/2))
                    for a,b in zip(capture_map.forward(x,y),(x+ix,y+iy))),'TEMPORAL_NEUTRAL_PLANAR_TRANSLATION')
            clean_arrays={k:_array(dataset.payload(clean['roles'][k]),'RGB' if k=='image' else 'L',visual['raster_size'])
                for k in ('image',*MASK_ROLES)}
            for key in ('image',*MASK_ROLES):
                center=arrays[key][iy:iy+h,ix:ix+w]
                error=np.abs(center.astype(np.int16)-clean_arrays[key].astype(np.int16))
                require(center.shape==clean_arrays[key].shape and int(error.max())<=(1 if key=='image' else 0),
                    'TEMPORAL_NEUTRAL_PIXEL_REPLAY:'+key)
    return {**row,**arrays,'semantic':semantic,'document':document,'visual':observed,'staff_truth':staff,
        'staff_metadata':metadata,'alignment':alignment,'transform':transform,
        'training_admitted':False,'recognition_prediction':False,'exact_visible_ink':'NOT_COMPUTED'}
