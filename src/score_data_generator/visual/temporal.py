"""Actual SVG observations for reference-only temporal render windows.

This is the temporal ownership arm of the shared visual extractor. It retains
all visible primitives; native carrier measures are never musical measures.
"""
from dataclasses import asdict
from statistics import median
from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.geometry.staff import extract_staff_surfaces, staff_coordinate
from score_data_generator.geometry.pitch_alignment import expected_staff_step, PITCH_TOLERANCE_STAFF_SPACES
from score_data_generator.geometry.register_domain import check_page_geometry, check_neighbor_staff_core
from score_data_generator.core.temporal import (event_position, notation_context, FreeEvent,
    event_part, event_region, notation_position, is_free)
from .geometry import geometry_for_shape
from .semantic_join import codepoint, source_id, nearest_source_id


def extract(index, score, engraving, page_no):
    from .extraction import _actual_systems, _classify
    from .text import text_regions
    from .readability import audit_readability
    score.validate();engraving.validate(score)
    page_id = f"{score.score_id}_p{page_no:03d}"
    windows = [w for w in engraving.temporal_document.windows if w.page_number == page_no]
    systems = _actual_systems(index)
    if not windows or len(systems) != len(windows):
        raise ValueError("TEMPORAL_ACTUAL_SYSTEM_COUNT")
    system_windows = dict(zip(systems, windows))
    by_window = {w.window_id:w for w in windows}
    selected = set(engraving.temporal_document.selected_part_ids)
    staffs = {str(s.number):s.staff_id for s in score.staves if s.part_id in selected}

    def owner(element):
        system = index.ancestor(element, "system")
        window = system_windows.get(system)
        if window is None:
            raise ValueError("TEMPORAL_VISIBLE_WITHOUT_SYSTEM")
        carrier = index.ancestor(element, "measure")
        if carrier is not None and source_id(carrier) != window.window_id:
            raise ValueError("TEMPORAL_NATIVE_CARRIER_BINDING")
        staff = index.ancestor(element, "staff")
        number = staff.get("data-n") if staff is not None else None
        if number is None:
            cursor = element
            while cursor is not None and cursor is not system:
                number = cursor.get("data-staff")
                if number is None and cursor.get("data-startid"):
                    identity=cursor.get("data-startid").removeprefix("#")
                    targets=[n for n in index.elements if source_id(n)==identity and not index.hidden[n]
                        and "note" in n.get("class","").split() and "bounding-box" not in n.get("class","").split()]
                    if len(targets)==1:
                        target_staff=index.ancestor(targets[0],"staff")
                        number=target_staff.get("data-n") if target_staff is not None else None
                if number:
                    break
                cursor = index.parents.get(cursor)
        return {"page_id":page_id, "page_no":page_no, "window_id":window.window_id,
            "region_id":window.region_id, "system_id":f"{page_id}.system_{windows.index(window)+1:03d}",
            "display_staff_id":staffs.get(number)}

    surfaces = extract_staff_surfaces(index, page_id, sample_step_staff_spaces=8, valid_tube_staff_spaces=8)
    surface_rows = []
    for surface in surfaces:
        if surface.display_staff_id not in staffs.values() or len(surface.source_measure_ids) != 1 or surface.source_measure_ids[0] not in by_window:
            raise ValueError("TEMPORAL_ACTUAL_STAFF_WINDOW")
        row = surface.as_mapping()
        row["render_window_ids"] = row.pop("source_measure_ids")
        surface_rows.append(row)
    if len(surfaces) != len(windows)*len(staffs):
        raise ValueError("TEMPORAL_ACTUAL_STAFF_COUNT")
    bars = {b.local_bar_id:b for b in score.temporal_domain.local_bars}
    expected = {e.event_id:e for e in score.events if event_part(score,e) in selected
        and event_region(score,e).region_id in {w.region_id for w in windows}}
    note_owners = {n.note_id:(e,n) for e in expected.values() for n in e.notes}
    objects, notes, rests = [], [], []
    for shape in index.shapes:
        if not shape.visible:
            continue
        element = shape.element
        outlined = index.ancestor(element, "omr-text-outline") is not None
        kind = "text_outline" if outlined else _classify(index,shape)
        geometry = geometry_for_shape(index,shape)
        check_page_geometry(geometry,index.raster_size,str(shape.shape_number))
        own = owner(element)
        node = index.ancestor(element,"note")
        note_id = source_id(node)
        rest_id = source_id(index.ancestor(element,"rest"))
        event_id = note_owners[note_id][0].event_id if note_id in note_owners else rest_id
        row = {"shape_number":shape.shape_number,"node_number":shape.node_number,"class_key":kind,
            "codepoint":codepoint(element),"source_svg_id":nearest_source_id(index,element),
            "event_id":event_id,"note_id":note_id,"geometry":geometry,**own}
        objects.append(row)
        if kind.startswith("notehead_"):
            if note_id not in note_owners:
                raise ValueError("TEMPORAL_UNKNOWN_ACTUAL_NOTEHEAD")
            event,note = note_owners[note_id]
            candidates=[s for s in surfaces if s.display_staff_id==event.display_staff_id and own["window_id"] in s.source_measure_ids]
            if len(candidates)!=1 or own["display_staff_id"]!=event.display_staff_id:
                raise ValueError("TEMPORAL_NOTEHEAD_OWNER")
            surface=candidates[0];box=geometry["bbox_xyxy"]
            center=((box[0]+box[2])/2,(box[1]+box[3])/2)
            coordinate=staff_coordinate(surface,center,stationary_endpoints_only=True)
            if coordinate["status"]!="VALID":
                raise ValueError("TEMPORAL_NOTEHEAD_STAFF_COORDINATE")
            expected_step=expected_staff_step(asdict(note.written_pitch),notation_context(score,event))
            error=abs(coordinate["continuous_staff_step_above_center"]-expected_step)/2
            if error>PITCH_TOLERANCE_STAFF_SPACES:
                raise ValueError("TEMPORAL_NOTEHEAD_PITCH_GEOMETRY:"+note_id)
            check_neighbor_staff_core(center,surface,surfaces,identity=note_id)
            notes.append({"note_id":note_id,"event_id":event.event_id,"local_bar_id":None if isinstance(event,FreeEvent) else event.anchor.local_bar_id,
                "shape_number":shape.shape_number,"center_px":center,"surface_id":surface.surface_id,
                "source_onset":str(notation_position(score,event) if is_free(score) else event_position(score,event)),"pitch_error_staff_spaces":error,
                "staff_coordinate":coordinate,**own})
        if kind.startswith("rest_"):
            if rest_id not in expected or expected[rest_id].kind!="rest" or own["display_staff_id"]!=expected[rest_id].display_staff_id:
                raise ValueError("TEMPORAL_REST_OWNER")
            rests.append({"event_id":rest_id,"shape_number":shape.shape_number,**own})
    if len(notes)!=len(note_owners) or {r["note_id"] for r in notes}!=set(note_owners):
        raise ValueError("TEMPORAL_ACTUAL_NOTE_COVERAGE")
    if len(rests)!=sum(e.kind=="rest" for e in expected.values()):
        raise ValueError("TEMPORAL_ACTUAL_REST_COVERAGE")
    groups=[]
    for node in index.elements:
        classes=set(node.get("class","").split())
        targets=classes.intersection({"note","rest","barLine","meterSig","clef","keySig","tie","slur","beam","tuplet","reh","dir","tempo","mNum"})
        if not targets or index.hidden[node] or index.in_defs[node] or classes.intersection({"bounding-box","content-bounding-box"}):
            continue
        numbers=[s.shape_number for s in index.descendant_shapes(node) if s.visible]
        groups.append({"source_svg_id":source_id(node),"classes":sorted(targets),
            "attributes":{k:v for k,v in sorted(node.attrib.items()) if k.startswith("data-")},
            "shape_numbers":numbers,**owner(node)})
    texts=text_regions(index,owner)
    readability=audit_readability(index,score)
    if readability["status"]!="PASSED":
        raise ValueError("TEMPORAL_ACTUAL_READABILITY:"+str(readability["failures"]))
    return {**({'column_semantics':'nominal_time_columns_not_wall_time'} if score.temporal_domain.policy_id=='part-clock-local-bars-v1' else {}),
        "schema_version":"omr_local_time_visual_v1","page_id":page_id,"page_no":page_no,
        "semantic_sha256":score.semantic_sha256,"engraving_sha256":canonical_sha256(engraving.as_mapping()),
        "final_svg_sha256":index.payload_sha256,"coordinate_frame":"CLEAN_PX","raster_size":list(index.raster_size),
        "frames":PageFrames(index.root_viewbox,index.raster_size).as_mapping(),
        "latent_geometry_status":"FINAL_SVG_DERIVED","surfaces":surface_rows,
        "objects":objects,"notes":notes,"rests":rests,"groups":groups,"texts":texts,
        "readability":readability,"staff_space_px":median(v for s in surfaces for _,v in s.local_spacing_px),
        "exact_ink":"NOT_COMPUTED","formal_readability":"NOT_COMPUTED"}
