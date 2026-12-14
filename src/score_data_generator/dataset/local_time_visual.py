"""Independent semantic joins over published actual temporal glyph geometry.

Only typed core, rational arithmetic and shared geometry are imported. No
composer, native renderer, task runner or resource tree can supply authority.
"""
from collections import defaultdict
from dataclasses import asdict
from fractions import Fraction
import math
from .contract import require,canonical_digest
from .local_time import validate_source
from score_data_generator.core.score import Score
from score_data_generator.core.engraving import EngravingPlan
from score_data_generator.geometry.staff import StaffSurface,staff_coordinate
from score_data_generator.geometry.pitch_alignment import expected_staff_step,PITCH_TOLERANCE_STAFF_SPACES
from score_data_generator.core.temporal import FreeEvent, event_region, event_part, is_free, is_part_clock, bar_display_id


def validate_svg_binding(value,payload):
    # SvgIndex is the bounded XML/affine geometry parser. It performs no native
    # rendering, font decoding, image import, resource read or composition.
    from score_data_generator.rendering.svg_index import SvgIndex
    from score_data_generator.visual.geometry import geometry_for_shape
    from score_data_generator.visual.semantic_join import source_id,codepoint,nearest_source_id
    from score_data_generator.visual.extraction import _classify
    index=SvgIndex(payload,tuple(value['raster_size']))
    require(index.payload_sha256==value['final_svg_sha256'],'TEMPORAL_ACTUAL_SVG_HASH')
    actual={s.shape_number:s for s in index.shapes if s.visible}
    require(set(actual)=={r['shape_number'] for r in value['objects']},'TEMPORAL_ACTUAL_PRIMITIVE_COVERAGE')
    def staff_owner(node):
        staff=index.ancestor(node,'staff')
        if staff is not None:return 'staff_'+staff.get('data-n','')
        cursor=node
        while cursor is not None:
            if cursor.get('data-staff'):return 'staff_'+cursor.get('data-staff')
            if cursor.get('data-startid'):
                target=cursor.get('data-startid').removeprefix('#')
                choices=[n for n in index.elements if source_id(n)==target and 'note' in n.get('class','').split()
                    and not index.hidden[n] and not {'bounding-box','content-bounding-box'}&set(n.get('class','').split())]
                if len(choices)==1:return staff_owner(choices[0])
            cursor=index.parents.get(cursor)
        return None
    def bind_owner(row,node):
        require(row['display_staff_id']==staff_owner(node),'TEMPORAL_ACTUAL_STAFF_OWNER')
        carrier=index.ancestor(node,'measure')
        if carrier is not None:require(row['window_id']==source_id(carrier),'TEMPORAL_ACTUAL_WINDOW_OWNER')
    for row in value['objects']:
        shape=actual[row['shape_number']]
        note=source_id(index.ancestor(shape.element,'note'))
        rest=source_id(index.ancestor(shape.element,'rest'))
        kind='text_outline' if index.ancestor(shape.element,'omr-text-outline') is not None else _classify(index,shape)
        require(row['node_number']==shape.node_number and row['codepoint']==codepoint(shape.element)
            and row['note_id']==note and row['event_id']==(note or rest) and row['class_key']==kind
            and row['source_svg_id']==nearest_source_id(index,shape.element)
            and canonical_digest(row['geometry'])==canonical_digest(geometry_for_shape(index,shape)),
            'TEMPORAL_ACTUAL_PRIMITIVE_GEOMETRY')
        bind_owner(row,shape.element)
    targets={'note','rest','barLine','meterSig','clef','keySig','tie','slur','beam','tuplet','reh','dir','tempo','mNum'}
    groups=[]
    for node in index.elements:
        classes=set(node.get('class','').split());chosen=classes&targets
        if chosen and not index.hidden[node] and not index.in_defs[node] and not classes&{'bounding-box','content-bounding-box'}:
            groups.append((source_id(node),sorted(chosen),{k:v for k,v in sorted(node.attrib.items()) if k.startswith('data-')},
                [s.shape_number for s in index.descendant_shapes(node) if s.visible]))
    require(groups==[(r['source_svg_id'],r['classes'],r['attributes'],r['shape_numbers']) for r in value['groups']],
        'TEMPORAL_ACTUAL_NATIVE_GROUPS')
    group_nodes=[n for n in index.elements if set(n.get('class','').split())&targets
        and not index.hidden[n] and not index.in_defs[n] and not set(n.get('class','').split())&{'bounding-box','content-bounding-box'}]
    for row,node in zip(value['groups'],group_nodes):bind_owner(row,node)
    from score_data_generator.geometry.staff import extract_staff_surfaces
    observed=[]
    for surface in extract_staff_surfaces(index,value['page_id'],sample_step_staff_spaces=8,valid_tube_staff_spaces=8):
        row=surface.as_mapping();row['render_window_ids']=row.pop('source_measure_ids');observed.append(row)
    require(canonical_digest(observed)==canonical_digest(value['surfaces']),'TEMPORAL_ACTUAL_SURFACE_LINES')
    actual_texts=[n.get('data-text') for n in index.elements if 'omr-text-outline' in n.get('class','').split() and not index.hidden[n]]
    require(actual_texts==[r['text'] for r in value['texts']],'TEMPORAL_ACTUAL_TEXT_BINDING')
    return index


