"""Explicit temporal-source adapter for the existing portable Dataset engine.

Archive storage, locks, payload hashing, bounded sessions and lazy PNG arrays
remain common. Musical local bars are never converted to global measures.
"""
from copy import deepcopy
from .contract import (DEFINITIONS,MASK_ROLES,ROW_ROLES,require,read_file,read_json,
    root_directory,canonical_digest,digest,validate_descriptor)

SOURCE_KIND='accepted_temporal_documents_v1'
PACKAGE_SCHEMA='omr_portable_temporal_dataset_v1'
ROLE_DEFINITIONS={**DEFINITIONS,'final_svg':'actual finalized source-bound SVG geometry',
    'raw_svg':'preserved native SVG before common finalization'}
ROLES=ROW_ROLES|{'final_svg','raw_svg'}


def validate_origin(source,parents):
    require(type(source) is dict and set(source)=={'kind','record_sha256','selected_parent_count','algorithm_id'}
        and source['kind']==SOURCE_KIND and source['algorithm_id']=='local-time-documents-v1'
        and source['selected_parent_count']==len(parents)==1,'TEMPORAL_SOURCE_ORIGIN')
    require(type(source['record_sha256']) is str and len(source['record_sha256'])==64,'TEMPORAL_RECORD_DIGEST')


def validate_request(request,semantic):
    from score_data_generator.notation.local_time import normalize
    from score_data_generator.core.temporal_codec import decode
    from score_data_generator.core.wire import _wire_value
    from fractions import Fraction
    from .local_time import validate_source
    validate_source(semantic);score=decode(semantic,validate=False)
    require(set(request)=={'family','seed','split','temporal_domain'},'TEMPORAL_REQUEST_FIELDS')
    selected=normalize(request['temporal_domain']);key=canonical_digest(request)
    require(score.score_id==score.document_id=='localtime-'+key[:24] and score.input_plan_id=='local-request-'+key
        and (score.seed,score.family,score.split)==(request['seed'],request['family'],request['split']),
        'TEMPORAL_REQUEST_SOURCE_IDENTITY')
    domain=score.temporal_domain
    if selected['policy_id']=='part-clock-local-bars-v1':
        from score_data_generator.core.wire import json_value
        require(domain.policy_id==selected['policy_id'] and domain.origin.source_sha256==selected['origin_source_sha256']
            and all(canonical_digest(selected[k])==canonical_digest(json_value(getattr(domain,k)))
                for k in ('time_controls','ramps','sync_seconds')),'PART_CLOCK_REQUEST_SOURCE_CONTEXT')
        return score
    if selected['policy_id']=='metrical-free-metrical-v1':
        require(domain.policy_id==selected['policy_id'] and domain.quarter_bpm==selected['quarter_bpm']
            and (domain.tempo_beat_unit,domain.tempo_beat_dots)==(selected['tempo_beat_unit'],selected['tempo_beat_dots'])
            and (score.family=='piano_grand_staff')==(selected['solo_role']=='right_hand_melody')
            and all([b.meter_count,b.meter_unit]==selected['meter'] and list(b.beat_groups)==selected['groups']
                for b in domain.local_bars),'CADENZA_REQUEST_SOURCE_CONTEXT')
        return score
    require(domain.quarter_bpm==selected['quarter_bpm'] and len(domain.regions)==selected['span_count']
        and all(r.duration==_wire_value(Fraction,selected['span_duration'],'duration') for r in domain.regions),
        'TEMPORAL_REQUEST_SPAN')
    for part,row in zip(score.parts,selected['parts']):
        bars=[b for b in domain.local_bars if b.part_id==part.part_id]
        require(part.instrument_id==row['instrument'] and len(bars)==row['bars_per_span']*selected['span_count']
            and all([b.meter_count,b.meter_unit]==row['meter'] and list(b.beat_groups)==row['groups'] for b in bars),
            'TEMPORAL_REQUEST_PART_METRIC')
    require(bool([r for r in score.relations if r.kind=='tuplet'])==selected['flat_tuplet_first_group'],
        'TEMPORAL_REQUEST_TUPLET_SELECTION')
    return score


