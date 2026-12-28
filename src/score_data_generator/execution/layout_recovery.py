"""Finite actual native rendering attempts, distinct from worker retries."""
from dataclasses import dataclass, replace
import json
from score_data_generator.contracts import canonical_sha256
from score_data_generator.core.layout_candidates import (
    LAYOUT_POLICY, apply_layout_candidate, musical_projection, validate_layout_candidates,
)
from score_data_generator.core.local_layout import LOCAL_LAYOUT_POLICY, verify_visual_only_mei
from score_data_generator.execution.outcomes import CandidateRejected, failure
from score_data_generator.filesystem.records import write_json
from score_data_generator.filesystem.safety import IntegrityError
from score_data_generator.geometry.register_domain import OffPageStaffNote

RECOVERABLE_LAYOUT_REASONS = frozenset({
    "HARD_ENGRAVING_COLLISION", "HARD_TEXT_ENGRAVING_COLLISION",
})


def select_layout(candidates, attempt, *, max_attempts):
    """First passing immutable candidate wins; no infrastructure catch/retry."""
    validate_layout_candidates(candidates, max_attempts)
    records = []
    for candidate in candidates:
        row = {"candidate_id": candidate["candidate_id"],
            "candidate_sha256": canonical_sha256(candidate)}
        try:
            result = attempt(candidate)
        except BaseException as exc:
            reason = failure(exc)["reason_code"]
            record = {**row, "status": "REJECTED", "reason_code": reason}
            diagnostic_records = [*records, record]
            exc.layout_attempts = diagnostic_records
            if not isinstance(exc, CandidateRejected) or reason not in RECOVERABLE_LAYOUT_REASONS:
                raise
            records.append(record)
            continue
        records.append({**row, "status": "SELECTED", "reason_code": "PASSED"})
        return result, records
    error = CandidateRejected("LAYOUT_BUDGET_EXHAUSTED", repr(records))
    error.layout_attempts = records
    raise error


@dataclass(frozen=True, slots=True)
class FitPageTruth:
    """One attempted page, transferred only after the entire fit succeeds.

    Never serialized to an outcome. A retained render must still run all
    extraction and quality checks in the new operation. The private JSON
    snapshot separates mutable candidate objects from the producer's copy.
    """
    page_no: int
    score_sha256: str
    engraving_sha256: str
    register_sha256: str
    raster_sha256: str
    readability_sha256: str
    index_snapshot: tuple
    payload: bytes

    @classmethod
    def capture(cls, page, score_sha256, engraving_sha256, registers, readability, truth, staff, occupancy):
        from score_data_generator.rendering.validation_context import _index_snapshot
        snapshot = (page.finalized_context.index_snapshot if page.finalized_context is not None
                    else _index_snapshot(page.index))
        return cls(page.page_no, score_sha256, engraving_sha256, canonical_sha256(registers),
                   canonical_sha256(page.raster_evidence), canonical_sha256(readability), snapshot,
                   json.dumps((truth, staff, occupancy), allow_nan=False, ensure_ascii=False,
                              separators=(',', ':')).encode('utf-8'))

    def materialize(self, page, score_sha256, engraving_sha256, registers, readability):
        from hashlib import sha256
        from score_data_generator.filesystem.safety import read_regular
        from score_data_generator.rendering.validation_context import _index_snapshot
        if (self.page_no != page.page_no or self.score_sha256 != score_sha256
                or self.engraving_sha256 != engraving_sha256
                or self.register_sha256 != canonical_sha256(registers)
                or self.raster_sha256 != canonical_sha256(page.raster_evidence)
                or self.readability_sha256 != canonical_sha256(readability)
                or self.index_snapshot != _index_snapshot(page.index)
                or sha256(read_regular(page.final_svg, 'selected fit SVG')[0]).hexdigest()
                != page.index.payload_sha256):
            raise IntegrityError('PAGE_FIT_SELECTED_TRUTH_BINDING')
        return json.loads(self.payload)


