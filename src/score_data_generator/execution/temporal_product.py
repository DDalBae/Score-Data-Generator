"""Qualify existing common-renderer temporal documents and make neutral children.

The source is stored once; documents and pages refer to it. This owner does not
compose or render, and cannot turn an incomplete document set into acceptance.
"""
from pathlib import Path
from score_data_generator.contracts import canonical_json_bytes,canonical_sha256
from score_data_generator.dataset.contract import read_file,require,digest
from score_data_generator.filesystem.safety import validate_external_root
from score_data_generator.filesystem.locations import protected_output_roots
from score_data_generator.filesystem.records import safe_mkdir_chain
from score_data_generator.filesystem.operation_lock import operation_lock


def assemble_temporal_product(request,score,documents,output,*,max_payload_bytes,resource_binding):
    from score_data_generator.dataset.temporal_product import TemporalRunSource,validate_request,SOURCE_KIND,load_sample
    from score_data_generator.dataset.temporal_sample import staff_from_visual,transported_visual
    from score_data_generator.dataset.local_time_mei import validate_mei
    from score_data_generator.dataset.local_time_visual import validate_observation
    from score_data_generator.visual.extraction import extract_visual
    from score_data_generator.rendering.svg_index import SvgIndex
    from score_data_generator.supervision.staff_targets import clean_staff_targets,transform_staff_targets
    from score_data_generator.degradation.capture import compile_capture,render_capture
    from score_data_generator.degradation.sampling_context import CaptureSamplingContext
    from score_data_generator.geometry.staff_transport import warp_staff_truth_v3
    validate_request(request,score.as_mapping())
    require(type(max_payload_bytes) is int and 0<max_payload_bytes<=128*1024**2,'TEMPORAL_PAYLOAD_LIMIT')
    expected=[tuple(p.part_id for p in score.parts),*([(p.part_id,) for p in score.parts] if len(score.parts)>1 else [])]
    require([d['engraving'].temporal_document.selected_part_ids for d in documents]==expected,'TEMPORAL_COMPLETE_PARENT_REQUIRED')
    for doc in documents:
        doc['engraving'].validate(score)
        validate_mei(score.as_mapping(),doc['engraving'].as_mapping(),doc['mei'])
        require(len(doc['pages'])==doc['engraving'].page_count,'TEMPORAL_PRINT_PAGE_COUNT')
        require(doc['provider']['all_primary_only'] is True and doc['provider']['ambiguous_use_count']==0,
            'TEMPORAL_NATIVE_PROVIDER')
    protected=[*protected_output_roots(Path(__file__).resolve().parents[3]),*(Path(p['root']) for d in documents for p in d['pages'])]
    output=validate_external_root(Path(output),protected)
    require(not output.exists(),'TEMPORAL_OUTPUT_EXISTS')
    safe_mkdir_chain(output.parent)
    with operation_lock(output,'run',protected=protected):
        output.mkdir();files={};rows=[];docrows=[];total=0
        def put(path,payload,media):
            nonlocal total
            require(path not in files,'TEMPORAL_DUPLICATE_OUTPUT')
            total+=len(payload);require(total<=max_payload_bytes,'TEMPORAL_PAYLOAD_BUDGET')
            destination=output/path;safe_mkdir_chain(destination.parent)
            with destination.open('xb') as stream:stream.write(payload)
            files[path]={'path':path,'sha256':digest(payload),'size_bytes':len(payload),'media_type':media}
            return path
        def record(path,value):return put(path,canonical_json_bytes(value),'application/json')
        semantic=record('source/semantic.json',score.as_mapping());raw_request=record('source/request.json',request)
        for number,doc in enumerate(documents):
            view='full_score' if number==0 else f'part_{number:03d}'
            base='documents/'+view
            docrows.append({'view_id':view,'engraving':record(base+'/engraving.json',doc['engraving'].as_mapping()),
                'mei':put(base+'/score.mei',doc['mei'],'application/mei+xml'),
                'provider':record(base+'/provider.json',doc['provider']),
                'producer_binding':record(base+'/producer.json',doc['producer_binding']),
                'pages':list(range(1,doc['engraving'].page_count+1))})
            for n,page in enumerate(doc['pages'],1):
                raw=read_file(Path(page['root']),page['raw_svg'],single_link=True)
                svg=read_file(Path(page['root']),page['final_svg'],single_link=True)
                png=read_file(Path(page['root']),page['png'],single_link=True)
                require({k:digest(data) for k,data in (('raw_svg',raw),('final_svg',svg),('png',png))}==page['sha256'],
                    'TEMPORAL_RENDER_CHANGED_AFTER_FREEZE')
                index=SvgIndex(svg,(840,1188));visual=extract_visual(index,score,doc['engraving'],n)
                validate_observation(score.as_mapping(),doc['engraving'].as_mapping(),visual)
                staff=staff_from_visual(visual);targets=clean_staff_targets(index,staff)
                prefix=base+f'/page_{n:03d}'
                raw_path=put(prefix+'/raw.svg',raw,'image/svg+xml');svg_path=put(prefix+'/final.svg',svg,'image/svg+xml')
                alignment=record(prefix+'/alignment.json',{'semantic_sha256':score.semantic_sha256,
                    'visual_sha256':canonical_sha256(visual),'note_ids':[r['note_id'] for r in visual['notes']],
                    'rest_ids':[r['event_id'] for r in visual['rests']],'coordinate_frame':'CLEAN_PX'})
                clean_id=score.score_id+'.'+view+f'.p{n:03d}.'+canonical_sha256(doc['engraving'].as_mapping())[:12]
                def add_sample(variant,pixels,v,s,t,transform,appearance):
                    path=prefix+'/'+variant
                    roles={'image':put(path+'/page.png',pixels,'image/png'),'visual':record(path+'/visual.json',v),
                        'staff_truth':record(path+'/staff.json',s),'staff_metadata':record(path+'/targets.json',t.metadata),
                        'transform':record(path+'/transform.json',transform),'alignment':alignment,'raw_svg':raw_path,'final_svg':svg_path}
                    for role in ('amodal_staff_coverage','overlap_ignore','sampling_valid_mask'):
                        roles[role]=put(path+'/'+role+'.png',getattr(t,role+'_png'),'image/png')
                    appearances={k:put(path+'/appearance/'+k+'.png',value,'image/png') for k,value in appearance.items()}
                    rows.append({'sample_id':clean_id if variant=='clean' else clean_id+'.flat-control','clean_parent_id':clean_id,
                        'parent_id':score.score_id,'view_id':view,'split':score.split,'split_family':score.score_id,'font_id':'bravura',
                        'page_no':n,'page_id':visual['page_id'],'variant':variant,'coordinate_frame':'CLEAN_PX' if variant=='clean' else 'DEGRADED_PX',
                        'raster_size':t.metadata['raster_size'],'roles':roles,'appearance':appearances})
                add_sample('clean',png,visual,staff,targets,None,{})
                seed=int(canonical_sha256({'clean_id':clean_id,'capture_id':'flat-control'})[:16],16) % 2**63
                context=CaptureSamplingContext()
                spec=compile_capture('flat_page','mild',seed,840,1188,visual['staff_space_px'],profile='single-page-optics-v1',
                    stratum='medium',view='raw_camera',context=context)
                captured=render_capture(png,spec,context=context)
                mapped_staff=warp_staff_truth_v3(staff,spec.map())
                mapped_visual=transported_visual(visual,spec.map(),mapped_staff)
                mapped_targets=transform_staff_targets(targets,spec.map(),context=context)
                require(mapped_targets.sampling_valid_mask_png==captured.valid_mask_png,'TEMPORAL_CAPTURE_SAMPLING_FRAME')
                metadata={**captured.metadata,'clean_parent_id':clean_id,'composition_id':score.score_id,'split_family':score.score_id,
                    'split':score.split,'view_id':view,'font_id':'bravura','page_no':n,'clean_image_sha256':digest(png),
                    'resource_binding':resource_binding,'paired_font_nuisance_seed':seed}
                add_sample('flat_page',captured.png_bytes,mapped_visual,mapped_staff,mapped_targets,metadata,captured.support_pngs)
        record_value={'schema_version':'omr_temporal_run_v1','status':'SOURCE_BOUND_PRODUCT',
            'parents':[{'parent_id':score.score_id,'semantic':semantic,'request':raw_request,'seed':score.seed,'split':score.split,'documents':docrows}],
            'rows':rows,'files':[files[k] for k in sorted(files)]}
        record_value['record_sha256']=canonical_sha256(record_value)
        record_value['source']={'kind':SOURCE_KIND,'record_sha256':record_value['record_sha256'],'selected_parent_count':1,
            'algorithm_id':'local-time-documents-v1'}
        with (output/'TEMPORAL_CANDIDATE.json').open('xb') as stream:stream.write(canonical_json_bytes(record_value))
        candidate=TemporalRunSource(output,_record=record_value)
        for row in rows:load_sample(candidate,row,decode_images=True)
        with (output/'TEMPORAL_RUN.json').open('xb') as stream:stream.write(canonical_json_bytes(record_value))
        return {'status':'SOURCE_BOUND_PRODUCT','parents':1,'clean':len(rows)//2,'samples':len(rows),'masks':3*len(rows),
            'payload_bytes':total,'record_sha256':record_value['record_sha256']}
