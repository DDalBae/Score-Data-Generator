"""Mandatory general-candidate gates, run before SUCCESS publication.

Normal worker validation reuses its one actual final-SVG index and extracted
truth. Only explicitly requested verify-existing operations may reparse output.
Those checks may rerasterize existing SVGs in memory, but invoke no Verovio,
write no files and create no new corpus images. A verified text outliner can be
shared across all parents in an explicitly requested verification run.
The returned payload identity binds these checks to the exact staged inventory.
"""

from __future__ import annotations
from pathlib import Path
import base64
from collections import Counter
from score_data_generator.contracts import canonical_sha256
from score_data_generator.core.engraving import EngravingPlan
from score_data_generator.core.score import Score
from score_data_generator.execution.child_quality import validate_child
from score_data_generator.execution.clean_page_quality import validate_page
from score_data_generator.execution.outcomes import CandidateRejected
from score_data_generator.execution.quality_io import payload, record, require, same
from score_data_generator.execution.store import content_inventory
from score_data_generator.filesystem.safety import IntegrityError, directory
from score_data_generator.planning.factory import FactoryPlan
from score_data_generator.planning.capture_plan import capture_slot_id
from score_data_generator.planning.observed import musical_fingerprint, observe_music


def _binding(actual, expected, reason: str) -> None:
    if canonical_sha256(actual) != canonical_sha256(expected):
        raise IntegrityError(reason)


def _validate_native_return(receipt, semantic, engraving, render):
    """A saved native return is evidence, never a seal or a substitute gate."""
    same(receipt.get('semantic_sha256'), canonical_sha256(semantic), 'NATIVE_RETURN_SOURCE_BINDING')
    same(receipt.get('engraving_sha256'), canonical_sha256(engraving), 'NATIVE_RETURN_LAYOUT_BINDING')
    require(receipt.get('status') == 'NATIVE_RETURNED_PENDING_COMPLETE_PARENT_QUALITY'
        and receipt.get('performance_observation') == 'NEW_NATIVE_OBSERVATION', 'NATIVE_RETURN_STATUS')
    returned = receipt['rendered']
    for key in ('effective_options', 'text_audit'):
        same(returned[key], render[key], 'NATIVE_RETURN_OBSERVATION_BINDING')
    same(returned['provider_audit'], {k:v for k,v in render['provider_audit'].items() if k != 'performed_pitch'},
        'NATIVE_RETURN_PROVIDER_BINDING')
    same(returned['performed_pitch'], render['provider_audit']['performed_pitch'], 'NATIVE_RETURN_PERFORMANCE_BINDING')
    same(returned['pages'], [{'page_no':p['page_no'], 'raster_evidence':p['raster_evidence'],
        'raw_svg':f"render/page_{p['page_no']:03d}.raw.svg", 'final_svg':f"render/page_{p['page_no']:03d}.svg",
        'png':f"raster/page_{p['page_no']:03d}.png"} for p in render['pages']], 'NATIVE_RETURN_PAGE_BINDING')


def _existing_context(output: Path, page_no: int, score, engraving, register_intent=None) -> dict:
    from score_data_generator.geometry.pitch_alignment import staff_truth
    from score_data_generator.rendering.svg_index import SvgIndex
    from score_data_generator.rendering.raster import rasterize_general
    from score_data_generator.visual.extraction import extract_visual

    prefix = f"page_{page_no:03d}"
    final = payload(output / "render" / (prefix + ".svg"))
    _, raster_evidence = rasterize_general(final)
    index = SvgIndex(final, tuple(raster_evidence["raster_size"]))
    truth = extract_visual(index, score, engraving, page_no)
    staff = staff_truth(index, truth["visual_truth"]["page_id"], score, truth["noteheads"],
        visual_truth=truth["visual_truth"], register_intent=register_intent, engraving=engraving)
    return {"index": index, **truth, "staff_truth": staff, "raster_evidence": raster_evidence,
        "engraving": engraving.as_mapping()}