def render_clean_font(renderer, score, original, output, parent, budgets, *, capture, fit_plan=None, fit_root=None,
                      retained_run=None, selected_pages=None):
    """Re-render only task staging before truth/children, preserving encoded breaks.

    Every attempt resets native options. R6 MEI remains byte-exact; the new R7
    policy permits only typed, source-owned visual differences in complete MEI.
    Staged failed raster files are replaced, never accepted records. The fixed
    encoded page count is checked before retry so no stale page can be retained.
    """
    from score_data_generator.core.page_fit import selected
    if selected(original):
        if retained_run is not None:
            retained_run.prepare_fit_cache(score,original,fit_plan,fit_root,renderer=renderer)
        return render_page_fit(renderer,score,original,output,parent,capture=capture,plan=fit_plan,
                               evidence_root=fit_root,selected_pages=selected_pages)
    if fit_plan is not None or fit_root is not None:raise IntegrityError('PAGE_FIT_ORPHAN_EXECUTION')
    import time
    from score_data_generator.mei.general import write_general_mei
    from score_data_generator.execution.readability_quality import (
        validate_clean_readability, validate_clean_text_readability,
    )

    exact_semantic = canonical_sha256(score.as_mapping())
    baseline_tick = time.perf_counter()
    original_mei = write_general_mei(score, original)
    baseline_ms = (time.perf_counter() - baseline_tick) * 1000
    candidates = parent.get("layout_candidates", [])
    local = bool(candidates and candidates[0].get("policy_id") == LOCAL_LAYOUT_POLICY)
    baseline_conflicts = []
    selected_mei, music_tokens_sha256 = original_mei, None
    timing = {"mei_ms": baseline_ms, "mei_baseline_ms": baseline_ms,
        "mei_candidate_ms": 0.0, "mei_verify_ms": 0.0, "mei_calls": 1,
        "render_ms": 0.0, "raster_ms": 0.0, "index_ms": 0.0}

    def attempt(candidate):
        nonlocal selected_mei, music_tokens_sha256
        engraving = original if candidate is None else apply_layout_candidate(original, candidate,
            score=score, baseline_conflicts=baseline_conflicts)
        engraving.validate(score)
        tick = time.perf_counter()
        mei = write_general_mei(score, engraving)
        elapsed = (time.perf_counter() - tick) * 1000
        timing['mei_candidate_ms'] += elapsed; timing['mei_ms'] += elapsed
        timing['mei_calls'] += 1
        tick = time.perf_counter()
        if local:
            music_tokens_sha256 = verify_visual_only_mei(original_mei, mei, engraving.local_visual)
        elif mei != original_mei:
            raise IntegrityError("LAYOUT_CHANGED_SOURCE_MEI_OR_ENCODED_BREAKS")
        timing['mei_verify_ms'] += (time.perf_counter() - tick) * 1000
        retained = None if retained_run is None else retained_run.inputs(score,engraving,mei,engraving.font_id)
        reuse_return=retained_run is not None and retained_run.reuse_return
        rendered = (retained_run.restore_render(renderer,score,engraving,mei,engraving.font_id,output)
            if reuse_return else renderer.render(mei, score, engraving, output, selected_font=engraving.font_id,
            **({'retained_pages':retained} if retained is not None else {})))
        if retained_run is not None and not reuse_return:
            # Persist actual returned provider/performance evidence before a
            # later required view can fail. This is not a success seal.
            write_json(output/'native-return.json', {'status':'NATIVE_RETURNED_PENDING_COMPLETE_PARENT_QUALITY',
                'semantic_sha256':exact_semantic, 'engraving_sha256':canonical_sha256(engraving.as_mapping()),
                'rendered':_fit_render_record(rendered,output),
                'retained_print_bytes':retained is not None,
                'performance_observation':'NEW_NATIVE_OBSERVATION'})
        timing["render_ms"] += rendered.timing["render_ms"]
        timing["raster_ms"] += rendered.timing["raster_ms"]
        timing["index_ms"] += rendered.timing["canonical_ms"]
        if canonical_sha256(score.as_mapping()) != exact_semantic:
            raise IntegrityError("LAYOUT_CHANGED_MUSICAL_CONTENT")
        if len(rendered.pages) != parent["page_count"]:
            raise CandidateRejected("ACTUAL_PAGE_BUDGET_MISMATCH")
        readability, text = {}, {}
        if "intent" in parent:
            if local:
                from score_data_generator.visual.readability import audit_readability
                for page in rendered.pages:
                    readability[page.page_no] = audit_readability(page.index, score)
                conflicts = [{**row, "page_no": page_no} for page_no, report in readability.items()
                    for row in report["hard_failures"]]
                if candidate["candidate_id"] == "baseline":
                    baseline_conflicts.extend(conflicts)
                if conflicts:
                    raise CandidateRejected("HARD_ENGRAVING_COLLISION", repr(conflicts[:3]))
            for page in rendered.pages:
                if not local:
                    readability[page.page_no] = validate_clean_readability(page.index, score)
                if capture:
                    text[page.page_no] = validate_clean_text_readability(page.index)
            rendered = replace(rendered, pages=tuple(
                replace(page, finalized_context=page.finalized_context.with_readability(
                    page.index, score, readability[page.page_no]))
                if page.finalized_context is not None else page for page in rendered.pages))
        selected_mei = mei
        return engraving, rendered, readability, text

    evidence = None
    if "layout_candidates" in parent:
        result, records = select_layout(parent["layout_candidates"], attempt,
            max_attempts=budgets["max_layout_attempts"])
        evidence = {"policy_id": candidates[0]["policy_id"],
            "musical_projection_sha256": canonical_sha256(musical_projection(score)),
            "selected_candidate_id": records[-1]["candidate_id"], "attempts": records}
        if local:
            evidence.update(baseline_conflicts=baseline_conflicts,
                mei_music_tokens_sha256=music_tokens_sha256)
    else:
        # Historical plans neither acquire new layout semantics nor extra tries.
        result = attempt(None)
    write_json(output / "engraving.json", result[0].as_mapping())
    (output / "score.mei").write_bytes(selected_mei)
    return (*result, timing, evidence)


