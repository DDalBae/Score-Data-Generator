"""One general producer context, with mandatory actual truth before publication."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import time

from score_data_generator.contracts import canonical_sha256
from score_data_generator.execution.read_boundary import install_general_read_boundary
from score_data_generator.filesystem.records import write_json
from score_data_generator.planning.observed import musical_fingerprint, observe_music
from score_data_generator.planning.plan_profile import plan_profile


class FactoryProducer:
    def __init__(self, resource_root: str, repository_root: str,
                 resource_binding: dict, runtime_identity: dict, resource_inventory: list,
                 retained_print: dict | None = None):
        install_general_read_boundary(Path(repository_root))
        from score_data_generator.filesystem.safety import IntegrityError
        if canonical_sha256(resource_inventory) != resource_binding["resource_membership_sha256"]:
            raise IntegrityError("WORKER_RESOURCE_MEMBERSHIP_BINDING_MISMATCH")
        from score_data_generator.rendering.active_engine import ActiveRenderer
        self.renderer = ActiveRenderer(Path(resource_root), expected_resource_rows=resource_inventory,
            expected_membership_sha256=resource_binding["resource_membership_sha256"])
        self.resource_binding = resource_binding
        self.runtime_identity = runtime_identity
        self.retained_print = retained_print
        self._retained_print_run = None

    def produce(self, payload: dict) -> dict:
        from score_data_generator.dataset.validation_session import source_validation_scope
        with source_validation_scope(fresh=True):
            return self._produce_with_diagnostics(payload)

    def _produce_with_diagnostics(self, payload: dict) -> dict:
        profile = plan_profile(payload["plan"]["schema_version"])
        if profile.rejection_diagnostic_version is None:
            return self._produce(payload)
        initial_calls = self.renderer.native_load_calls
        self._diagnostic_fonts = []
        try:
            if self.retained_print is None:
                result = self._produce(payload)
            else:
                from .retained_print import retained_print_run
                with retained_print_run(self.retained_print,payload,self.runtime_identity) as retained:
                    self._retained_print_run = retained
                    try:
                        result = self._produce(payload)
                    finally:
                        self._retained_print_run = None
            if profile.native_call_observation:
                # Execution observation, excluded from deterministic payload
                # identity like wall timings; count actual loadData entries.
                result["timing"]["native_load_calls"] = self.renderer.native_load_calls - initial_calls
            return result
        except BaseException as exc:
            from score_data_generator.execution.rejection_diagnostics import worker_diagnostic
            exc.rejection_diagnostic = worker_diagnostic(
                self.renderer.native_load_calls - initial_calls, self._diagnostic_fonts,
                core_version=profile.rejection_diagnostic_version)
            raise

    def _record_layout_diagnostic(self, payload, parent, font_id, attempts):
        profile = plan_profile(payload["plan"]["schema_version"])
        if profile.rejection_diagnostic_version is not None:
            row = {"font_id": font_id, "attempts": attempts}
            if profile.score_views:
                row["view_id"] = parent.get("score_view_id", "full_score")
            self._diagnostic_fonts.append(row)

    def _produce(self, payload: dict) -> dict:
        if plan_profile(payload["plan"]["schema_version"]).score_views:
            from .score_view_products import produce_score_views
            return produce_score_views(self, payload)
        return self._finish(payload, self._prepare(payload))

    def _prepare(self, payload: dict, *, projected=None) -> dict:
        from score_data_generator.composition.general import compose_general
        from score_data_generator.visual.extraction import extract_visual
        from score_data_generator.geometry.pitch_alignment import staff_truth

        started = time.perf_counter()
        root = Path(payload["output_root"])
        if not root.is_dir() or any(root.iterdir()):
            raise ValueError("NONEMPTY_PRODUCER_STAGING")
        request, parent, variants = payload["request"], payload["parent"], payload["variants"]
        capture = "capture_specs" in parent
        if projected is None:
            score, original_engraving = compose_general(request)
        else:
            score, original_engraving, parent = projected
        score.validate()
        original_engraving.validate(score)
        semantic = score.as_mapping()
        write_json(root / "semantic.json", semantic)
        timing = {"composition_ms": (time.perf_counter() - started) * 1000,
            "mei_ms": 0.0, "mei_baseline_ms": 0.0, "mei_candidate_ms": 0.0,
            "mei_verify_ms": 0.0, "mei_calls": 0,
            "render_ms": 0.0, "raster_ms": 0.0, "index_ms": 0.0,
            "visual_ms": 0.0, "staff_ms": 0.0, "degradation_ms": 0.0}
        renders, children, pending_children = [], [], []
        contexts = {"score": score, "engraving_by_font": {}, "pages": {},
            "resource_reader": self.renderer.resource_reader, "capture_payloads": {}, "documents": {}}
        for font_id in parent["fonts"]:
            font = self.resource_binding["font_candidates"][font_id]
            engraving = replace(original_engraving, font_id=font_id, font_family=font["family"])
            output = root / "fonts" / font_id
            output.mkdir(parents=True)
            from score_data_generator.execution.layout_recovery import render_clean_font
            # A projected view can have a narrower register intent than its
            # parent. Preserve the independent worker check in that case.
            registers = request.get("intent", {}).get("registers")
            selected_pages = ({} if "_page_fit_plans" in payload and "intent" in request
                and canonical_sha256(registers) == canonical_sha256(parent.get("intent", {}).get("registers"))
                else None)
            try:
                engraving, rendered, readability, text_readability, layout_timing, layout_evidence = render_clean_font(
                    self.renderer, score, engraving, output, parent, payload["plan"]["budgets"], capture=capture,
                    **({'retained_run':self._retained_print_run} if self._retained_print_run is not None else {}),
                    **({'fit_plan':payload['_page_fit_plans'][parent.get('score_view_id','full_score')],
                        'selected_pages':selected_pages,
                        'fit_root':payload['_page_fit_root']/parent.get('score_view_id','full_score')/font_id}
                        if '_page_fit_plans' in payload else {}))
            except BaseException as exc:
                self._record_layout_diagnostic(payload, parent, font_id, getattr(exc, "layout_attempts", []))
                raise
            self._record_layout_diagnostic(payload, parent, font_id,
                layout_evidence["attempts"] if layout_evidence else [])
            contexts["engraving_by_font"][font_id] = engraving
            contexts["text_outliner"] = self.renderer.text_outliner
            for key, value in layout_timing.items():
                timing[key] += value
            all_events, all_notes, visual_relations = [], [], Counter()
            page_rows = []
            engraving_mapping = engraving.as_mapping()
            if selected_pages is not None:
                from score_data_generator.filesystem.safety import IntegrityError
                if set(selected_pages) != set(range(1, parent["page_count"] + 1)):
                    raise IntegrityError("PAGE_FIT_SELECTED_PAGE_MEMBERSHIP")
                score_hash = canonical_sha256(semantic)
                engraving_hash = canonical_sha256(engraving_mapping)
            for page in rendered.pages:
                tick = time.perf_counter()
                occupancy = None
                if selected_pages is not None:
                    truth, staff, occupancy = selected_pages.pop(page.page_no).materialize(
                        page, score_hash, engraving_hash, registers, readability[page.page_no])
                    timing["fit_pages_reused"] = timing.get("fit_pages_reused", 0) + 1
                    timing["fit_transfer_ms"] = timing.get("fit_transfer_ms", 0.) + (time.perf_counter() - tick) * 1000
                    tick = time.perf_counter()
                else:
                    truth = extract_visual(page.index, score, engraving, page.page_no)
                    timing["visual_ms"] += (time.perf_counter() - tick) * 1000
                    tick = time.perf_counter()
                    staff = staff_truth(page.index, truth["visual_truth"]["page_id"], score, truth["noteheads"],
                        engraving=engraving,
                        **({"visual_truth": truth["visual_truth"], "register_intent": registers}
                           if "intent" in request else {}))
                contexts["pages"][(font_id, page.page_no)] = {"index": page.index,
                    "engraving": engraving.as_mapping(),
                    **truth, "staff_truth": staff, "raster_evidence": deepcopy(page.raster_evidence),
                    "finalized_context": page.finalized_context}
                timing["staff_ms"] += (time.perf_counter() - tick) * 1000
                prefix = f"page_{page.page_no:03d}"
                for name, value in (("visual", truth["visual_truth"]), ("alignment", truth["alignment"]), ("staff", staff)):
                    write_json(output / f"{prefix}.{name}.json", value)
                if capture:
                    from score_data_generator.supervision.staff_targets import clean_staff_targets
                    from score_data_generator.execution.capture_products import write_targets
                    targets = clean_staff_targets(page.index, staff)
                    contexts["pages"][(font_id, page.page_no)]["staff_targets"] = targets
                    write_targets(output / f"{prefix}.staff_targets", targets)
                all_events.extend(truth["alignment"]["event_ids"])
                all_notes.extend(row["tone_id"] for row in truth["noteheads"])
                visual_relations.update(row["kind"] for row in truth["visual_truth"]["relations"])
                page_rows.append({"page_no": page.page_no, "page_id": truth["visual_truth"]["page_id"],
                    "raster_evidence": deepcopy(page.raster_evidence),
                    "raster_size": list(page.index.raster_size), "noteheads": len(truth["noteheads"]),
                    "relation_fragment_count": sum(len(r["fragments"]) for r in truth["visual_truth"]["relations"]),
                    **({"readability": readability[page.page_no]} if readability else {}),
                    **({"text_readability": text_readability[page.page_no]} if capture else {})})
                if engraving.layout is not None and engraving.layout.page_layout is not None:
                    from score_data_generator.geometry.page_occupancy import measure_page_occupancy
                    from score_data_generator.execution.outcomes import CandidateRejected
                    if occupancy is None:
                        occupancy = measure_page_occupancy(semantic, engraving_mapping,
                            truth["visual_truth"], staff,
                            collision_status=readability.get(page.page_no, {}).get("status", "NOT_COMPUTED"))
                    page_rows[-1]["page_occupancy"] = occupancy
                    if occupancy["status"] != "PASSED":
                        raise CandidateRejected("PAGE_LAYOUT_DEBT", repr(occupancy["debt_reasons"]))
                from score_data_generator.dataset.music_density import requested as density_requested
                if density_requested(semantic):
                    from score_data_generator.dataset.printed_density import measure_printed_density
                    page_rows[-1]["music_density"] = measure_printed_density(semantic, engraving.as_mapping(),
                        truth["visual_truth"], staff)
                if plan_profile(payload["plan"]["schema_version"]).joint_facts:
                    from score_data_generator.planning.joint_observations import page_joint_facts
                    page_rows[-1]["joint_page_facts"] = page_joint_facts(staff, truth["visual_truth"])
                pending_children.append((output, page, staff, truth["visual_truth"], font_id))
            expected_events = [event.event_id for event in score.events]
            from score_data_generator.notation.measure_repeats import individually_printed_note_ids
            from score_data_generator.notation.beat_repeats import represented_event_ids as beat_represented_event_ids
            beat_targets = beat_represented_event_ids(semantic, engraving)
            beat_notes = {note["note_id"] for event in semantic["events"]
                if event["event_id"] in beat_targets for note in event["notes"]}
            expected_notes = [identity for identity in individually_printed_note_ids(semantic, engraving=engraving)
                if identity not in beat_notes]
            if sorted(all_events) != sorted(expected_events) or sorted(all_notes) != sorted(expected_notes):
                raise ValueError("GLOBAL_EVENT_NOTE_PAGE_OWNERSHIP_MISMATCH")
            if capture:
                from score_data_generator.visual.continuity import document_continuity
                document = document_continuity(score, engraving, [contexts["pages"][(font_id, n)]
                    for n in range(1, parent["page_count"] + 1)])
                contexts["documents"][font_id] = document
                write_json(output / "document.json", document)
            renders.append({"font_id": font_id, "font_family": font["family"], "directory": "fonts/" + font_id,
                "page_count": len(rendered.pages), "pages": page_rows,
                "provider_audit": {**rendered.provider_audit, "performed_pitch": rendered.performed_pitch},
                "text_audit": rendered.text_audit,
                "effective_options": rendered.effective_options,
                **({('page_fit' if 'plan' in layout_evidence else 'layout'): layout_evidence} if layout_evidence is not None else {}),
                "visual_relation_counts": dict(sorted(visual_relations.items()))})
        # Selected fonts belong to one parent: a later font's clean failure
        # must also precede degradation of an earlier font's valid pages.
        if capture:
            from score_data_generator.execution.capture_quality import clean_preflight
            clean_preflight(root, score, parent, contexts, renders, payload["plan"]["budgets"])
        return {"root": root, "score": score, "original_engraving": original_engraving,
            "parent": parent, "capture": capture, "contexts": contexts, "renders": renders,
            "pending_children": pending_children, "timing": timing, "started": started}

    def _finish(self, payload, state, *, validate=True):
        root, score, parent = state["root"], state["score"], state["parent"]
        capture, contexts, renders = state["capture"], state["contexts"], state["renders"]
        timing, started = state["timing"], state["started"]
        pending_children = state["pending_children"]
        request, variants, children = payload["request"], payload["variants"], []
        semantic = score.as_mapping()
        for output, page, staff, visual, font_id in pending_children:
            tick = time.perf_counter()
            if capture:
                # Clean capture products still need targets, document truth and
                # quality, but an empty selection has no child batch to admit.
                if parent["capture_specs"] == []:
                    continue
                if (self._retained_print_run is not None and self._retained_print_run.reuse_return
                        and self._retained_print_run.has_children(page,parent,font_id)):
                    children.extend(self._retained_print_run.restore_children(root,page,parent,font_id))
                    timing['degradation_ms'] += (time.perf_counter()-tick)*1000
                    continue
                from score_data_generator.execution.capture_products import produce_children
                budget = {}
                if any(slot.get("profile") == "single-page-optics-v1" for slot in parent["capture_specs"]):
                    from .page_memory import retained_clean_bytes
                    retained = state.get("capture_retained_bytes", retained_clean_bytes(renders))
                    budget["max_working_bytes"] = payload["plan"]["budgets"]["max_worker_buffer_bytes"] - retained
                children.extend(produce_children(root, page, staff, visual,
                    contexts["pages"][(font_id, page.page_no)]["staff_targets"], parent, font_id,
                    self.resource_binding, contexts["documents"][font_id], contexts["capture_payloads"], **budget))
            else:
                children.extend(self._children(output, page, staff, visual, parent, variants, font_id))
            timing["degradation_ms"] += (time.perf_counter() - tick) * 1000
        metadata = {"request_sha256": canonical_sha256(request), "parent_sha256": canonical_sha256(payload["parent"]),
            "semantic_sha256": score.semantic_sha256, "semantic_fingerprint": musical_fingerprint(semantic),
            "music": observe_music(semantic), "split": score.split, "split_family": score.score_id,
            "renders": renders, "children": children, "resource_binding": self.resource_binding,
            "runtime_identity": self.runtime_identity, "general_reference_reads_blocked": True,
            "frozen_runtime_executed": False, "training_admitted": False}
        if plan_profile(payload["plan"]["schema_version"]).joint_facts:
            from score_data_generator.planning.joint_observations import source_joint_facts
            metadata["joint_source_facts"] = source_joint_facts(semantic, parent)
        if "intent" in request:
            from score_data_generator.planning.breadth import observe_breadth
            metadata["breadth"] = observe_breadth(score, parent, {font: [contexts["pages"][(font, n)]
                for n in range(1, parent["page_count"] + 1)] for font in parent["fonts"]},
                engravings=contexts["engraving_by_font"])
        if capture:
            from score_data_generator.execution.capture_products import write_staff_view
            write_staff_view(root, metadata, parent)
        from score_data_generator.execution.candidate_quality import validate_candidate
        from score_data_generator.planning.factory import FactoryPlan
        tick = time.perf_counter()
        if validate:
            metadata["quality"] = validate_candidate(root, metadata, parent, request,
                FactoryPlan.from_mapping(payload["plan"]), self.runtime_identity, contexts=contexts)
        timing["quality_ms"] = (time.perf_counter() - tick) * 1000
        timing["total_ms"] = (time.perf_counter() - started) * 1000
        return {"metadata": metadata, "timing": timing}

    def _children(self, output, page, staff, truth, parent, variants, font_id):
        from score_data_generator.degradation.core_v1 import new_degradation
        rows = []
        clean_id = f'{parent["score_id"]}.{font_id}.p{page.page_no:03d}'
        for preset in variants:
            if preset == "clean":
                continue
            result = new_degradation(page.png.read_bytes(), staff, modern_truth=truth, preset=preset,
                seed=parent["variant_seeds"][preset], parent_id=clean_id,
                split_family=parent["score_id"], split=parent["split"])
            directory = output / preset / f"page_{page.page_no:03d}"
            directory.mkdir(parents=True)
            (directory / "page.png").write_bytes(result.png_bytes)
            (directory / "valid_mask.png").write_bytes(result.valid_mask_png)
            write_json(directory / "truth.json", result.truth)
            write_json(directory / "transform.json", result.metadata)
            rows.append({"child_id": clean_id + "." + preset, "clean_parent_id": clean_id,
                "composition_id": parent["score_id"], "split": parent["split"], "font_id": font_id,
                "page_no": page.page_no, "preset": preset, "directory": directory.relative_to(output.parent.parent).as_posix()})
        return rows
