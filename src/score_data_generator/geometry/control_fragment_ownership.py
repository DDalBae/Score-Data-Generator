"""Pure source/fragment joins for nonmetrical control ink across systems.

A printed control fragment retains its complete source endpoints. Its physical
system can therefore differ from an endpoint's system. Note/rest carriers never
use this exception, and a claimed owner tag alone proves no binding.
"""
from math import isfinite


def is_music_carrier(key):
    return key.startswith(("notehead_","rhythm_slash_","rest_")) or key in {
        "tablature_fret","multi_rest_bar","multi_rest_number"}


class ControlFragmentBindings:
    def __init__(self,semantic,visual):
        self.controls={row["control_id"]:row for row in semantic.get("notation_controls",[])}
        self.duplicate_controls=len(self.controls)!=len(semantic.get("notation_controls",[]))
        self.expression_hairpins = {}
        self.occurrence_hairpins = {}
        self.semantic, self.visual = semantic, visual
        self.span_context = (semantic.get("musical_notation") or {}).get("combination_policy") == {"policy_id":"pitched-span-context-v1"}
        self.span_checked = False
        self.fretted_checked = False
        plan = (semantic.get("musical_notation") or {}).get("expression_plan")
        if plan is not None and (semantic.get("composition") or {}).get("policy_id") == "composable-music-v1":
            from score_data_generator.notation.expression_plan import resolve_plan
            self.expression_hairpins = {row["control"]["control_id"]: row["control"]
                for row in resolve_plan(semantic, plan) if row["control"]["kind"] == "hairpin"}
        if (semantic.get("musical_notation") or {}).get("occurrence_plan") is not None:
            from score_data_generator.notation.occurrences import validate_source
            # Reconstruct the explicit selection, rather than trusting a saved
            # control/owner tag. Both public planners use the same native wedge
            # fragments and the complete-endpoint checks below.
            self.occurrence_hairpins = {row["control_id"]: row
                for row in validate_source(semantic) if row["kind"] == "hairpin"}
        self.by_shape={}
        for relation in visual.get("relations",[]):
            if relation.get("relation_id") not in self.controls:continue
            for fragment in relation.get("fragments",[]):
                for number in fragment.get("shape_numbers",[]):
                    self.by_shape.setdefault(number,[]).append((relation,fragment))

    def owns(self,obj,numbers,events,notes):
        if obj.get('class_key')=='guitar_instruction':
            from score_data_generator.dataset.guitar_instructions import validate_actual, owns_fragment
            if not self.fretted_checked:
                measures={o.get('measure_number') for o in self.visual['objects']}
                alignment={**self.visual,'event_ids':[i for i,e in events.items() if e['measure_index'] in measures],
                    'links':[{**o,'event_ids':o['semantic_event_ids'],'note_ids':o['tone_ids']}
                        for o in self.visual['objects']]}
                try:validate_actual(self.semantic,self.visual,alignment,None)
                except (ValueError,KeyError,TypeError):return False
                self.fretted_checked=True
            return owns_fragment(self.semantic,self.visual,obj,numbers)
        if self.duplicate_controls or is_music_carrier(obj["class_key"]) or obj.get("owner_kind")!="event_anchored_notation_control":
            return False
        # Declared pedal, explicitly planned hairpins and selected pitched spans use
        # complete-endpoint ownership. Notes/rests remain local to their system.
        planned = obj.get("class_key") == "hairpin" and bool(self.expression_hairpins or self.occurrence_hairpins)
        pitched = self.span_context and obj.get("class_key") in {"glissando_line", "glissando_wave",
            "trill_extender_wave", "trill_extender_end", "ornament_trill",
            "accidental_natural", "accidental_flat", "accidental_sharp"}
        key = obj["class_key"] if pitched else "hairpin" if planned else "pedal_line"
        if obj.get("class_key") != key or obj.get("ontology_id") != "omr.visual.v1/" + key:return False
        if pitched and not self.span_checked:
            from score_data_generator.dataset.spans_graph import validate_span_links
            # Occupancy has one visual input. Independently replay source,
            # component/glyph, endpoint and fragment ownership before this join;
            # the package gate separately validates its stored alignment input.
            try:validate_span_links(self.semantic,self.visual,{"relations":self.visual.get("relations",[])})
            except ValueError:return False
            self.span_checked = True
        shape=obj.get("source_shape_number")
        if type(shape) is not int:return False
        rows=self.by_shape.get(shape,[])
        matches=[(r,f) for r,f in rows if r["relation_id"] in obj.get("relation_ids",[])]
        if not matches:return False
        expected_events,expected_notes=set(),set()
        for relation,fragment in matches:
            control=self.controls[relation["relation_id"]]
            if planned:
                expected = self.expression_hairpins.get(control["control_id"],
                    self.occurrence_hairpins.get(control["control_id"]))
                if expected != control:return False
                attributes = fragment.get("actual_attributes", {})
                if control["control_id"] in self.occurrence_hairpins:
                    from score_data_generator.notation.occurrences import native_attributes
                    observed = fragment.get("occurrence_attributes")
                    anchors = fragment.get("occurrence_anchor_attributes")
                    if (observed != native_attributes(control) or type(anchors) is not dict
                            or relation.get("occurrence") != control.get("occurrence")):return False
                    staff = next(s for s in self.semantic["staves"] if s["staff_id"] == control["staff_id"])
                    voice = next(v for v in self.semantic["voices"] if v["voice_id"] == control["voice_id"])
                    if anchors.get("staff") != str(staff["number"]) or anchors.get("layer") != str(voice["number"]):return False
                    attributes = {**observed, **anchors}
                from score_data_generator.notation.tab_controls import event_binding, event_attributes
                tab_event = event_binding(self.semantic, control)
                endpoints = control["event_ids"]
                if tab_event is not None:
                    if fragment.get("tab_event_anchors") != {
                            **tab_event, "native_attributes": event_attributes(self.semantic, control, tab_event)}:
                        return False
                    endpoints = tab_event["anchor_ids"]
                elif fragment.get("tab_event_anchors") is not None:
                    return False
                if (attributes.get("form") != control["value"] or attributes.get("place") != control["placement"]
                        or attributes.get("startid") != "#" + endpoints[0]
                        or attributes.get("endid") != "#" + endpoints[-1]):return False
            elif pitched:
                if control.get("span") is None or relation.get("span") != control["span"]:return False
            elif (control.get("kind"),control.get("value"))!=("pedal","span"):return False
            if obj.get("source_svg_id")!=control["control_id"]:return False
            feature = control["kind"] + ":" + control["value"]
            if relation.get("notation_feature_key") != feature or feature not in obj.get("notation_feature_keys",[]):return False
            ids=control.get("event_ids",[]);tones=control.get("note_ids",[])
            if not ids or len(ids)!=len(set(ids)) or len(tones)!=len(set(tones)):
                return False
            if not all(e in events for e in ids) or not all(n in notes and notes[n] in ids for n in tones):
                return False
            if any(relation.get(key)!=control.get(key) for key in (
                "kind","value","event_ids","note_ids","placement","strokes","performance_policy","display_policy")):
                return False
            if (relation.get("start_event_id"),relation.get("end_event_id"))!=(ids[0],ids[-1]):
                return False
            if relation.get("source_endpoint_validation")!= "PASSED" or relation.get("actual_symbol_validation")!="PASSED":
                return False
            anchor=events[ids[0]]
            if anchor.get("display_staff_id")!=control.get("staff_id") or anchor.get("voice_id")!=control.get("voice_id"):
                return False
            if any(obj.get(k)!=anchor.get(k) for k in ("semantic_staff_id","display_staff_id","voice_id")):
                return False
            if any(fragment.get(k)!=obj.get(k) for k in ("page_id","page_no","system_id","engraving_system_id",
                "native_system_number","measure_id","measure_number","semantic_staff_id","display_staff_id","voice_id")):
                return False
            if fragment.get("source_svg_id")!=obj.get("source_svg_id") or shape not in fragment.get("shape_numbers",[]):
                return False
            first,last=events[ids[0]]["measure_index"],events[ids[-1]]["measure_index"]
            if first>last or not any(first<=n<=last for n in numbers):return False
            if obj.get("measure_number") is not None and not first<=obj["measure_number"]<=last:return False
            outer=fragment.get("geometry",{});inner=obj.get("geometry",{})
            a,b=outer.get("bbox_xyxy",[]),inner.get("bbox_xyxy",[])
            if outer.get("frame")!="CLEAN_PX" or inner.get("frame")!="CLEAN_PX" or len(a)!=4 or len(b)!=4:
                return False
            if not all(type(v) in (int,float) and isfinite(v) for v in (*a,*b)):return False
            if not (a[0]-1e-7<=b[0]<=b[2]<=a[2]+1e-7 and a[1]-1e-7<=b[1]<=b[3]<=a[3]+1e-7):return False
            expected_events.update(ids);expected_notes.update(tones)
        return (set(obj.get("semantic_event_ids",[]))==expected_events
            and set(obj.get("tone_ids",[]))==expected_notes
            and len(obj.get("semantic_event_ids",[]))==len(expected_events)
            and len(obj.get("tone_ids",[]))==len(expected_notes))