def select_page_fit(plan, attempt):
    """Only typed finalizer/quality geometry rejection advances this prefix."""
    from score_data_generator.core.page_fit import REASONS
    from score_data_generator.rendering.layout_capacity import PageCapacityRejected
    records=[]
    for candidate in plan['candidates']:
        row={'candidate_id':candidate['candidate_id'],'candidate_sha256':canonical_sha256(candidate)}
        try:
            result=attempt(candidate)
        except BaseException as exc:
            reason=failure(exc)['reason_code']
            records.append({**row,'status':'REJECTED','reason_code':reason})
            exc.layout_attempts=list(records)
            if not (type(exc) is PageCapacityRejected or isinstance(exc,CandidateRejected) and reason in REASONS):raise
            continue
        records.append({**row,'status':'SELECTED','reason_code':'PASSED'})
        return result,records
    error=CandidateRejected('LAYOUT_CANDIDATES_EXHAUSTED',repr(records))
    error.layout_attempts=records
    raise error


def _fit_inventory(root):
    from .store import content_inventory
    return [row for row in content_inventory(root) if row['path'] != 'outcome.json']


def _fit_restore(root, outcome):
    """Load immutable render bytes; quality is independently rerun by the caller."""
    from score_data_generator.filesystem.safety import read_regular, safe_parts
    from score_data_generator.rendering.active_engine import ActiveRenderedPage, ActiveRenderResult
    from score_data_generator.rendering.svg_index import SvgIndex
    if _fit_inventory(root) != outcome['files']:
        raise IntegrityError('PAGE_FIT_RETAINED_BYTES_CHANGED')
    return _restore_render_record(root,outcome['rendered'])


def _restore_render_record(root, value):
    """Shared byte-bound reconstruction; callers validate provenance and quality."""
    from score_data_generator.filesystem.safety import read_regular, safe_parts
    from score_data_generator.rendering.active_engine import ActiveRenderedPage, ActiveRenderResult
    from score_data_generator.rendering.svg_index import SvgIndex
    pages=[]
    for row in value['pages']:
        paths={key:root.joinpath(*safe_parts(row[key],'fit cached page')) for key in ('raw_svg','final_svg','png')}
        index=SvgIndex(read_regular(paths['final_svg'],'fit cached SVG')[0],tuple(row['raster_evidence']['raster_size']))
        pages.append(ActiveRenderedPage(row['page_no'],**paths,index=index,raster_evidence=row['raster_evidence']))
    return ActiveRenderResult(tuple(pages),value['timing'],value['effective_options'],
        value['provider_audit'],value['performed_pitch'],value['text_audit'])


def _fit_render_record(rendered, root):
    return {**{key:getattr(rendered,key) for key in ('timing','effective_options','provider_audit','performed_pitch','text_audit')},
        'pages':[{'page_no':p.page_no,'raster_evidence':p.raster_evidence,
            **{key:getattr(p,key).relative_to(root).as_posix() for key in ('raw_svg','final_svg','png')}} for p in rendered.pages]}