def validate_links(dataset):
    parents=dataset.manifest['parents'];validate_origin(dataset.manifest['source'],parents)
    refs=set();dataset.parents={};dataset.by_id={}
    def reference(path,media):
        require(path in dataset.files and dataset.files[path]['media_type']==media,'TEMPORAL_PAYLOAD_REFERENCE')
        refs.add(path)
    documents={}
    for parent in parents:
        require(set(parent)=={'parent_id','semantic','request','seed','split','documents'},'TEMPORAL_PARENT_FIELDS')
        require(parent['parent_id'] not in dataset.parents,'TEMPORAL_PARENT_DUPLICATE')
        reference(parent['semantic'],'application/json');reference(parent['request'],'application/json')
        semantic=dataset.json(parent['semantic']);request=dataset.json(parent['request'])
        score=validate_request(request,semantic)
        require(parent['parent_id']==score.score_id and parent['seed']==score.seed and parent['split']==score.split,'TEMPORAL_PARENT_SOURCE')
        require(len(parent['documents'])==(1 if len(score.parts)==1 else 1+len(score.parts)),'TEMPORAL_COMPLETE_DOCUMENT_SET')
        selections=[]
        for doc in parent['documents']:
            require(set(doc)=={'view_id','engraving','mei','pages','provider','producer_binding'},'TEMPORAL_DOCUMENT_FIELDS')
            require(doc['view_id'] not in documents,'TEMPORAL_VIEW_DUPLICATE')
            for role in ('engraving','provider','producer_binding'):reference(doc[role],'application/json')
            reference(doc['mei'],'application/mei+xml')
            from score_data_generator.core.engraving import EngravingPlan
            engraving=EngravingPlan.from_mapping(dataset.json(doc['engraving']),score)
            selected=list(engraving.temporal_document.selected_part_ids);selections.append(selected)
            require(doc['pages']==list(range(1,engraving.page_count+1)),'TEMPORAL_DOCUMENT_PAGE_ORDER')
            documents[doc['view_id']]=(parent,doc)
        require(selections==[[p.part_id for p in score.parts],*([[p.part_id] for p in score.parts] if len(score.parts)>1 else [])],'TEMPORAL_COMPLETE_VIEWS')
        dataset.parents[parent['parent_id']]=parent
    clean_pages=[]
    for row in dataset.rows:
        require(set(row)=={'sample_id','parent_id','clean_parent_id','view_id','split','split_family','font_id','page_no','page_id',
            'variant','coordinate_frame','raster_size','roles','appearance'},'TEMPORAL_ROW_FIELDS')
        require(row['sample_id'] not in dataset.by_id and row['parent_id'] in dataset.parents and row['view_id'] in documents,'TEMPORAL_ROW_ID')
        parent,doc=documents[row['view_id']]
        clean=row['sample_id']==row['clean_parent_id']
        require(row['parent_id']==parent['parent_id'] and row['split_family']==row['parent_id'] and row['split']==parent['split']
            and row['font_id']=='bravura' and row['page_no'] in doc['pages']
            and row['page_id']==f"{row['parent_id']}_p{row['page_no']:03d}"
            and row['variant']==('clean' if clean else 'flat_page')
            and row['coordinate_frame']==('CLEAN_PX' if clean else 'DEGRADED_PX'),'TEMPORAL_ROW_LINEAGE')
        require(len(row['raster_size'])==2 and all(type(x) is int and x>0 for x in row['raster_size'])
            and row['raster_size'][0]*row['raster_size'][1]<=dataset.max_image_pixels,'TEMPORAL_RASTER_BOUND')
        require(set(row['roles'])==ROLES,'TEMPORAL_SAMPLE_ROLES')
        for role,path in row['roles'].items():
            reference(path,'image/png' if role in (*MASK_ROLES,'image') else 'image/svg+xml' if role in ('raw_svg','final_svg') else 'application/json')
        from .optical_capture import optical_roles
        from score_data_generator.optics.policy import normalize_optics
        require(type(row['appearance']) is dict and set(row['appearance'])==(set() if clean else set(optical_roles(normalize_optics()))),
            'TEMPORAL_APPEARANCE_ROLES')
        for path in row['appearance'].values():reference(path,'image/png')
        dataset.by_id[row['sample_id']]=row
        if clean:clean_pages.append((row['view_id'],row['page_no']))
    require(clean_pages==[(d['view_id'],n) for p in parents for d in p['documents'] for n in d['pages']],'TEMPORAL_CLEAN_PAGE_COVERAGE')
    for clean in [r for r in dataset.rows if r['sample_id']==r['clean_parent_id']]:
        children=[r for r in dataset.rows if r['clean_parent_id']==clean['sample_id'] and r is not clean]
        require(len(children)==1 and all(children[0][k]==clean[k] for k in ('parent_id','view_id','page_no','page_id','split')),'TEMPORAL_CHILD_COVERAGE')
    require(refs==set(dataset.files),'TEMPORAL_UNREFERENCED_PAYLOAD')
    require(len({p.casefold() for p in dataset.files})==len(dataset.files),'TEMPORAL_CASE_INSENSITIVE_COLLISION')
    counts={'parents':len(parents),'clean_images':len(clean_pages),'capture_children':len(dataset.rows)-len(clean_pages),
        'score_images':len(dataset.rows),'staff_masks':3*len(dataset.rows),
        'payload_bytes':sum(f['size_bytes'] for f in dataset.files.values()),
        'score_png_bytes':sum(dataset.files[r['roles']['image']]['size_bytes'] for r in dataset.rows)}
    if 'counts' in dataset.manifest:require(dataset.manifest['counts']==counts,'TEMPORAL_PACKAGE_COUNTS')
    dataset.temporal_documents=documents