def validate_observation(semantic, document, value):
    authority=validate_source(semantic)
    score=Score.from_mapping(semantic);engraving=EngravingPlan.from_mapping(document,score)
    require(value['schema_version']=='omr_local_time_visual_v1' and value['semantic_sha256']==score.semantic_sha256
        and value['engraving_sha256']==canonical_digest(document) and value['coordinate_frame']=='CLEAN_PX',
        'TEMPORAL_VISUAL_SOURCE_BINDING')
    page=value['page_no'];windows=[w for w in engraving.temporal_document.windows if w.page_number==page]
    if is_part_clock(score):require(value.get('column_semantics')=='nominal_time_columns_not_wall_time','PART_CLOCK_COLUMN_SEMANTICS')
    require(type(page) is int and windows and value['page_id']==f'{score.score_id}_p{page:03d}', 'TEMPORAL_VISUAL_PAGE')
    width,height=value['raster_size'];require((width,height)==(840,1188),'TEMPORAL_RASTER_POLICY')
    bars={b.local_bar_id:b for b in score.temporal_domain.local_bars}
    window_bars={bid:w for w in windows for bid in w.local_bar_ids}
    region_windows={w.region_id:w for w in windows}
    events={e.event_id:e for e in score.events if event_region(score,e).region_id in region_windows
        and event_part(score,e) in engraving.temporal_document.selected_part_ids}
    notes={n.note_id:(e,n) for e in events.values() for n in e.notes}
    objects={r['shape_number']:r for r in value['objects']}
    require(len(objects)==len(value['objects']) and all(type(n) is int and n>0 for n in objects),'TEMPORAL_SHAPE_IDS')
    for row in objects.values():
        box=row['geometry']['bbox_xyxy']
        require(len(box)==4 and all(type(v) in (float,int) and math.isfinite(v) for v in box)
            and 0<=box[0]<=box[2]<=width and 0<=box[1]<=box[3]<=height
            and row['page_id']==value['page_id'] and row['page_no']==page
            and row['window_id'] in {w.window_id for w in windows},'TEMPORAL_SHAPE_FRAME')
    surfaces={}
    for row in value['surfaces']:
        typed=dict(row);typed['source_measure_ids']=typed.pop('render_window_ids')
        surface=StaffSurface(**typed)
        require(surface.surface_id not in surfaces and surface.line_count==5
            and surface.page_id==value['page_id'] and len(surface.source_measure_ids)==1
            and surface.source_measure_ids[0] in {w.window_id for w in windows},'TEMPORAL_SURFACE_OWNER')
        curves=surface.ordered_line_curves_px
        require(len(curves)==5 and all(len(c)>=2 for c in curves),'TEMPORAL_SURFACE_LINES')
        spacing=(curves[-1][0][1]-curves[0][0][1])/4
        require(spacing>0 and all(abs(c[0][1]-curves[0][0][1]-i*spacing)<1e-6 for i,c in enumerate(curves))
            and abs(surface.centerline_px[0][1]-curves[2][0][1])<1e-6
            and all(abs(v-spacing)<1e-6 for _,v in surface.local_spacing_px),'TEMPORAL_SURFACE_GEOMETRY')
        surfaces[surface.surface_id]=surface
    actual={r['note_id']:r for r in value['notes']}
    require(len(actual)==len(value['notes']) and set(actual)==set(notes),'TEMPORAL_NOTE_COVERAGE')
    states={s.staff_id:s for s in score.state_timeline}
    xcolumns=defaultdict(list)
    for note_id,(event,note) in notes.items():
        row=actual[note_id];obj=objects[row['shape_number']];surface=surfaces[row['surface_id']]
        window=region_windows[event_region(score,event).region_id];box=obj['geometry']['bbox_xyxy']
        center=[(box[0]+box[2])/2,(box[1]+box[3])/2]
        require(obj['class_key'].startswith('notehead_') and obj['note_id']==note_id and obj['event_id']==event.event_id
            and row['event_id']==event.event_id and row['local_bar_id']==(None if isinstance(event,FreeEvent) else event.anchor.local_bar_id)
            and list(row['center_px'])==center and row['source_onset']==str(authority['positions'][event.event_id])
            and row['window_id']==window.window_id and row['region_id']==window.region_id
            and obj['display_staff_id']==row['display_staff_id']==surface.display_staff_id==event.display_staff_id
            and window.window_id in surface.source_measure_ids,'TEMPORAL_NOTE_ACTUAL_JOIN')
        state=states[event.display_staff_id]
        coordinate=staff_coordinate(surface,tuple(center),stationary_endpoints_only=True)
        wanted=expected_staff_step(asdict(note.written_pitch),{'clef_shape':state.clef_shape,'clef_line':state.clef_line,
            'written_pitch_is_display_pitch':True})
        error=abs(coordinate['continuous_staff_step_above_center']-wanted)/2
        require(coordinate['status']=='VALID' and error<=PITCH_TOLERANCE_STAFF_SPACES
            and abs(error-row['pitch_error_staff_spaces'])<1e-10,'TEMPORAL_ACTUAL_PITCH')
        xcolumns[(window.window_id,authority['positions'][event.event_id])].append(center[0])
    spread=max((max(xs)-min(xs) for xs in xcolumns.values() if len(xs)>1),default=0)
    require(spread<=PITCH_TOLERANCE_STAFF_SPACES*value['staff_space_px'],'TEMPORAL_SHARED_PULSE_COLUMNS')
    rests={r['event_id']:r for r in value['rests']}
    require(len(rests)==len(value['rests']) and set(rests)=={e.event_id for e in events.values() if e.kind=='rest'},'TEMPORAL_REST_COVERAGE')
    for eid,row in rests.items():
        obj=objects[row['shape_number']]
        require(obj['class_key'].startswith('rest_') and obj['event_id']==eid
            and obj['display_staff_id']==events[eid].display_staff_id,'TEMPORAL_REST_JOIN')
    groups=defaultdict(list)
    for row in value['groups']:
        require(set(row['shape_numbers'])<=set(objects),'TEMPORAL_GROUP_SHAPES')
        groups[row['source_svg_id']].append(row)
    def group(identity,kind):
        choices=[r for r in groups[identity] if kind in r['classes']]
        require(len(choices)==1 and choices[0]['shape_numbers'],'TEMPORAL_REQUIRED_NATIVE_GROUP:'+identity)
        return choices[0]
    if is_part_clock(score):
        from .part_clock import printed_points
        required={p.control_id for s in score.staves if s.part_id in engraving.temporal_document.selected_part_ids
            for w in windows for p,_,_ in printed_points(score,s.part_id,w.region_id)}
        require({r['source_svg_id'] for r in value['groups'] if 'tempo' in r['classes']}==required,
            'PART_CLOCK_NATIVE_CONTROL_COVERAGE')
    for eid,event in events.items():
        row=group(eid,event.kind);attrs=row['attributes']
        require(row['display_staff_id']==event.display_staff_id and attrs.get('data-dur')==str(event.notated_duration.base)
            and int(attrs.get('data-dots','0'))==event.notated_duration.dots,'TEMPORAL_NATIVE_DURATION')
        if event.notes:
            pitch=event.notes[0].written_pitch
            require(attrs.get('data-pname')==pitch.step and attrs.get('data-oct')==str(pitch.octave),'TEMPORAL_NATIVE_PITCH')
    from score_data_generator.core.temporal import accidental_decisions
    accids=accidental_decisions(score);glyphs={'ff':'E264','f':'E260','n':'E261','s':'E262','ss':'E263'}
    for eid,event in events.items():
        for note in event.notes:
            actual_accids=[objects[k]['codepoint'] for k in group(eid,event.kind)['shape_numbers']
                if objects[k]['class_key'].startswith('accidental_')]
            require(actual_accids==([] if accids[note.note_id] is None else [glyphs[accids[note.note_id]]]),
                'TEMPORAL_ACTUAL_LOCAL_ACCIDENTAL')
    for rel in score.relations:
        if set(rel.event_ids)<=set(events):
            row=group(rel.relation_id,rel.kind)
            require(row['display_staff_id']==rel.staff_id,'TEMPORAL_NATIVE_RELATION_OWNER')
            if rel.kind in ('tie','slur'):
                require(row['attributes'].get('data-startid')=='#'+rel.note_ids[0]
                    and row['attributes'].get('data-endid')=='#'+rel.note_ids[-1],'TEMPORAL_NATIVE_TIE_ENDPOINTS')
            if rel.kind=='tuplet':
                require('E883' in [objects[k]['codepoint'] for k in row['shape_numbers']],'TEMPORAL_ACTUAL_TUPLET_GLYPH')
    texts=defaultdict(list)
    for row in value['texts']:
        texts[row.get('source_svg_id')].append(row)
    def text(identity,wanted,staff):
        rows=texts[identity]
        require(rows and ''.join(r['text'] for r in rows)==wanted
            and all(r['display_staff_id']==staff for r in rows),'TEMPORAL_TEXT_VALUE_OWNER:'+identity)
        return rows
    barline_x={}
    syncs=[]
    for window in windows:
        region=next(r for r in score.temporal_domain.regions if r.region_id==window.region_id)
        for staff in score.staves:
            if staff.part_id not in engraving.temporal_document.selected_part_ids:continue
            own=[bars[i] for i in window.local_bar_ids if bars[i].part_id==staff.part_id]
            if region.kind=='free':
                text(region.region_id+'_instruction_'+staff.staff_id,'Cadenza (senza misura)',staff.staff_id)
                text(region.start_sync_id+'_'+staff.staff_id,'S1',staff.staff_id)
                for wait in (w for w in score.temporal_domain.waits if w.staff_id==staff.staff_id):
                    text(wait.instruction_id,'wait until S2',staff.staff_id)
                    require(group(wait.instruction_id,'dir')['attributes'].get('data-corresp')=='#'+wait.end_sync_id,'FREE_NATIVE_WAIT_SYNC')
                # Native may place the following metrical reentry's courtesy
                # at the right boundary. It is not a meter inside the solo.
                meters=[g for rows in groups.values() for g in rows if 'meterSig' in g['classes']
                    and g['display_staff_id']==staff.staff_id and g['window_id']==window.window_id and g['shape_numbers']]
                require(len(meters)<=1,'FREE_NATIVE_NUMERIC_METER_FORBIDDEN')
                for meter in meters:
                    surface=next(s for s in surfaces.values() if s.display_staff_id==staff.staff_id and window.window_id in s.source_measure_ids)
                    boxes=[objects[k]['geometry']['bbox_xyxy'] for k in meter['shape_numbers']]
                    left=min(b[0] for b in boxes);right=max(b[2] for b in boxes)
                    occupied=[o['geometry']['bbox_xyxy'][2] for o in objects.values()
                        if o['window_id']==window.window_id and o['event_id'] in events]
                    following=score.temporal_domain.regions[score.temporal_domain.regions.index(region)+1]
                    bar=next(b for b in bars.values() if b.region_id==following.region_id and b.part_id==staff.part_id)
                    require(left>max(occupied,default=surface.valid_x[0]) and abs(right-surface.valid_x[1])<2*value['staff_space_px']
                        and meter['attributes'].get('data-count')==str(bar.meter_count)
                        and meter['attributes'].get('data-unit')==str(bar.meter_unit),'FREE_REENTRY_COURTESY_BOUNDARY')
                    require([objects[k]['codepoint'] for k in meter['shape_numbers'] if objects[k]['codepoint']]
                        ==['E08'+x for x in str(bar.meter_count)+str(bar.meter_unit)],'FREE_REENTRY_COURTESY_DIGITS')
                continue
            first=next(e for e in events.values() if not isinstance(e,FreeEvent) and e.anchor.local_bar_id==own[0].local_bar_id
                and e.anchor.onset==0 and e.display_staff_id==staff.staff_id)
            text(region.start_sync_id+'_'+staff.staff_id,'S'+str(window.system_number-1),staff.staff_id)
            if is_part_clock(score):
                from .part_clock import printed_points
                from score_data_generator.notation.metronome import glyphs_for
                text(window.window_id+'_sync_only_'+staff.staff_id,'Sync points only',staff.staff_id)
                for point,wording,refs in printed_points(score,staff.part_id,region.region_id):
                    text(point.control_id,wording,staff.staff_id)
                    row=group(point.control_id,'tempo');attrs=row['attributes']
                    require(row['display_staff_id']==staff.staff_id and row['window_id']==window.window_id
                        and attrs.get('data-mm')==str(point.quarter_bpm) and attrs.get('data-mm.unit')=='4'
                        # The pinned SVG provider does not emit tempo.corresp.
                        # MEI checks its endpoint references; the actual native
                        # ID, rates, text, staff and anchor independently join here.
                        and attrs.get('data-corresp',refs)==refs,'PART_CLOCK_NATIVE_POINT_OWNER')
                    require([objects[k]['codepoint'] for k in row['shape_numbers'] if objects[k]['codepoint']]
                        ==list(glyphs_for({'beat_unit':4,'beat_dots':0})),'PART_CLOCK_NATIVE_QUARTER_GLYPH')
                    target=next((e for e in events.values() if e.display_staff_id==staff.staff_id and event_region(score,e)==region
                        and (bars[e.anchor.local_bar_id].start+e.anchor.onset)*4==point.quarter_offset),None)
                    if target is not None:require(attrs.get('data-startid')=='#'+target.event_id,'PART_CLOCK_NATIVE_POINT_ANCHOR')
            require(group(region.start_sync_id+'_'+staff.staff_id,'reh')['attributes'].get('data-startid')=='#'+first.event_id,
                'TEMPORAL_SYNC_START_ANCHOR')
            xs=[]
            for n,bar in enumerate(own):
                text(bar_display_id(score,bar,staff)+'_number',str(bar.local_number),staff.staff_id)
                if n:
                    g=group(bar_display_id(score,bar,staff)+'_start','barLine')
                    require(g['display_staff_id']==staff.staff_id and g['attributes'].get('data-corresp')=='#'+bar.local_bar_id,
                        'TEMPORAL_LOCAL_BARLINE_OWNER')
                    xs.append(sum(objects[k]['geometry']['bbox_xyxy'][0] for k in g['shape_numbers'])/len(g['shape_numbers']))
            require(xs==sorted(xs) and len(set(xs))==len(xs),'TEMPORAL_LOCAL_BARLINE_ORDER')
            barline_x[window.window_id+':'+staff.staff_id]=xs
            if window==engraving.temporal_document.windows[-1]:
                rows=text(region.end_sync_id+'_'+staff.staff_id,'S'+str(len(score.temporal_domain.regions)),staff.staff_id)
                surface=next(s for s in surfaces.values() if s.display_staff_id==staff.staff_id and window.window_id in s.source_measure_ids)
                # End labels may be centered around the final native barline;
                # they cannot sit over an interior attack column.
                box=rows[0]['geometry']['bbox_xyxy'];right=surface.valid_x[1]
                require(abs((box[0]+box[2])/2-right)<=2*value['staff_space_px'],'TEMPORAL_SYNC_END_GEOMETRY')
                syncs.append((box[0]+box[2])/2)
            if window.system_number==1:
                meters=[g for rows in groups.values() for g in rows if 'meterSig' in g['classes']
                    and g['display_staff_id']==staff.staff_id and g['window_id']==window.window_id]
                require(len(meters)==1 and meters[0]['attributes'].get('data-count')==str(own[0].meter_count)
                    and meters[0]['attributes'].get('data-unit')==str(own[0].meter_unit),'TEMPORAL_ACTUAL_METER')
                actual_digits=[objects[k]['codepoint'] for k in meters[0]['shape_numbers'] if objects[k]['codepoint']]
                require(actual_digits==['E08'+x for x in str(own[0].meter_count)+str(own[0].meter_unit)],
                    'TEMPORAL_ACTUAL_METER_DIGITS')
    if len(syncs)>1:require(max(syncs)-min(syncs)<=value['staff_space_px'],'TEMPORAL_SYNC_END_ALIGNMENT')
    require(value['readability']['status']=='PASSED','TEMPORAL_READABILITY')
    return {'status':'TEMPORAL_GEOMETRY_VERIFIED','notes':len(notes),'rests':len(rests),
        ('nominal_column_max_x_spread_px' if is_part_clock(score) else 'shared_pulse_max_x_spread_px'):spread,'local_barline_x_px':barline_x}