def _fit_copy_selected(root, output):
    from score_data_generator.filesystem.safety import directory, read_regular, files
    from score_data_generator.filesystem.records import safe_mkdir_chain
    for name in ('render','raster'):
        directory(root/name,'fit successful bytes');directory(output,'font output')
        target=output/name
        if target.exists() or target.is_symlink():raise IntegrityError('PAGE_FIT_PROMOTION_COLLISION')
        safe_mkdir_chain(target)
        for source in files(root/name):
            destination=output/source.relative_to(root)
            safe_mkdir_chain(destination.parent)
            raw,node=read_regular(source,'fit selected source')
            with destination.open('xb') as stream:stream.write(raw)
            if read_regular(source,'fit selected source')!=(raw,node) or read_regular(destination,'fit selected copy')[0]!=raw:
                raise IntegrityError('PAGE_FIT_SELECTED_COPY_CHANGED')


def _fit_recheck_failure(renderer, score, engraving, parent, capture, root, reason):
    """Re-observe actual saved SVG; an editable failure claim cannot open native."""
    from score_data_generator.filesystem.safety import read_regular
    from score_data_generator.rendering.text_outline import TextOutliner
    from score_data_generator.rendering.general_finalize import finalize_general_svg
    from score_data_generator.rendering.layout_capacity import PageCapacityRejected
    from score_data_generator.rendering.page_centering import _index
    from .readability_quality import validate_clean_readability,validate_clean_text_readability
    from score_data_generator.visual.extraction import extract_visual
    from score_data_generator.geometry.pitch_alignment import staff_truth
    from score_data_generator.geometry.page_occupancy import measure_page_occupancy
    from score_data_generator.core.page_fit import REASONS
    semantic=score.as_mapping();mapping=engraving.as_mapping()
    outliner=None
    try:
        for page in range(1,engraving.page_count+1):
            raw=read_regular(root/f'render/page_{page:03d}.raw.svg','fit rejected actual raw SVG')[0]
            if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper() or b'\x00' in raw:
                raise IntegrityError('PAGE_FIT_REJECTED_RAW_XML')
            if outliner is None:
                outliner=renderer.text_outliner or TextOutliner(renderer.resource_root,reader=renderer.resource_reader)
                qualification=outliner.qualify(semantic,mapping['page_layout'])
            final=finalize_general_svg(raw.decode('utf8'),outliner,qualification,score=score,engraving=mapping)
            if read_regular(root/f'render/page_{page:03d}.svg','fit rejected actual final SVG')[0]!=final:
                raise IntegrityError('PAGE_FIT_REJECTED_RAW_FINAL_BINDING')
            index=_index(final,None)
            readability=validate_clean_readability(index,score)
            if capture:validate_clean_text_readability(index)
            truth=extract_visual(index,score,engraving,page)
            staff=staff_truth(index,truth['visual_truth']['page_id'],score,truth['noteheads'],
                visual_truth=truth['visual_truth'],register_intent=parent.get('intent',{}).get('registers'),engraving=engraving)
            from .text_quality import validate_document_technique_geometry
            if mapping['page_layout'].get('document_context') is not None:
                validate_document_technique_geometry(semantic,mapping,truth['visual_truth'],truth['alignment'],staff)
            occupancy=measure_page_occupancy(semantic,mapping,truth['visual_truth'],staff,collision_status=readability['status'])
            if occupancy['status']!='PASSED':raise CandidateRejected('PAGE_LAYOUT_DEBT',repr(occupancy['debt_reasons']))
    except OffPageStaffNote as exc:
        if reason == 'PAGE_LAYOUT_DEBT':
            return
        raise IntegrityError('PAGE_FIT_RETAINED_FAILURE_CHANGED') from exc
    except (PageCapacityRejected,CandidateRejected) as exc:
        actual=failure(exc)['reason_code']
        if actual==reason and actual in REASONS:return
        raise IntegrityError('PAGE_FIT_RETAINED_FAILURE_CHANGED') from exc
    raise IntegrityError('PAGE_FIT_RETAINED_FAILURE_NOT_REPRODUCED')