def _qualification(audit: dict, score: Score, font_id: str, family: str, resource_reader, engraving=None) -> None:
    from score_data_generator.rendering.font_qualification import glyph_record, score_glyph_requirements
    from score_data_generator.rendering.performed_pitch import verify_performed_pitch_evidence

    qualification = audit["qualification"]
    require(audit["selected_font_id"] == font_id == qualification["selected_font_id"], "SELECTED_FONT_QUALIFICATION_MISMATCH")
    expected = score_glyph_requirements(score.as_mapping(), engraving)
    same(qualification["requirements"], expected, "SCORE_FONT_REQUIREMENTS_MISMATCH")
    rows = qualification["glyphs"]
    same([row["codepoint"] for row in rows], expected["music_glyphs"], "REQUIRED_FONT_GLYPH_MISSING")
    require(len(rows) == qualification["required_glyph_count"], "FONT_QUALIFICATION_COUNT_MISMATCH")
    for row in rows:
        for key in ("resource_sha256", "outline_sha256"):
            require(isinstance(row[key], str) and len(row[key]) == 64
                    and all(char in "0123456789abcdef" for char in row[key]), "INVALID_FONT_QUALIFICATION_IDENTITY")
        source = resource_reader.snapshot(f'{family}/{row["codepoint"]}.xml')
        same(row, glyph_record(source, row["codepoint"]), "FONT_QUALIFICATION_SOURCE_EVIDENCE_MISMATCH")
    qualified_outlines = {row["codepoint"]: row["outline_sha256"] for row in rows}
    pages = audit["pages"]
    require(audit["all_primary_only"] is True, "NON_SELECTED_FONT_USE")
    for key in ("referenced_use_count", "primary_use_count", "provider_use_count", "non_provider_use_count", "undeclared_use_count", "ambiguous_use_count"):
        require(audit[key] == sum(page[key] for page in pages), "FONT_AUDIT_AGGREGATE_MISMATCH", key)
    require(audit["referenced_use_count"] == audit["primary_use_count"] > 0, "FONT_AUDIT_AGGREGATE_MISMATCH")
    for page in pages:
        for fingerprint in page["fingerprints"]:
            require(fingerprint["codepoint"] in qualified_outlines, "ACTUAL_GLYPH_NOT_RESOURCE_QUALIFIED")
            require(fingerprint["sha256"] == qualified_outlines[fingerprint["codepoint"]],
                    "ACTUAL_GLYPH_SELECTED_RESOURCE_MISMATCH")
    performed = audit["performed_pitch"]
    if any(event.kind == "rhythm" for event in score.events):
        from score_data_generator.notation.rhythm_slash import native_performance_not_computed
        same(performed, native_performance_not_computed(), "RHYTHM_SLASH_NATIVE_PERFORMANCE_SCOPE")
        return
    if score.profile.is_grouped:
        from score_data_generator.rendering.performance_grouped import verify_grouped_native_performance
        verify_grouped_native_performance(score, performed, engraving)
        return
    if score.profile.is_percussion:
        from score_data_generator.core.percussion import performance_not_computed
        same(performed, performance_not_computed(score), "UNPITCHED_PERFORMANCE_SCOPE_MISMATCH")
        return
    if score.profile.expanded_notation:
        from score_data_generator.rendering.performance_v2 import verify_score_performance_evidence
        verify_score_performance_evidence(score, engraving, performed)
        return
    verified = verify_performed_pitch_evidence(score,
        base64.b64decode(performed["midi_base64"], validate=True), performed["element_values"])
    same({key: value for key, value in performed.items() if key not in {"midi_base64", "element_values"}},
         verified, "PERFORMED_PITCH_EVIDENCE_MISMATCH")