class TemporalRunSource:
    def __init__(self,root,*,_record=None):
        self.root=root_directory(root);self.temporal_package=True;self.max_image_pixels=16_000_000
        self._record=_record if _record is not None else read_json(self.root,'TEMPORAL_RUN.json')
        value=self._record
        require(set(value)=={'schema_version','status','source','parents','rows','files','record_sha256'}
            and value['schema_version']=='omr_temporal_run_v1' and value['status']=='SOURCE_BOUND_PRODUCT',
            'TEMPORAL_RUN_SCHEMA')
        unsigned={k:v for k,v in value.items() if k not in ('record_sha256','source')}
        require(value['record_sha256']==canonical_digest(unsigned)==value['source']['record_sha256'],'TEMPORAL_RUN_DIGEST')
        self.manifest={k:value[k] for k in ('source','parents')}
        self.rows=value['rows'];self.files={}
        for f in value['files']:
            require(set(f)=={'path','media_type','size_bytes','sha256'} and f['path'] not in self.files,'TEMPORAL_RUN_FILE')
            validate_descriptor({**f,'storage':{'path':f['path']}},allow_svg=True)
            self.files[f['path']]=f
        require(list(self.files)==sorted(self.files),'TEMPORAL_RUN_FILE_ORDER')
        self.parents={};self.by_id={};self.scenes=[]
        validate_links(self)
    def read_payload(self,path):return read_file(self.root,path,single_link=True)
    def payload(self,path):
        data=self.read_payload(path);f=self.files[path]
        require(len(data)==f['size_bytes'] and digest(data)==f['sha256'],'TEMPORAL_RUN_PAYLOAD_CHANGED')
        return data
    def json(self,path):
        from score_data_generator.contracts.json_codec import parse_json_strict
        return parse_json_strict(self.payload(path))
    def collect(self):
        for row in self.rows:load_sample(self,row,decode_images=False)
        self.parents=self.manifest['parents']
        return self
    def identity(self):
        require(read_json(self.root,'TEMPORAL_RUN.json')==self._record,'TEMPORAL_RUN_CHANGED_DURING_EXPORT')
        return deepcopy(self.manifest['source'])


def load_sample(dataset,row,*,requested_targets=(),decode_images=True):
    require(not requested_targets or set(requested_targets)<=set(MASK_ROLES),'TEMPORAL_REQUESTED_TARGET')
    parent,doc=dataset.temporal_documents[row['view_id']]
    semantic=dataset.json(parent['semantic']);document=dataset.json(doc['engraving'])
    producer=dataset.json(doc['producer_binding']);provider=dataset.json(doc['provider'])
    require(producer['algorithm_id']=='local-time-documents-v1' and producer['semantic_sha256']==canonical_digest(semantic)
        and producer['mei_sha256']==dataset.files[doc['mei']]['sha256']
        and provider['all_primary_only'] is True and provider['ambiguous_use_count']==0,'TEMPORAL_PRODUCER_PROVIDER_BINDING')
    from .local_time_mei import validate_mei
    validate_mei(semantic,document,dataset.payload(doc['mei']))
    clean=dataset.by_id[row['clean_parent_id']]
    visual=dataset.json(clean['roles']['visual'])
    from .local_time_visual import validate_observation,validate_svg_binding
    validate_observation(semantic,document,visual)
    index=validate_svg_binding(visual,dataset.payload(clean['roles']['final_svg']))
    hashes=producer['page_hashes'][row['page_no']-1]
    require(hashes=={k:dataset.files[clean['roles'][role]]['sha256'] for k,role in (
        ('raw_svg','raw_svg'),('final_svg','final_svg'),('png','image'))},'TEMPORAL_NATIVE_PAYLOAD_BINDING')
    from score_data_generator.visual.readability import audit_readability
    from score_data_generator.core.score import Score
    require(audit_readability(index,Score.from_mapping(semantic))['status']=='PASSED','TEMPORAL_FRESH_READABILITY')
    from .temporal_sample import validate_sample_payloads
    return validate_sample_payloads(dataset,row,clean,semantic,document,visual,decode_images=decode_images)