def render_page_fit(renderer,score,original,output,parent,*,capture,plan,evidence_root,selected_pages=None):
    import time
    from score_data_generator.core.page_fit import derive_candidates,apply_candidate,verify_music_mei
    from score_data_generator.mei.general import write_general_mei
    from score_data_generator.filesystem.records import safe_mkdir_chain,read_json
    from score_data_generator.filesystem.safety import directory,read_regular
    from .readability_quality import validate_clean_readability,validate_clean_text_readability
    from score_data_generator.visual.extraction import extract_visual
    from score_data_generator.geometry.pitch_alignment import staff_truth
    from score_data_generator.geometry.page_occupancy import measure_page_occupancy
    if selected_pages:
        raise IntegrityError('PAGE_FIT_NONEMPTY_PAGE_HANDOFF')
    expected=derive_candidates(score,original.layout.page_layout,original.page_count)
    if plan!=expected or evidence_root is None or original.font_id!='bravura':raise IntegrityError('PAGE_FIT_FROZEN_VIEW_BINDING')
    semantic=score.as_mapping();exact=canonical_sha256(semantic)
    baseline_tick=time.perf_counter()
    baseline=write_general_mei(score,original)
    baseline_ms=(time.perf_counter()-baseline_tick)*1000
    timing={'mei_ms':baseline_ms,'mei_baseline_ms':baseline_ms,
        'mei_candidate_ms':0.0,'mei_verify_ms':0.0,'mei_calls':1,
        'render_ms':0.0,'raster_ms':0.0,'index_ms':0.0}
    safe_mkdir_chain(evidence_root)
    plan_path=evidence_root/'plan.json'
    if plan_path.exists():
        if read_json(plan_path)!=plan:raise IntegrityError('PAGE_FIT_RESUME_PLAN_CHANGED')
    else:
        if any(evidence_root.iterdir()):raise IntegrityError('PAGE_FIT_UNSEALED_PRIOR_VIEW')
        write_json(plan_path,plan)
    def attempt(candidate):
        attempt_tick=time.perf_counter()
        destination=evidence_root/candidate['candidate_id']
        engraving=apply_candidate(score,original,candidate)
        tick=time.perf_counter()
        mei=write_general_mei(score,engraving)
        elapsed=(time.perf_counter()-tick)*1000
        timing['mei_candidate_ms']+=elapsed;timing['mei_ms']+=elapsed;timing['mei_calls']+=1
        tick=time.perf_counter()
        digest=verify_music_mei(baseline,mei)
        timing['mei_verify_ms']+=(time.perf_counter()-tick)*1000
        cached=None
        if destination.exists() or destination.is_symlink():
            directory(destination,'retained fit attempt')
            if not (destination/'outcome.json').exists():raise IntegrityError('PAGE_FIT_INCOMPLETE_ATTEMPT_NO_AUTOMATIC_NATIVE')
            cached=read_json(destination/'outcome.json')
            if (cached['candidate']!=candidate or _fit_inventory(destination)!=cached['files']
                or read_json(destination/'engraving.json')!=engraving.as_mapping()
                or read_regular(destination/'score.mei','fit retained MEI')[0]!=mei):
                raise IntegrityError('PAGE_FIT_RETAINED_ATTEMPT_BINDING')
            if 'failure' in cached:
                from score_data_generator.core.page_fit import REASONS
                reason=cached['failure']['reason_code']
                if not cached.get('recoverable_layout') or reason not in REASONS:
                    raise IntegrityError('PAGE_FIT_PRIOR_FATAL_OR_UNKNOWN_ATTEMPT')
                _fit_recheck_failure(renderer,score,engraving,parent,capture,destination,reason)
                raise CandidateRejected(reason,'retained exact failed layout attempt')
        else:
            safe_mkdir_chain(destination)
            write_json(destination/'engraving.json',engraving.as_mapping())
            with (destination/'score.mei').open('xb') as stream:stream.write(mei)
        tick=time.perf_counter()
        try:
            if cached is not None and renderer.text_outliner is None:
                # A fresh worker restoring native bytes still needs the actual
                # resource-backed outliner for independent clean admission.
                from score_data_generator.rendering.text_outline import TextOutliner
                renderer._text_outliner=TextOutliner(renderer.resource_root,reader=renderer.resource_reader)
            rendered=_fit_restore(destination,cached) if cached is not None else renderer.render(mei,score,engraving,destination,selected_font=engraving.font_id)
            if cached is not None:
                rendered=replace(rendered,timing={**{k:0.0 for k in rendered.timing},
                    'canonical_ms':(time.perf_counter()-tick)*1000})
            if canonical_sha256(score.as_mapping())!=exact:raise IntegrityError('PAGE_FIT_SOURCE_CHANGED')
            if len(rendered.pages)!=original.page_count:raise CandidateRejected('ACTUAL_PAGE_BUDGET_MISMATCH')
            readability={};text={}
            candidate_pages = {}
            mapping = engraving.as_mapping()
            engraving_hash = canonical_sha256(mapping)
            registers = parent.get('intent', {}).get('registers')
            for page in rendered.pages:
                readability[page.page_no]=validate_clean_readability(page.index,score)
                if capture:text[page.page_no]=validate_clean_text_readability(page.index)
                tick = time.perf_counter()
                truth=extract_visual(page.index,score,engraving,page.page_no)
                timing['visual_ms'] = timing.get('visual_ms', 0.0) + (time.perf_counter() - tick) * 1000
                tick = time.perf_counter()
                staff=staff_truth(page.index,truth['visual_truth']['page_id'],score,truth['noteheads'],
                    visual_truth=truth['visual_truth'],register_intent=registers,engraving=engraving)
                timing['staff_ms'] = timing.get('staff_ms', 0.0) + (time.perf_counter() - tick) * 1000
                from .text_quality import validate_document_technique_geometry
                if mapping['page_layout'].get('document_context') is not None:
                    validate_document_technique_geometry(semantic,mapping,truth['visual_truth'],truth['alignment'],staff)
                occupancy=measure_page_occupancy(semantic,mapping,truth['visual_truth'],staff,
                    collision_status=readability[page.page_no]['status'])
                if occupancy['status']!='PASSED':raise CandidateRejected('PAGE_LAYOUT_DEBT',repr(occupancy['debt_reasons']))
                if selected_pages is not None:
                    if page.page_no in candidate_pages:
                        raise IntegrityError('PAGE_FIT_DUPLICATE_PAGE')
                    candidate_pages[page.page_no] = FitPageTruth.capture(page, exact, engraving_hash,
                        registers, readability[page.page_no], truth, staff, occupancy)
        except BaseException as original_error:
            # The normal pitch, semantic ownership, frame and register checks precede
            # this exact geometry witness. Other clipped notation remains fatal to fit.
            exc = (CandidateRejected('PAGE_LAYOUT_DEBT', str(original_error))
                   if isinstance(original_error, OffPageStaffNote) else original_error)
            if cached is None:
                from score_data_generator.core.page_fit import REASONS
                from score_data_generator.rendering.layout_capacity import PageCapacityRejected
                reason=failure(exc)['reason_code']
                write_json(destination/'outcome.json',{'candidate':candidate,'failure':failure(exc),'elapsed_seconds':time.perf_counter()-attempt_tick,
                    'recoverable_layout':type(exc) is PageCapacityRejected or isinstance(exc,CandidateRejected) and reason in REASONS,
                    'files':_fit_inventory(destination)})
            if exc is not original_error:
                raise exc from original_error
            raise
        if cached is None:
            write_json(destination/'outcome.json',{'candidate':candidate,'status':'SELECTED',
                'elapsed_seconds':time.perf_counter()-attempt_tick,'rendered':_fit_render_record(rendered,destination),
                'files':_fit_inventory(destination)})
        _fit_copy_selected(destination,output)
        pages=[]
        for page in rendered.pages:
            pages.append(replace(page,raw_svg=output/page.raw_svg.relative_to(destination),
                final_svg=output/page.final_svg.relative_to(destination),png=output/page.png.relative_to(destination),
                finalized_context=page.finalized_context.with_readability(page.index,score,readability[page.page_no])
                if page.finalized_context is not None else None))
        rendered=replace(rendered,pages=tuple(pages))
        for target,key in [('render_ms','render_ms'),('raster_ms','raster_ms'),('index_ms','canonical_ms')]:timing[target]+=rendered.timing[key]
        return engraving,rendered,readability,text,mei,digest,candidate_pages
    result,records=select_page_fit(plan,attempt)
    engraving,rendered,readability,text,mei,digest,candidate_pages=result
    evidence={'plan':plan,'selected_candidate_id':records[-1]['candidate_id'],'attempts':records,'mei_music_tokens_sha256':digest}
    write_json(output/'engraving.json',engraving.as_mapping())
    with (output/'score.mei').open('xb') as stream:stream.write(mei)
    if selected_pages is not None:
        selected_pages.update(candidate_pages)
    return engraving,rendered,readability,text,timing,evidence