def _validate(stage: Path, metadata: dict, parent: dict, request: dict, plan: FactoryPlan,
              runtime_identity: dict, contexts: dict | None, verify_existing: bool,
              resource_root: Path | None, verification_text_outliner, verification_resource_reader,
              *, view_spec=None, additional_paths=()) -> dict:
    from score_data_generator.mei.general import write_general_mei
    from score_data_generator.rendering.general_options import general_options

    directory(stage, "candidate staging")
    plan.validate()
    _binding(request, plan.request(parent), "IMMUTABLE_REQUEST_BINDING_MISMATCH")
    for key, expected in (("request_sha256", canonical_sha256(request)), ("parent_sha256", canonical_sha256(parent)),
                          ("resource_binding", plan.content["resource_binding"]), ("runtime_identity", runtime_identity)):
        _binding(metadata.get(key), expected, "CANDIDATE_" + key.upper() + "_MISMATCH")
    require(verify_existing or contexts is not None, "SHARED_VALIDATION_CONTEXT_REQUIRED")
    require(verification_text_outliner is None or (verify_existing and contexts is None),
            "VERIFICATION_TEXT_CONTEXT_NOT_FOR_NORMAL_GENERATION")
    require(verification_resource_reader is None or (verify_existing and contexts is None),
            "VERIFICATION_RESOURCE_CONTEXT_NOT_FOR_NORMAL_GENERATION")
    require(metadata.get("frozen_runtime_executed") is False and metadata.get("training_admitted") is False,
            "UNAUTHORIZED_EXECUTION_OR_ADMISSION_CLAIM")
    require(metadata.get("general_reference_reads_blocked") is True, "GENERAL_READER_BOUNDARY_MISSING")
    semantic = record(stage / "semantic.json")
    score = Score.from_mapping(semantic)
    same(score.as_mapping(), semantic, "SEMANTIC_ROUNDTRIP_MISMATCH")
    projected_layout = None
    source_semantic = None
    if view_spec is not None:
        from score_data_generator.composition.general import compose_general
        from .score_view_products import source_projection
        source, source_layout = compose_general(request)
        source_semantic = source.as_mapping()
        expected_score, projected_layout, parent = source_projection(source, source_layout, parent, view_spec)
        same(score.as_mapping(), expected_score.as_mapping(), "REQUIRED_VIEW_SOURCE_PROJECTION_MISMATCH")
    for key in ("score_id", "seed", "split", "family", "input_plan_id"):
        _binding(semantic[key], request[key], "SEMANTIC_REQUEST_IDENTITY_MISMATCH")
    require(metadata["split"] == score.split and metadata["split_family"] == score.score_id, "PARENT_SPLIT_LINEAGE_MISMATCH")
    require(metadata["semantic_sha256"] == score.semantic_sha256, "SEMANTIC_RECORD_IDENTITY_MISMATCH")
    same(metadata["music"], observe_music(semantic), "OBSERVED_MUSIC_MISMATCH")
    v5 = plan.content["schema_version"] in {"sdg_factory_plan"}
    if v5:
        from score_data_generator.planning.joint_observations import source_joint_facts
        same(metadata["joint_source_facts"], source_joint_facts(semantic, parent), "JOINT_SOURCE_FACTS_BINDING")
    require(metadata["semantic_fingerprint"] == musical_fingerprint(semantic), "MUSICAL_FINGERPRINT_MISMATCH")
    if contexts is not None:
        same(contexts["score"].as_mapping(), semantic, "SHARED_SCORE_CONTEXT_MISMATCH")
        text_outliner = contexts["text_outliner"]
        resource_reader = contexts["resource_reader"]
    else:
        resource_reader = verification_resource_reader
        require(resource_reader is not None, "VERIFIED_RESOURCE_READER_REQUIRED")
        text_outliner = verification_text_outliner
        if text_outliner is None:
            require(resource_root is not None, "VERIFIED_TEXT_RESOURCE_ROOT_REQUIRED")
            from score_data_generator.rendering.text_outline import TextOutliner
            text_outliner = TextOutliner(resource_root, reader=resource_reader)
    _binding(resource_reader.membership_sha256, plan.content["resource_binding"]["resource_membership_sha256"],
             "RESOURCE_READER_MEMBERSHIP_BINDING_MISMATCH")
    text_qualification = text_outliner.qualify(semantic, parent.get('print_page_layout', parent.get("intent", {}).get("page_layout")))
    text_policy = plan.content["resource_binding"]["text_policy"]
    _binding(text_qualification["css_sha256"], text_policy["sha256"], "TEXT_RESOURCE_IDENTITY_MISMATCH")
    require(text_qualification["requirements"]["profile"] == text_policy["profile"]
            and text_policy["system_fonts"] == "FORBID", "UNBOUND_TEXT_RESOURCE_POLICY")
    renders = metadata["renders"]
    same([row["font_id"] for row in renders], parent["fonts"], "PLANNED_FONT_VARIANTS_MISMATCH")
    expected_paths = {"semantic.json", *additional_paths}
    all_children = {(row["font_id"], row["page_no"], capture_slot_id(row)): row for row in metadata["children"]}
    require(len(all_children) == len(metadata["children"]), "DUPLICATE_CHILD_ROLE")
    consumed = set()
    checked_pages = checked_notes = 0
    pages_by_font = {}
    engravings = {}
    register_intent = request.get("intent", {}).get("registers")
    planned_layout = projected_layout
    if projected_layout is not None:
        pass
    elif score.profile.is_grouped or score.profile.is_percussion:
        from score_data_generator.composition.general import compose_general
        expected_score, planned_layout = compose_general(request)
        same(score.as_mapping(), expected_score.as_mapping(), "GROUPED_REQUEST_SEMANTIC_BINDING")
    elif register_intent is not None:
        from score_data_generator.composition.expanded_structure import layout
        planned_layout = layout(score, request["intent"], request["engraving_seed"])
    for render in renders:
        font_id = render["font_id"]
        folder = "fonts/" + font_id
        output = stage / folder
        require(render["directory"] == folder and render["page_count"] == parent["page_count"], "FONT_RENDER_DIRECTORY_OR_PAGE_MISMATCH")
        font = plan.content["resource_binding"]["font_candidates"][font_id]
        require(render["font_family"] == font["family"], "FONT_FAMILY_BINDING_MISMATCH")
        engraving = EngravingPlan.from_mapping(record(output / "engraving.json"), score)
        engravings[font_id] = engraving
        require(engraving.font_id == font_id and engraving.font_family == font["family"], "ENGRAVING_FONT_BINDING_MISMATCH")
        expected_layout = planned_layout
        from score_data_generator.core.page_fit import selected as fit_selected, verify_selection as verify_fit, apply_candidate as apply_fit
        if fit_selected(engraving):
            selected=verify_fit(render.get('page_fit'),score,engraving)
            require('layout' not in render,'PAGE_FIT_LEGACY_EVIDENCE_CONFLICT')
            if expected_layout is not None:expected_layout=apply_fit(score,expected_layout,selected)
        elif "layout_candidates" in parent:
            from score_data_generator.core.layout_candidates import verify_layout_selection, apply_layout_candidate
            selected = verify_layout_selection(render["layout"], parent, score, engraving)
            if expected_layout is not None:
                expected_layout = apply_layout_candidate(expected_layout, selected, score=score,
                    baseline_conflicts=render["layout"].get("baseline_conflicts", []))
        if planned_layout is not None:
            from dataclasses import replace
            same(engraving.as_mapping(), replace(expected_layout, font_id=font_id, font_family=font["family"]).as_mapping(),
                "ENGRAVING_INTENT_SEED_LAYOUT_MISMATCH")
        if contexts is not None:
            same(engraving.as_mapping(), contexts["engraving_by_font"][font_id].as_mapping(), "SHARED_ENGRAVING_CONTEXT_MISMATCH")
        require(payload(output / "score.mei") == write_general_mei(score, engraving), "MEI_SEMANTIC_SERIALIZATION_MISMATCH")
        expected_paths.update({folder + "/engraving.json", folder + "/score.mei"})
        if (output/'native-return.json').exists():
            # An explicit retained-print run may preserve this actual return
            # before another view fails. It is evidence, never a success seal.
            receipt=record(output/'native-return.json')
            _validate_native_return(receipt, semantic, engraving.as_mapping(), render)
            expected_paths.add(folder+'/native-return.json')
        grouped = score.profile.is_grouped
        from score_data_generator.core.tablature import is_tab_view
        from score_data_generator.notation.tab_controls import event_binding
        options = general_options(engraving.as_mapping(), font_id,
            tab_event_anchors=any(event_binding(semantic, control) is not None
                for control in semantic.get('notation_controls', ())),
                percussion_techniques=semantic.get('percussion_technique_plan') is not None,
            harmonics=bool(getattr(getattr(score.musical,"instrument_techniques",None),"harmonics",())),
                notation_occurrences=score.musical_notation is not None
                and (score.musical_notation.occurrence_plan is not None or score.musical_notation.symbol_plan is not None),
            time_controls=score.time_controls,
            expression_plan=score.musical_notation is not None and score.musical_notation.expression_plan is not None,
            repedal=getattr(getattr(score,"musical",None),"pedal_timeline",None) is not None,
            percussion=(score.profile.is_percussion
                        or (grouped and any(staff.sound_kind == "unpitched" for staff in score.staves))),
            grouped=grouped, musical=score.profile.is_musical,
            musical_notation=score.profile.is_musical and score.musical.notation is not None,
            common_pitched_notation=score.musical_notation is not None
                and score.musical_notation.policy_id == "common-pitched-notation-v1", tablature=is_tab_view(score),
            beat_repeat_chain=score.musical is not None and score.musical.beat_repeats is not None
                and score.musical.beat_repeats.policy.policy_id == "previous-beat-repeat-v2",
            rhythm_slash=any(event.kind == "rhythm" for event in score.events),
            piano_hands=score.as_mapping().get('piano_hand_plan') is not None,
            fingering_plan=score.as_mapping().get('fingering_plan') is not None,
            cue_overlay=(score.as_mapping().get('view_projection') or {}).get('cue_overlay'),
            ensemble_display=(score.as_mapping().get('view_projection') or {}).get('kind')=='ensemble_display')
        if engraving.last_system_justification == "force_full_width":
            options["minLastJustification"] = 0.0
        same(render["effective_options"], options, "RENDER_OPTIONS_BINDING_MISMATCH")
        audit = render["provider_audit"]
        _qualification(audit, score, font_id, font["family"], resource_reader, engraving)
        text_audit = render["text_audit"]
        same(text_audit["qualification"], text_qualification, "SCORE_TEXT_QUALIFICATION_MISMATCH")
        require(text_audit["system_font_access"] == "FORBIDDEN" and text_audit["fallback_count"] == 0
                and text_audit["disposition"] == "RESOURCE_AND_ACTUAL_USE_QUALIFIED",
                "UNAUTHORIZED_TEXT_FONT_ACCESS")
        require(len(text_audit["pages"]) == parent["page_count"], "TEXT_AUDIT_PAGE_CARDINALITY_MISMATCH")
        require(text_audit["glyph_count"] == sum(page["glyph_count"] for page in text_audit["pages"]),
                "TEXT_AUDIT_AGGREGATE_MISMATCH")
        require(len(render["pages"]) == len(audit["pages"]) == parent["page_count"], "PAGE_AUDIT_CARDINALITY_MISMATCH")
        events, notes = [], []
        visual_relations = Counter()
        pages_by_font[font_id] = []
        for page_no in range(1, parent["page_count"] + 1):
            prefix = f"page_{page_no:03d}"
            expected_paths.update(folder + "/" + suffix for suffix in (
                f"render/{prefix}.raw.svg", f"render/{prefix}.svg", f"raster/{prefix}.png",
                f"{prefix}.visual.json", f"{prefix}.alignment.json", f"{prefix}.staff.json"))
            context = contexts["pages"][(font_id, page_no)] if contexts is not None else _existing_context(output, page_no, score, engraving, register_intent)
            pages_by_font[font_id].append(context)
            context = {**context, "text_outliner": text_outliner, "text_qualification": text_qualification,
                       "text_page_audit": text_audit["pages"][page_no - 1]}
            visual, staff, page_events, page_notes = validate_page(output, page_no, score, engraving,
                context, render["pages"][page_no - 1], audit["pages"][page_no - 1],
                **({"register_intent": register_intent} if register_intent is not None else {}))
            engraving_mapping = engraving.as_mapping()
            if 'technique_text' in engraving_mapping.get('page_layout', {}):
                from score_data_generator.dataset.technique_presentation import validate_clean
                validate_clean(semantic, engraving_mapping['page_layout'], visual,
                    record(output / (prefix + '.alignment.json')), staff, engraving=engraving_mapping)
            if v5:
                from score_data_generator.planning.joint_observations import page_joint_facts
                same(render["pages"][page_no - 1]["joint_page_facts"], page_joint_facts(staff, visual),
                    "JOINT_ACTUAL_PAGE_FACTS_BINDING")
            events.extend(page_events)
            notes.extend(page_notes)
            visual_relations.update(row["kind"] for row in visual["relations"])
            checked_pages += 1
            checked_notes += len(page_notes)
            for preset in plan.content["variants"]:
                if preset == "clean":
                    continue
                key = (font_id, page_no, preset)
                require(key in all_children, "MISSING_PLANNED_CHILD")
                expected_paths.update(validate_child(stage, all_children[key], parent=parent, font_id=font_id,
                    page_no=page_no, preset=preset, clean_png=output / "raster" / (prefix + ".png"), staff=staff, visual=visual))
                consumed.add(key)
        same(sorted(events), sorted(event.event_id for event in score.events), "GLOBAL_EVENT_PAGE_COVERAGE_MISMATCH")
        from score_data_generator.notation.measure_repeats import individually_printed_note_ids
        from score_data_generator.notation.beat_repeats import represented_event_ids as beat_represented_event_ids
        graph = score.as_mapping()
        beat_targets = beat_represented_event_ids(graph, engraving)
        beat_notes = {note["note_id"] for event in graph["events"]
            if event["event_id"] in beat_targets for note in event["notes"]}
        expected_notes = [identity for identity in individually_printed_note_ids(graph, engraving=engraving)
            if identity not in beat_notes]
        same(sorted(notes), sorted(expected_notes), "GLOBAL_TONE_PAGE_COVERAGE_MISMATCH")
        same(render["visual_relation_counts"], dict(sorted(visual_relations.items())), "OBSERVED_VISUAL_RELATION_COUNT_MISMATCH")
    capture_evidence = None
    if "capture_specs" in parent:
        from score_data_generator.execution.capture_quality import validate_products
        paths, capture_evidence = validate_products(stage, metadata, parent, score, plan,
            pages_by_font, engravings, contexts)
        expected_paths.update(paths)
        consumed = set(all_children)
    require(consumed == set(all_children), "UNPLANNED_CHILD_ROLE")
    if "instrumentation" in semantic or (semantic.get("view_projection") or {}).get("kind") == "compact_satb":
        from .declared_graph_quality import validate_declared_graphs
        validate_declared_graphs(stage, semantic, metadata, pages_by_font, source_semantic)
    inventory = content_inventory(stage)
    same(sorted(row["path"] for row in inventory), sorted(expected_paths), "MISSING_OR_UNPLANNED_OUTPUT_ROLE")
    extra = {}
    if any('page_fit' in r for r in renders):
        extra['validated_page_fit_sha256']=canonical_sha256([
            {'font_id':r['font_id'],'page_fit':r['page_fit']} for r in renders])
    elif "layout_candidates" in parent:
        extra["validated_layout_sha256"] = canonical_sha256([
            {"font_id": r["font_id"], "layout": r["layout"]} for r in renders])
    if capture_evidence is not None:
        if verify_existing:
            same(metadata.get("capture_quality"), capture_evidence, "CAPTURE_QUALITY_RECORD_MISMATCH")
        else:
            metadata["capture_quality"] = capture_evidence
        extra["validated_capture_sha256"] = canonical_sha256(capture_evidence)
    if "intent" in request:
        from score_data_generator.planning.breadth import observe_breadth
        breadth = observe_breadth(score, parent, pages_by_font, engravings=engravings)
        same(metadata["breadth"], breadth, "OBSERVED_NOTATION_BREADTH_MISMATCH")
        require(breadth["status"] == "PASSED", "REQUESTED_NOTATION_TARGET_UNSATISFIED",
            ",".join(breadth["missing_targets"] + breadth["register_failures"]))
        extra["validated_breadth_sha256"] = canonical_sha256(breadth)
        from score_data_generator.execution.readability_quality import readability_rows
        extra["validated_readability_sha256"] = canonical_sha256(readability_rows(metadata, parent))
    return {"status": "PASSED", "validated_payload_sha256": canonical_sha256(inventory),
            "checked_pages": checked_pages, "checked_noteheads": checked_notes,
            "checked_children": len(consumed), "shared_index_reused": contexts is not None, **extra}


def validate_candidate(stage: Path, metadata: dict, parent: dict, request: dict, plan: FactoryPlan,
                       runtime_identity: dict, *, contexts: dict | None = None, verify_existing: bool = False,
                       resource_root: Path | None = None, text_outliner=None, resource_reader=None) -> dict:
    try:
        if plan.content["schema_version"] == "sdg_factory_plan":
            from .score_view_quality import validate_view_bundle
            return validate_view_bundle(stage, metadata, parent, request, plan, runtime_identity,
                contexts, verify_existing, resource_root, text_outliner, resource_reader, _validate)
        return _validate(stage, metadata, parent, request, plan, runtime_identity, contexts, verify_existing,
                         resource_root, text_outliner, resource_reader)
    except (CandidateRejected, IntegrityError):
        raise
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError) as exc:
        raise CandidateRejected("CANDIDATE_QUALITY_INVALID", f"{type(exc).__name__}: {exc}") from exc
