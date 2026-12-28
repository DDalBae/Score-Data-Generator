"""Exact retained native returns and selected page-fit prefixes.

A rejected run and an unchanged primary view of a published parent use
different admission proofs. Neither substitutes for fresh downstream checks.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from score_data_generator.contracts import canonical_sha256
from score_data_generator.filesystem.operation_lock import operation_lock, checked_regular
from score_data_generator.filesystem.safety import read_regular, safe_parts, IntegrityError
from score_data_generator.filesystem.records import read_json


def _require(value, reason):
    if not value:
        raise IntegrityError('RETAINED_PRINT_' + reason)


def _record(journal, digest=None, *, run=None, parent=None):
    checked_regular(journal)
    raw = read_regular(journal, 'retained print preservation journal')[0]
    rows = []
    for line in raw.splitlines():
        row = json.loads(line)
        if digest is not None:
            if sha256(line).hexdigest() == digest:
                rows.append((line, row))
        elif (row.get('run_root') == str(run) and row.get('sample_id') == parent
                and row.get('status') == 'PRESERVED_RAW_STAGE'):
            rows.append((line, row))
    if digest is None and rows:
        # begin() may record ABSENT and two terminal cleanup hooks may record
        # the same retained inventory. Pin the first, only if every copy agrees.
        _require(all(r['files']==rows[0][1]['files'] and r.get('cleanup_called') is False
            for _,r in rows), 'CONFLICTING_PRESERVATION_RECORDS')
        rows=rows[:1]
    elif digest is not None and rows:
        # Terminal hooks may append the same exact journal line twice. The
        # pinned digest identifies bytes, not their occurrence count. No
        # differently encoded or newly generated claim replaces those bytes.
        _require(all(line == rows[0][0] for line, _ in rows), 'CONFLICTING_PINNED_RECORDS')
        rows=rows[:1]
    _require(len(rows) == 1, 'PRESERVATION_RECORD_MEMBERSHIP')
    line, row = rows[0]
    _require(row.get('status') == 'PRESERVED_RAW_STAGE' and row.get('cleanup_called') is False,
        'PRESERVATION_RECORD_STATE')
    return line, row


def _timeout_fit_fonts(run, owner, diagnostic, parent):
    """Read complete fit returns after a terminal timeout, not a producer seal.

    The caller holds the original RUN writer lock. Every required view must
    have returned a selected fit result; missing or fatal attempts cannot open
    this route. Ordinary fit and child quality are still replayed on use.
    """
    _require(diagnostic.get('status') == 'RETRYABLE_FAILURE'
        and diagnostic.get('reason_code') == 'WORKER_TIMEOUT', 'TIMEOUT_REQUIRED')
    plan = owner['plan']; binding = plan['execution_binding']
    result = read_json(run/'run_result.json')
    outcome = result.get('outcomes', {}).get(parent, {})
    _require(result.get('status') == 'COMPLETE_WITH_FAILURES'
        and result.get('plan_id') == plan['plan_id']
        and result.get('execution_binding') == binding
        and outcome.get('sample_id') == parent
        and outcome.get('status') == 'RETRYABLE_FAILURE'
        and outcome.get('reason_code') == 'WORKER_TIMEOUT'
        and outcome.get('attempts') == [{'attempt': 1, 'reason_code': 'WORKER_TIMEOUT',
            'status': 'RETRYABLE_FAILURE'}], 'TERMINAL_TIMEOUT_RESULT_REQUIRED')
    fonts, frozen_hash, _ = _retained_fit_prefix(run, owner, parent)
    return fonts, {'result_sha256':canonical_sha256(result), 'frozen_sha256':frozen_hash}


def _retained_fit_prefix(run, owner, parent, *, final_reason=None):
    from .store import content_inventory
    from score_data_generator.core.page_fit import REASONS
    plan = owner['plan']
    binding = plan['execution_binding']
    parents = [p for p in plan['parents'] if p['score_id'] == parent]
    _require(len(parents) == 1 and parents[0]['fonts'] == ['bravura'], 'TIMEOUT_PARENT_FONT_SCOPE')
    expected = ['full_score'] + [v['view_id'] for v in parents[0].get('score_views', [])]
    root = run/'.staging'/(parent+'.page-fit')
    frozen = read_json(root/'frozen_views.json')
    _require(frozen.get('plan_id') == plan['plan_id']
        and frozen.get('runtime') == binding['runtime_identity']
        and frozen.get('resources') == binding['resource_binding']
        and set(frozen.get('plans', {})) == set(expected), 'TIMEOUT_FROZEN_BINDING')
    fonts = []
    terminal_failure = None
    for view in expected:
        folder = root.joinpath(*safe_parts(view, 'fit view'))/'bravura'
        fit = read_json(folder/'plan.json')
        _require(fit == frozen['plans'][view], 'TIMEOUT_FIT_PLAN_CHANGED')
        attempts = []
        for candidate in fit['candidates']:
            path = folder.joinpath(*safe_parts(candidate['candidate_id'], 'fit candidate'))
            cached = read_json(path/'outcome.json')
            _require(cached.get('candidate') == candidate
                and cached.get('files') == [r for r in content_inventory(path) if r['path'] != 'outcome.json'],
                'TIMEOUT_FIT_BYTES_CHANGED')
            row = {'candidate_id': candidate['candidate_id'], 'candidate_sha256': canonical_sha256(candidate)}
            if cached.get('status') == 'SELECTED':
                _require(isinstance(cached.get('rendered'), dict)
                    and bool(cached['rendered'].get('pages')), 'TIMEOUT_NATIVE_RETURN_REQUIRED')
                attempts.append({**row, 'status': 'SELECTED'})
                break
            reason = cached.get('failure', {}).get('reason_code')
            if (final_reason is not None and view == expected[-1] and reason == final_reason
                    and cached.get('recoverable_layout') is False and 'rendered' not in cached
                    and cached.get('failure', {}).get('status') == 'REJECTED'):
                terminal_failure = canonical_sha256(cached)
                attempts.append({**row, 'status':'REJECTED', 'reason_code':reason})
                break
            _require(cached.get('recoverable_layout') is True and reason in REASONS,
                'TIMEOUT_FATAL_OR_UNKNOWN_FIT')
            attempts.append({**row, 'status': 'REJECTED', 'reason_code': reason})
        _require(attempts and (attempts[-1]['status'] == 'SELECTED' or terminal_failure is not None),
            'TIMEOUT_COMPLETE_VIEW_REQUIRED')
        fonts.append({'view_id': view, 'font_id': 'bravura', 'attempts': attempts})
    _require(final_reason is None or terminal_failure is not None, 'MASKED_FIT_LAST_FAILURE_REQUIRED')
    return fonts, canonical_sha256(frozen), terminal_failure


_FAILED_FIT_REASONS = frozenset({'ATTRIBUTEERROR'})


def _failed_fit_fonts(run, owner, diagnostic, parent):
    """Bind a selected-view replay to one terminal ordinary producer defect.

    This does not make the failed view recoverable or seal the old producer.
    Existing fit-input, preserved-byte, return and fresh quality gates remain
    responsible for the selected view; this helper only verifies its origin.
    """
    from .run_journal import validate_journal, TERMINAL
    from .rejection_diagnostics import _validate_record
    from score_data_generator.planning.factory import FactoryPlan
    masked = diagnostic.get('status') == 'FATAL' and diagnostic.get('reason_code') == 'REJECTION_DIAGNOSTIC_FONT_BOUND'
    # A downstream lookup can fail after *all* views returned. It is
    # eligible for a separate, no-render qualification only when the
    # complete frozen fit independently proves every diagnostic selection.
    postfit_lookup = (diagnostic.get('status') == 'RETRYABLE_FAILURE'
                      and diagnostic.get('reason_code') == 'KEYERROR')
    _require((masked or postfit_lookup or diagnostic.get('status') == 'RETRYABLE_FAILURE'
        and diagnostic.get('reason_code') in _FAILED_FIT_REASONS)
        and diagnostic.get('worker_attempt') == 1, 'FAILED_FIT_REASON_REQUIRED')
    plan = FactoryPlan.from_mapping({k:v for k,v in owner['plan'].items() if k != 'execution_binding'})
    binding = owner['plan']['execution_binding']
    _validate_record(diagnostic, plan, binding)
    _require(diagnostic['sample_id'] == parent, 'FAILED_FIT_PARENT_BINDING')
    result = read_json(run/'run_result.json')
    raw_journal = read_json(run/'OUTCOMES.json')
    journal = validate_journal(raw_journal, plan, binding)
    attempt = {'attempt':1, 'status':diagnostic['status'], 'reason_code':diagnostic['reason_code']}
    expected = {'sample_id':parent, 'status':diagnostic['status'],
        'reason_code':diagnostic['reason_code'], 'attempts':[attempt]}
    _require(result.get('status') == ('FATAL' if masked else 'COMPLETE_WITH_FAILURES')
        and result.get('plan_id') == plan.plan_id
        and result.get('execution_binding') == binding
        and result.get('outcomes') == journal['outcomes']
        and journal['outcomes'].get(parent) == expected
        and journal['attempts'].get(parent) == [attempt]
        and all(r['status'] in TERMINAL for rows in journal['attempts'].values() for r in rows),
        'FAILED_FIT_TERMINAL_BINDING')
    proof = {'result_sha256':canonical_sha256(result), 'journal_sha256':canonical_sha256(raw_journal)}
    if postfit_lookup:
        fonts, frozen_hash, failure = _retained_fit_prefix(run, owner, parent)
        # The completed diagnostic also spells the reason for SELECTED.
        # Derive it solely from the verified outcome, not from its claim.
        for font in fonts:
            if font['attempts'] and font['attempts'][-1]['status'] == 'SELECTED':
                font['attempts'][-1]['reason_code'] = 'PASSED'
        _require(failure is None and fonts and fonts == diagnostic['diagnostic']['fonts']
                 and all(f['attempts'] and f['attempts'][-1]['status'] == 'SELECTED' for f in fonts),
                 'FAILED_FIT_COMPLETE_LOOKUP_BINDING')
        proof['frozen_sha256'] = frozen_hash
        return fonts, proof
    if masked:
        from .rejection_diagnostics import UNKNOWN
        _require(diagnostic['diagnostic'] == UNKNOWN, 'MASKED_FIT_DIAGNOSTIC_CHANGED')
        # Recover only the successfully returned prefix on a new same-plan run.
        # The original FATAL and its absent worker counter remain immutable.
        reason = 'PART_LABEL_SINGLE_LINE_SAME_TRANSFORM_REFERENCE_REQUIRED'
        fonts, frozen_hash, final_hash = _retained_fit_prefix(run, owner, parent, final_reason=reason)
        _require(len(fonts) > 9 and all(f['attempts'][-1]['status'] == 'SELECTED' for f in fonts[:-1])
            and fonts[-1]['attempts'][-1]['reason_code'] == reason, 'MASKED_FIT_PREFIX_REQUIRED')
        proof.update(frozen_sha256=frozen_hash, final_failure_sha256=final_hash)
        return fonts, proof
    fonts = diagnostic['diagnostic']['fonts']
    _require(fonts and fonts[-1]['attempts']
        and fonts[-1]['attempts'][-1]['status'] == 'REJECTED'
        and fonts[-1]['attempts'][-1]['reason_code'] == diagnostic['reason_code']
        and any(f['attempts'] and f['attempts'][-1]['status'] == 'SELECTED' for f in fonts),
        'FAILED_FIT_DIAGNOSTIC_PREFIX')
    return fonts, proof

def _selected_view_subset(selected, view_ids):
    _require(selected and len({(v['view_id'],v['font_id']) for v in selected})==len(selected),
        'SELECTED_VIEW_SET')
    if view_ids is None:
        return selected
    _require(type(view_ids) in (list,tuple) and bool(view_ids)
        and all(type(view) is str and bool(view) for view in view_ids)
        and len(set(view_ids))==len(view_ids), 'VIEW_SUBSET_NONEMPTY_UNIQUE')
    _require(set(view_ids) <= {v['view_id'] for v in selected}, 'VIEW_SUBSET_NOT_SELECTED')
    # Preserve the original diagnostic order, including every selected font
    # for each explicitly retained view. This never changes required views.
    return [row for row in selected if row['view_id'] in view_ids]


def snapshot_retained_print(run_root, parent_id, preservation_journal, *, reuse_return=False, reuse_fit=False,
        reuse_timeout_fit=False, reuse_failed_fit=False, target_plan_id=None, view_ids=None):
    """Pin the already recorded origin; never bless newly hashed raw as old proof."""
    _require(not reuse_failed_fit or (reuse_return and reuse_fit and not reuse_timeout_fit
        and target_plan_id is None), 'FAILED_FIT_REQUIRES_SAME_PLAN_FIT_RETURN_REUSE')
    run = Path(run_root)
    journal = Path(preservation_journal)
    with operation_lock(run, 'run'):
        line, record = _record(journal, run=run, parent=parent_id)
        owner = read_json(run/'RUN.json')
        diagnostics = run/'diagnostics'/'rejections'/parent_id
        paths = sorted(diagnostics.glob('attempt-*.json'))
        _require(len(paths) == 1, 'SINGLE_TERMINAL_ATTEMPT_REQUIRED')
        diagnostic = read_json(paths[0])
        if reuse_failed_fit:
            fonts, failed_binding = _failed_fit_fonts(run, owner, diagnostic, parent_id)
        elif reuse_timeout_fit:
            _require(reuse_return and reuse_fit, 'TIMEOUT_REQUIRES_FIT_RETURN_REUSE')
            fonts, timeout_binding = _timeout_fit_fonts(run, owner, diagnostic, parent_id)
        else:
            _require(diagnostic.get('status') == 'REJECTED', 'TERMINAL_DOMAIN_REJECTION_REQUIRED')
            fonts = diagnostic['diagnostic']['fonts']
        selected = [{'view_id':f.get('view_id','full_score'), 'font_id':f['font_id']}
            for f in fonts
            if f['attempts'] and f['attempts'][-1]['status']=='SELECTED']
        views = _selected_view_subset(selected, view_ids)
        spec = {'policy_id':('retained-render-children-requalification-v1' if reuse_return else 'retained-print-new-performance-v1'), 'run_root':str(run),
            'parent_id':parent_id, 'plan_id':owner['plan']['plan_id'],
            'preservation_journal':str(journal), 'preservation_sha256':sha256(line).hexdigest(),
            'owner_sha256':canonical_sha256(owner), 'diagnostic':paths[0].relative_to(run).as_posix(),
            'diagnostic_sha256':canonical_sha256(diagnostic), 'selected_views':views}
        if view_ids is not None:
            spec.update(view_ids=list(view_ids), origin_selected_views=selected)
        if reuse_timeout_fit:
            spec.update(policy_id='retained-fit-timeout-requalification-v1', timeout_binding=timeout_binding)
        if reuse_failed_fit:
            spec.update(policy_id='retained-fit-failed-requalification-v1', failed_binding=failed_binding)
        if reuse_fit:
            _require(reuse_return, 'FIT_REQUIRES_RETURN_REUSE')
            from .store import content_inventory
            snapshots=[]
            for font in fonts:
                attempts=font['attempts']
                if {'view_id':font.get('view_id','full_score'), 'font_id':font['font_id']} not in views:
                    # This view never returned a selected product. Preserve its
                    # rejection and let the ordinary producer execute it anew.
                    continue
                _require(bool(attempts) and attempts[-1]['status']=='SELECTED'
                    and all(a['status']=='REJECTED' for a in attempts[:-1]), 'FIT_SELECTED_PREFIX_REQUIRED')
                relative='.staging/'+parent_id+'.page-fit/'+font.get('view_id','full_score')+'/'+font['font_id']
                root=run.joinpath(*safe_parts(relative,'fit evidence'))
                snapshots.append({'root':relative,'view_id':font.get('view_id','full_score'),
                    'font_id':font['font_id'],'attempts':attempts, 'files':content_inventory(root)})
            spec['fit_snapshots']=snapshots
        if target_plan_id is not None:
            _require(reuse_return and reuse_fit and not reuse_timeout_fit
                and isinstance(target_plan_id,str) and target_plan_id != spec['plan_id'],
                'VIEW_LAYOUT_TARGET_REQUIRED')
            # This binds two plan identities, not permission to change a reused
            # view. inputs()/prepare_fit_cache() still compare its complete
            # source, engraving, MEI, candidate and recorded native return.
            spec.update(policy_id='retained-view-layout-requalification-v1',
                target_plan_id=target_plan_id)
        return spec


@dataclass(frozen=True)
class RetainedPrintPages:
    semantic_sha256: str
    engraving_sha256: str
    mei_sha256: str
    pages: tuple[tuple[bytes, bytes, bytes], ...]

    def verify_inputs(self, score, engraving, mei):
        _require(canonical_sha256(score)==self.semantic_sha256
            and canonical_sha256(engraving)==self.engraving_sha256
            and sha256(mei).hexdigest()==self.mei_sha256, 'CURRENT_INPUT_BINDING')


def _current_slur_requalification(original, current):
    """Prove the one current algorithm addition without replaying an old compiler.

    This does not admit a retired request or reuse a validation result. Only
    current-plan bytes with identical requests and musical/view inputs qualify;
    selected source, MEI, native return and final geometry are checked on use.
    """
    from copy import deepcopy
    from score_data_generator.notation.final_slur import REALIZED_GUITAR_SLUR_ALGORITHM

    if any(p.content.get('schema_version') != 'sdg_factory_plan' for p in (original, current)):
        return False

    def comparable(plan, *, added):
        value = deepcopy(plan)
        _require(value.get('schema_version') == 'sdg_factory_plan', 'CURRENT_PLAN_REQUIRED')
        identity = value.pop('plan_id', None)
        _require(identity == 'factory-plan-sha256-' + canonical_sha256(value), 'ORIGIN_PLAN_ID')
        algorithms = value['algorithms']
        if added:
            _require(algorithms.pop('guitar_slur_layout', None) == REALIZED_GUITAR_SLUR_ALGORITHM,
                'CURRENT_SLUR_ALGORITHM')
        else:
            _require('guitar_slur_layout' not in algorithms, 'ORIGIN_SLUR_ALGORITHM')
        for parent in value['parents']:
            # Engraving identity includes the selected finalizer. Exact view
            # layout and all MEI bytes are compared before a return is reused.
            parent.pop('engraving_key', None)
        if 'print_allocation' in value:
            allocation = value['print_allocation']
            allocation['predecessor_plan'] = comparable(allocation['predecessor_plan'], added=added)
        return value

    try:
        return comparable(original.as_mapping(), added=False) == comparable(current.as_mapping(), added=True)
    except (KeyError, TypeError, IntegrityError):
        return False


def _view_layout_execution_compatible(original, current, before, after, spec):
    """Admit only registered additions on unselected TAB display views.

    This is not print qualification. Exact selected source, engraving, MEI,
    stored return, runtime/resource and mutable-file checks still run on use.
    Existing identical execution bindings keep their historical behavior.
    """
    if before == after:
        return True
    if (_current_slur_requalification(original, current)
            and {k:v for k,v in before.items() if k!='algorithms'} ==
                {k:v for k,v in after.items() if k!='algorithms'}):
        return True
    from score_data_generator.notation.tab_tie_placement import POLICY as TIE, ALGORITHM as TIE_ALGORITHM
    from score_data_generator.notation.tab_harmonic_placement import POLICY as HARMONIC, ALGORITHM as HARMONIC_ALGORITHM
    from score_data_generator.notation.tab_rest_placement import POLICY as REST, ALGORITHM as REST_ALGORITHM
    registered = {'tab_tie_placement': (TIE, TIE_ALGORITHM),
        'tab_rest_placement': (REST, REST_ALGORITHM),
        'tab_harmonic_placement': (HARMONIC, HARMONIC_ALGORITHM),
        'tab_presentation': (None, 'source-bound-tab-presentation-v1')}
    old_algorithms, new_algorithms = before.get('algorithms'), after.get('algorithms')
    if type(old_algorithms) is not dict or type(new_algorithms) is not dict:
        return False
    additions = set(new_algorithms) - set(old_algorithms)
    if (not additions or additions - set(registered)
            or new_algorithms != {**old_algorithms, **{key: registered[key][1] for key in additions}}
            or {k:v for k,v in before.items() if k!='algorithms'} !=
               {k:v for k,v in after.items() if k!='algorithms'}):
        return False
    selected = spec.get('selected_views')
    if (type(selected) is not list or not selected
            or any(type(row) is not dict or row.get('view_id')!='full_score' for row in selected)):
        return False
    old_parents, new_parents = original.content['parents'], current.content['parents']
    if len(old_parents) != len(new_parents):
        return False
    # Two validated print allocations may reflow an *unselected* TAB at
    # the same time as first selecting its printed size. Compare the exact
    # predecessor view as well, so a changed page count cannot masquerade
    # as a change in music or any other display authority.
    reflow = additions == {'tab_presentation'} and all(
        plan.content.get('print_allocation') for plan in (original, current))
    matched = changed = 0
    observed_additions = set()
    for old, new in zip(old_parents, new_parents, strict=True):
        if old.get('score_id') != spec.get('parent_id'):
            if old != new:
                return False
            continue
        matched += 1
        if ({k:v for k,v in old.items() if k not in ('engraving_key','score_views')} !=
                {k:v for k,v in new.items() if k not in ('engraving_key','score_views')}):
            return False
        for parent in (old, new):
            if any(key in parent.get('intent', {}).get('page_layout', {})
                    or key in (parent.get('print_page_layout') or {}) for key in registered):
                return False
        old_views, new_views = old.get('score_views', []), new.get('score_views', [])
        if len(old_views) != len(new_views):
            return False
        for old_view, new_view in zip(old_views, new_views, strict=True):
            old_page, new_page = old_view.get('page_layout', {}), new_view.get('page_layout', {})
            if additions.intersection(old_page):
                return False
            if old_view == new_view:
                continue
            if reflow and old_page.get('document_context') != new_page.get('document_context'):
                if not _tab_only_reflow(original, current, spec['parent_id'], old_view, new_view):
                    return False
                # Page count and context have now been checked against the
                # allocation. Keep every other check below, including fonts.
                old_page = {**old_page, 'document_context': new_page['document_context']}
                old_view = {**old_view, 'page_count': new_view['page_count'], 'page_layout': old_page}
            page_additions = set(new_page) - set(old_page)
            expected_additions = {key: {'policy_id': registered[key][0]}
                for key in page_additions if key in registered}
            if 'tab_presentation' in page_additions:
                from score_data_generator.notation.tab_presentation import TabPresentation
                try:
                    expected_additions['tab_presentation'] = TabPresentation.from_mapping(new_page['tab_presentation']).as_mapping()
                except (ValueError, TypeError):
                    return False
            if (old_view.get('notation_representation') != 'tablature'
                    or old_view.get('view_id') in (None,'full_score')
                    or {k:v for k,v in old_view.items() if k!='page_layout'} !=
                       {k:v for k,v in new_view.items() if k!='page_layout'}
                    or not page_additions or page_additions - additions
                    or new_page != {**old_page, **expected_additions}):
                return False
            changed += 1
            observed_additions.update(page_additions)
    return matched == 1 and changed > 0 and observed_additions == additions


def _tab_only_reflow(original, current, parent_id, old, new):
    """Require a real print allocation on each side, with equal underlying views."""
    if old.get('notation_representation') != 'tablature' or old.get('view_id') != new.get('view_id'):
        return False
    from score_data_generator.notation.document_context import DocumentContext
    predecessors = []
    for plan, view in ((original, old), (current, new)):
        allocation = plan.content['print_allocation']
        owners = [p for p in allocation['predecessor_plan']['parents'] if p['score_id'] == parent_id]
        if len(owners) != 1:
            return False
        views = [v for v in owners[0].get('score_views', ()) if v['view_id'] == view['view_id']]
        contexts = [d['document_context'] for a in allocation['allocations'] if a['score_id'] == parent_id
                    for d in a['documents'] if d['view_id'] == view['view_id']]
        if (len(views) != 1 or contexts != [view['page_layout'].get('document_context')]
                or view['page_count'] != DocumentContext.from_mapping(contexts[0]).page_count):
            return False
        predecessors.append(views[0])
    left, right = predecessors
    return ('tab_presentation' not in left['page_layout']
            and {**left, 'page_layout': {**left['page_layout'],
                 'tab_presentation': new['page_layout'].get('tab_presentation')}} == right)


_PUBLISHED_FIT = 'published-primary-fit-requalification'


def _published_fit(store, parent, success_sha256):
    """Reconstruct only the primary print from a complete, sealed multi-view run."""
    from .store import content_inventory

    store.require_unsealed(parent)  # No pending publication under .staging.
    sample = store.sample_path(parent)
    seal = read_regular(sample / 'SUCCESS.json', 'sealed primary output')
    _require(sha256(seal[0]).hexdigest() == success_sha256, 'PUBLISHED_RECEIPT_CHANGED')
    record = store.verify(parent)
    _require(record == json.loads(seal[0]) and record['metadata'].get('score_views'),
             'PUBLISHED_MULTIVIEW_REQUIRED')
    owner = read_json(store.root / 'RUN.json')
    terminal = read_json(store.root / 'run_result.json')
    parent_result = terminal['outcomes'].get(parent, {})
    _require(terminal['status'] == 'COMPLETE' and terminal['plan_id'] == record['plan_id']
             and terminal['execution_binding'] == owner['plan']['execution_binding']
             and parent_result.get('status') == 'PASSED' and parent_result['sample_id'] == parent
             and parent_result['record_sha256'] == record['record_sha256']
             and parent_result['metadata'] == record['metadata'], 'PUBLISHED_PARENT_TERMINAL')
    snapshots = []
    views = []
    for render in record['metadata']['renders']:
        key = dict(view_id='full_score', font_id=render['font_id'])
        fit = render.get('page_fit') or {}
        attempts = fit.get('attempts')
        _require(attempts and attempts[-1]['status'] == 'SELECTED'
                 and attempts[-1]['candidate_id'] == fit['selected_candidate_id']
                 and all(a['status'] == 'REJECTED' for a in attempts[:-1]),
                 'PUBLISHED_FIT_REQUIRED')
        relative = f".staging/{parent}.page-fit/full_score/{render['font_id']}"
        root = store.root.joinpath(*safe_parts(relative, 'published fit'))
        _require(read_json(root / 'plan.json') == fit['plan'], 'PUBLISHED_FIT_PLAN_CHANGED')
        views.append(key)
        snapshots.append(dict(**key, root=relative, attempts=attempts, files=content_inventory(root)))
    spec = dict(policy_id=_PUBLISHED_FIT, parent_id=parent, run_root=str(store.root),
                owner_sha256=canonical_sha256(owner), plan_id=record['plan_id'],
                success_sha256=success_sha256, selected_views=_selected_view_subset(views, None),
                fit_snapshots=snapshots)
    return spec, record


def snapshot_published_primary_fit(run_root, parent_id, *, success_sha256):
    """Pin an unchanged full score while regenerating every secondary view."""
    from .store import SampleStore

    root = Path(run_root)
    with operation_lock(root, 'run'):
        owner = read_json(root / 'RUN.json')
        store = SampleStore.open_existing(root, owner['plan'])
        return _published_fit(store, parent_id, success_sha256)[0]


class RetainedPrintRun:
    def __init__(self, spec, payload, runtime):
        from .store import SampleStore
        from .factory_runner import execution_binding
        from score_data_generator.planning.factory import FactoryPlan
        self.root = Path(spec['run_root'])
        self.spec = spec
        plan = FactoryPlan.from_mapping(payload['plan'])
        owner = plan.as_mapping() | {'execution_binding':execution_binding(plan,runtime)}
        view_layout = spec.get('policy_id') == 'retained-view-layout-requalification-v1'
        if view_layout:
            origin = read_json(self.root/'RUN.json')
            # RUN's owner envelope adds an execution receipt to the immutable
            # factory plan. Validate the plan and execution binding separately.
            saved = {k:v for k,v in origin['plan'].items() if k != 'execution_binding'}
            original_plan = FactoryPlan({k:v for k,v in saved.items() if k != 'plan_id'})
            if _current_slur_requalification(original_plan, plan):
                _require(original_plan.as_mapping() == saved, 'ORIGIN_PLAN_ID')
            else:
                original_plan = FactoryPlan.from_mapping(saved)
            _require(spec.get('target_plan_id') == plan.plan_id
                and original_plan.plan_id == spec['plan_id']
                and original_plan.plan_id != plan.plan_id, 'VIEW_LAYOUT_PLAN_BINDING')
            _require(_view_layout_execution_compatible(original_plan, plan,
                execution_binding(original_plan,runtime), execution_binding(plan,runtime), spec),
                'VIEW_LAYOUT_EXECUTION_BINDING')
            owner = original_plan.as_mapping() | {'execution_binding':execution_binding(original_plan,runtime)}
        self.store = SampleStore.open_existing(self.root, owner)
        self.resource_binding=plan.content['resource_binding']
        parent = payload['parent']['score_id']
        if spec.get('policy_id') == _PUBLISHED_FIT:
            root = self.root.resolve()
            target = Path(payload['output_root']).resolve()
            _require(not target.is_relative_to(root) and not root.is_relative_to(target),
                     'NEW_STAGING_REQUIRED')
            pinned, record = _published_fit(self.store, parent, spec['success_sha256'])
            _require(pinned == spec, 'PUBLISHED_FIT_BINDING')
            base = f'samples/{parent}/'
            self.files = {base + row['path']: dict(bytes=row['size_bytes'], sha256=row['sha256'])
                          for row in record['files'] if not row['path'].startswith('views/')}
            self.observed = {name: read_regular(self.root / name, 'published primary binding')
                             for name in ('RUN.json', 'run_result.json', base + 'SUCCESS.json')}
            return
        _require(spec.get('policy_id') in {'retained-print-new-performance-v1','retained-render-children-requalification-v1',
            'retained-fit-timeout-requalification-v1','retained-view-layout-requalification-v1',
            'retained-fit-failed-requalification-v1'}
            and spec['parent_id']==parent and (view_layout or spec['plan_id']==plan.plan_id),
            'PLAN_PARENT_BINDING')
        _require(Path(payload['output_root']).resolve() != self.store.sample_path(parent,staged=True).resolve(),
            'NEW_STAGING_REQUIRED')
        self.store.require_unsealed(parent)
        _require(not self.store.sample_path(parent).exists(), 'ALREADY_PUBLISHED')
        origin_owner = read_json(self.root/'RUN.json')
        _require(canonical_sha256(origin_owner)==spec['owner_sha256'], 'OWNER_CHANGED')
        diagnostic = read_json(self.root.joinpath(*safe_parts(spec['diagnostic'],'retained diagnostic')))
        timeout = spec['policy_id'] == 'retained-fit-timeout-requalification-v1'
        failed = spec['policy_id'] == 'retained-fit-failed-requalification-v1'
        _require(not failed or 'target_plan_id' not in spec, 'FAILED_FIT_SAME_PLAN_REQUIRED')
        _require(canonical_sha256(diagnostic)==spec['diagnostic_sha256']
            and (timeout or failed or diagnostic['status']=='REJECTED') and diagnostic['sample_id']==parent
            and diagnostic['plan_id']==spec['plan_id'], 'DIAGNOSTIC_CHANGED')
        if failed:
            fonts, binding = _failed_fit_fonts(self.root, origin_owner, diagnostic, parent)
            _require(binding == spec.get('failed_binding'), 'FAILED_FIT_BINDING_CHANGED')
        elif timeout:
            fonts, binding = _timeout_fit_fonts(self.root, origin_owner, diagnostic, parent)
            _require(binding == spec.get('timeout_binding'), 'TIMEOUT_BINDING_CHANGED')
        else:
            fonts = diagnostic['diagnostic']['fonts']
        selected = [{'view_id':f.get('view_id','full_score'),'font_id':f['font_id']}
            for f in fonts
            if f['attempts'] and f['attempts'][-1]['status']=='SELECTED']
        if 'view_ids' in spec:
            _require(spec.get('origin_selected_views') == selected, 'VIEW_SUBSET_ORIGIN_CHANGED')
            selected = _selected_view_subset(selected, spec['view_ids'])
        else:
            _require('origin_selected_views' not in spec, 'VIEW_SUBSET_FILTER_MISSING')
        _require(selected==spec['selected_views'], 'SELECTED_VIEW_AUTHORITY')
        _, record = _record(Path(spec['preservation_journal']), spec['preservation_sha256'])
        _require(record['run_root']==str(self.root) and record['sample_id']==parent, 'ORIGIN_BINDING')
        self.files = {r['path']:r for r in record['files']}
        _require(len(self.files)==len(record['files']), 'DUPLICATE_PRESERVED_FILE')
        self.observed = {}
        if failed:
            for name in ('RUN.json', 'run_result.json', 'OUTCOMES.json', spec['diagnostic']):
                self.observed[name] = read_regular(self.root.joinpath(*safe_parts(name, 'failed fit binding')),
                    'failed fit binding')

    @property
    def reuse_return(self):
        return self.spec['policy_id'] in {_PUBLISHED_FIT, 'retained-render-children-requalification-v1',
            'retained-fit-timeout-requalification-v1','retained-view-layout-requalification-v1',
            'retained-fit-failed-requalification-v1'}

    def _base(self, view):
        folder = 'samples/' if self.spec['policy_id'] == _PUBLISHED_FIT else '.staging/'
        base = folder + self.spec['parent_id']
        return base if view=='full_score' else base+'/views/'+view

    def _read(self, relative):
        row = self.files.get(relative)
        _require(row is not None, 'UNRECORDED_BYTE')
        path = self.root.joinpath(*safe_parts(relative,'retained print file'))
        checked_regular(path)
        raw, identity = read_regular(path,'retained print file')
        _require(len(raw)==row['bytes'] and sha256(raw).hexdigest()==row['sha256'], 'PRESERVED_BYTE_CHANGED')
        self.observed[relative]=(raw,identity)
        return raw

    def inputs(self, score, engraving, mei, font_id):
        source = score.as_mapping(); layout = engraving.as_mapping()
        view = (source.get('view_projection') or {}).get('view_id','full_score')
        if {'view_id':view,'font_id':font_id} not in self.spec['selected_views']:
            return None
        base = self._base(view)
        saved_source = json.loads(self._read(base+'/semantic.json'))
        rebind = self.spec['policy_id'] == 'retained-view-layout-requalification-v1' and saved_source != source
        if rebind:
            # Only the declared enclosing print-plan reference may differ.
            # Every musical/display field and the complete MEI stay exact.
            full = (json.loads(self._read(self._base('full_score')+'/semantic.json'))
                if saved_source.get('view_projection') else None)
            _require(_source_plan_reference(saved_source,self.spec['plan_id'],
                self.spec['target_plan_id'],full_source=full)==source, 'SEMANTIC_CHANGED')
        else:
            _require(saved_source == source, 'SEMANTIC_CHANGED')
        output = base+'/fonts/'+font_id
        saved_layout = json.loads(self._read(output+'/engraving.json'))
        if rebind:
            _require(saved_layout.get('semantic_sha256') == canonical_sha256(saved_source)
                and layout.get('semantic_sha256') == canonical_sha256(source), 'VIEW_LAYOUT_SOURCE_HASH')
            saved_layout = {**saved_layout, 'semantic_sha256':canonical_sha256(source)}
        _require(saved_layout==layout
            and self._read(output+'/score.mei')==mei, 'ENGRAVING_MEI_CHANGED')
        pages=[]
        for p in range(1,engraving.page_count+1):
            pages.append(tuple(self._read(output+'/'+relative) for relative in (
                f'render/page_{p:03d}.raw.svg',f'render/page_{p:03d}.svg',f'raster/page_{p:03d}.png')))
        return RetainedPrintPages(canonical_sha256(source),canonical_sha256(layout),sha256(mei).hexdigest(),tuple(pages))

    def restore_render(self, renderer, score, engraving, mei, font_id, output):
        """Restore a recorded native return; the normal caller requalifies it."""
        import time
        from dataclasses import replace
        from .layout_recovery import _restore_render_record
        from score_data_generator.rendering.text_outline import TextOutliner
        _require(self.reuse_return, 'RETURN_REUSE_NOT_SELECTED')
        _require(self.spec['policy_id'] not in (_PUBLISHED_FIT, 'retained-fit-failed-requalification-v1'),
            'FAILED_FIT_REQUIRES_FIT_REQUALIFICATION')
        _require(self.spec['policy_id'] != 'retained-view-layout-requalification-v1',
            'VIEW_LAYOUT_REQUIRES_FIT_REQUALIFICATION')
        selected=self.inputs(score,engraving,mei,font_id)
        _require(selected is not None, 'COMPLETE_SELECTED_VIEW_REQUIRED')
        view=(score.as_mapping().get('view_projection') or {}).get('view_id','full_score')
        receipt=json.loads(self._read(self._base(view)+'/fonts/'+font_id+'/native-return.json'))
        _require(receipt.get('status')=='NATIVE_RETURNED_PENDING_COMPLETE_PARENT_QUALITY'
            and receipt['semantic_sha256']==selected.semantic_sha256
            and receipt['engraving_sha256']==selected.engraving_sha256
            and receipt['performance_observation']=='NEW_NATIVE_OBSERVATION', 'NATIVE_RETURN_BINDING')
        record=receipt['rendered']
        _require([r['page_no'] for r in record['pages']]==list(range(1,len(selected.pages)+1)), 'RETURN_PAGE_MEMBERSHIP')
        for number,(row,values) in enumerate(zip(record['pages'],selected.pages,strict=True),1):
            expected={'raw_svg':f'render/page_{number:03d}.raw.svg','final_svg':f'render/page_{number:03d}.svg',
                'png':f'raster/page_{number:03d}.png'}
            _require(all(row[k]==v for k,v in expected.items()), 'RETURN_PAGE_PATH')
            for relative,raw in zip(expected.values(),values,strict=True):
                self._write(output/relative,raw)
        if renderer.text_outliner is None:
            renderer._text_outliner=TextOutliner(renderer.resource_root,reader=renderer.resource_reader)
        tick=time.perf_counter()
        rendered=_restore_render_record(output,record)
        # Original native timing remains in its immutable receipt. This worker
        # only restores indices, and must not count the old native work again.
        return replace(rendered,timing={**{key:0.0 for key in rendered.timing},
            'canonical_ms':(time.perf_counter()-tick)*1000})

    def prepare_fit_cache(self, score, original, plan, destination, *, renderer=None):
        """Pin and copy a saved successful fit return; never fabricate one.

        The original diagnostic selects the candidate. Current native-return
        bytes are explicitly snapshotted at recovery entry, not represented as
        a historical producer seal. The ordinary fit owner replays all checks.
        """
        from .store import content_inventory
        from score_data_generator.core.page_fit import apply_candidate, derive_candidates
        from score_data_generator.mei.general import write_general_mei
        source=score.as_mapping();view=(source.get('view_projection') or {}).get('view_id','full_score')
        _require(self.reuse_return and plan==derive_candidates(score,original.layout.page_layout,original.page_count),
            'FIT_PLAN_CHANGED')
        snapshots=[r for r in self.spec.get('fit_snapshots',[]) if r['view_id']==view and r['font_id']==original.font_id]
        if {'view_id':view,'font_id':original.font_id} not in self.spec['selected_views']:
            _require(not snapshots, 'UNSELECTED_FIT_SNAPSHOT')
            return
        _require(len(snapshots)==1, 'FIT_SNAPSHOT_MEMBERSHIP')
        row=snapshots[0];attempts=row['attempts']
        root=self.root.joinpath(*safe_parts(row['root'],'fit source'))
        _require(content_inventory(root)==row['files'],'FIT_SNAPSHOT_CHANGED')
        origin_plan=read_json(root/'plan.json')
        saved_source=json.loads(self._read(self._base(view)+'/semantic.json'))
        full=(json.loads(self._read(self._base('full_score')+'/semantic.json'))
            if saved_source.get('view_projection') else None)
        reference_rebind=(self.spec['policy_id']=='retained-view-layout-requalification-v1'
            and saved_source!=source)
        if reference_rebind:
            _require(_source_plan_reference(saved_source,self.spec['plan_id'],
                self.spec['target_plan_id'],full_source=full)==source,'SEMANTIC_CHANGED')
            rebound_plan=_fit_plan_reference(origin_plan,saved_source,source)
            _require(rebound_plan==plan,'FIT_ORIGIN_PLAN_CHANGED')
        else:
            _require(origin_plan==plan,'FIT_ORIGIN_PLAN_CHANGED')
        prefix=origin_plan['candidates'][:len(attempts)]
        _require(len(prefix)==len(attempts) and all(a['candidate_id']==c['candidate_id']
            and a['candidate_sha256']==canonical_sha256(c) for a,c in zip(attempts,prefix,strict=True)),
            'FIT_SELECTED_CANDIDATE')
        candidate=prefix[-1]
        cached=read_json(root/candidate['candidate_id']/'outcome.json')
        _require(cached.get('status')=='SELECTED' and cached['candidate']==candidate and 'rendered' in cached,
            'FIT_NATIVE_RETURN_REQUIRED')
        if self.spec['policy_id'] == 'retained-fit-failed-requalification-v1':
            _require(isinstance(cached['rendered'], dict) and bool(cached['rendered'].get('pages')),
                'FIT_NATIVE_RETURN_REQUIRED')
        selected=apply_candidate(score,original,plan['candidates'][len(attempts)-1])
        saved=self.inputs(score,selected,write_general_mei(score,selected),original.font_id)
        _require(saved is not None,'FIT_SELECTED_VIEW_REQUIRED')
        for number,values in enumerate(saved.pages,1):
            for name,raw in zip((f'render/page_{number:03d}.raw.svg',f'render/page_{number:03d}.svg',
                    f'raster/page_{number:03d}.png'),values,strict=True):
                _require(read_regular(root/candidate['candidate_id']/name,'fit selected bytes')[0]==raw,
                    'FIT_SELECTED_PRINT_CHANGED')
        copied = {}
        for entry in row['files']:
            relative=row['root']+'/'+entry['path']
            raw,identity=read_regular(root.joinpath(*safe_parts(entry['path'],'fit member')),'fit snapshot')
            _require(len(raw)==entry['size_bytes'] and sha256(raw).hexdigest()==entry['sha256'],'FIT_SNAPSHOT_CHANGED')
            self.observed[relative]=(raw,identity)
            copied[entry['path']] = raw
        if self.spec['policy_id'] == 'retained-view-layout-requalification-v1':
            copied=_rebind_fit_envelopes(copied,saved_source,source,self.spec['plan_id'],
                self.spec['target_plan_id'],full_source=full)
            if saved_source != source:
                _require(renderer is not None,'VIEW_LAYOUT_RENDERER_REQUIRED')
                # The exact rejected prefix was checked above. Only its final
                # selected return is refinalized; prior failures remain failures.
                copied=_refinalize_fit_reference(copied,candidate['candidate_id'],score,selected,renderer)
        copied=_requalify_fit_performance(copied,candidate['candidate_id'],score,selected)
        for relative,raw in copied.items():
            self._write(destination.joinpath(*safe_parts(relative,'fit destination')),raw)

    @staticmethod
    def _write(path, raw):
        from score_data_generator.filesystem.records import safe_mkdir_chain
        safe_mkdir_chain(path.parent)
        with path.open('xb') as stream:stream.write(raw)
        checked_regular(path)
        _require(read_regular(path,'retained copy')[0]==raw,'COPY_CHANGED')

    def restore_children(self, root, page, parent, font_id):
        """Copy preserved children; reconstruct rows, then independently replay quality.

        No validation cache is manufactured from saved payload hashes. The
        ordinary quality owner must compare the actual child to its inputs.
        """
        from statistics import median
        from types import SimpleNamespace
        from score_data_generator.degradation.capture import compile_capture
        from .capture_products import child_record, child_lineage
        from score_data_generator.planning.capture_plan import capture_seed, capture_slot_id
        _require(self.reuse_return, 'RETURN_REUSE_NOT_SELECTED')
        view=parent.get('score_view_id','full_score');base=self._base(view)
        font=base+'/fonts/'+font_id
        staff=json.loads(self._read(font+f'/page_{page.page_no:03d}.staff.json'))
        visual=json.loads(self._read(font+f'/page_{page.page_no:03d}.visual.json'))
        # Every new clean geometry/target/document byte must match the preserved
        # capture input. A reader-only repair cannot silently change that input.
        for relative in [f'page_{page.page_no:03d}.{k}.json' for k in ('staff','visual','alignment')]+['document.json']:
            _require(read_regular(root/'fonts'/font_id/relative,'current capture input')[0]
                ==self._read(font+'/'+relative), 'CAPTURE_INPUT_CHANGED')
        rows=[]
        for slot in parent['capture_specs']:
            # The retained route is deliberately bounded to existing flat controls.
            _require(slot['preset']=='flat_page', 'CHILD_REUSE_PRESET_SCOPE')
            space=median(v[1] for s in staff['surfaces'] for v in s['local_spacing_px'])
            spec=compile_capture(slot['preset'],slot['severity'],capture_seed(parent,slot,font_id,page.page_no),
                *visual['raster_size'],space,**{k:slot[k] for k in ('view','liquids','ink_attenuation','material_policy','sheet','material','profile','optics','stratum','radial') if k in slot})
            directory=f'fonts/{font_id}/{capture_slot_id(slot)}/page_{page.page_no:03d}'
            prefix=base+'/'+directory+'/'
            values={name[len(prefix):]:self._read(name) for name in self.files if name.startswith(prefix)}
            _require(bool(values),'MISSING_CHILD_PAYLOAD')
            transform=json.loads(values['transform.json'])
            lineage=child_lineage(parent,font_id,page.page_no,self.resource_binding,read_regular(page.png,'retained clean image')[0])
            _require(all(transform.get(k)==v for k,v in lineage.items()),'CHILD_LINEAGE_CHANGED')
            support={name[len('appearance/'):-4]:raw for name,raw in values.items() if name.startswith('appearance/') and name.endswith('.png')}
            row=child_record(parent,slot,font_id,page.page_no,spec,SimpleNamespace(metadata=transform,support_pngs=support))
            _require(row['directory']==directory,'CHILD_DIRECTORY')
            for name,raw in values.items():self._write(root/directory/Path(*safe_parts(name,'retained child')),raw)
            rows.append(row)
        return rows

    def has_children(self, page, parent, font_id):
        """Only a wholly absent capture set may be produced for the first time."""
        from score_data_generator.planning.capture_plan import capture_slot_id
        base=self._base(parent.get('score_view_id','full_score'))+'/fonts/'+font_id+'/'
        found=[any(name.startswith(base+capture_slot_id(slot)+f'/page_{page.page_no:03d}/')
            for name in self.files) for slot in parent['capture_specs']]
        _require(not any(found) or all(found),'PARTIAL_CHILD_SET_REQUIRES_EXPLICIT_REPAIR')
        return bool(found) and all(found)

    def recheck(self):
        self.store._check_owner()
        if self.spec['policy_id'] == _PUBLISHED_FIT:
            _require(_published_fit(self.store, self.spec['parent_id'], self.spec['success_sha256'])[0] == self.spec,
                     'PUBLISHED_FIT_CHANGED_DURING_REPLAY')
        for relative, before in self.observed.items():
            path = self.root.joinpath(*safe_parts(relative,'retained print file'))
            checked_regular(path)
            _require(read_regular(path,'retained unchanged print')==before, 'SOURCE_CHANGED_DURING_REPLAY')


@contextmanager
def retained_print_run(spec, payload, runtime):
    with operation_lock(Path(spec['run_root']),'run'):
        value = RetainedPrintRun(spec,payload,runtime)
        try:
            yield value
        finally:
            value.recheck()


def _source_plan_reference(before, old_plan, new_plan, *, full_source=None):
    """Rebind only references derived from the exact unchanged full source."""
    from copy import deepcopy
    _require(before.get('input_plan_id')==old_plan,'SEMANTIC_CHANGED')
    result=deepcopy(before);result['input_plan_id']=new_plan
    view=before.get('view_projection')
    if view:
        _require(full_source is not None and not full_source.get('view_projection')
            and full_source.get('input_plan_id')==old_plan
            and view['source_semantic_sha256']==canonical_sha256(full_source),
            'VIEW_SOURCE_REFERENCE')
        result['view_projection']['source_semantic_sha256']=canonical_sha256(
            {**full_source,'input_plan_id':new_plan})
    return result


def _fit_plan_reference(plan, before, after):
    """Historical fit hashes include a part's full-source reference."""
    from copy import deepcopy
    from score_data_generator.core.layout_candidates import musical_projection
    old=canonical_sha256(musical_projection(before));new=canonical_sha256(musical_projection(after))
    _require(plan['music_sha256']==old and all(c['music_sha256']==old for c in plan['candidates']),
        'FIT_ORIGIN_MUSIC_BINDING')
    result=deepcopy(plan);result['music_sha256']=new
    for candidate in result['candidates']:candidate['music_sha256']=new
    return result


def _rebind_fit_envelopes(files, before, after, old_plan, new_plan, *, full_source=None):
    """New cache envelope, immutable old native bytes and explicit provenance.

    The fit owner independently rechecks quality before publication. This
    is not an old native receipt rewritten in place or a new native claim.
    """
    from score_data_generator.contracts import canonical_json_bytes
    if before == after:return files
    _require(_source_plan_reference(before,old_plan,new_plan,full_source=full_source)==after,'SEMANTIC_CHANGED')
    result=dict(files);old_hash=canonical_sha256(before);new_hash=canonical_sha256(after)
    if 'plan.json' in files:
        result['plan.json']=canonical_json_bytes(_fit_plan_reference(json.loads(files['plan.json']),before,after))
    for path,raw in files.items():
        if not path.endswith('/engraving.json'):continue
        value=json.loads(raw)
        _require(value['semantic_sha256']==old_hash,'VIEW_LAYOUT_SOURCE_HASH')
        result[path]=canonical_json_bytes({**value,'semantic_sha256':new_hash})
    for path,raw in files.items():
        if not path.endswith('/outcome.json'):continue
        value=json.loads(raw);prefix=path.rsplit('/',1)[0]+'/'
        _require(value['files']==[dict(path=k[len(prefix):],size_bytes=len(v),sha256=sha256(v).hexdigest())
            for k,v in sorted(files.items()) if k.startswith(prefix) and k!=path], 'FIT_SNAPSHOT_CHANGED')
        value['files']=[dict(path=k[len(prefix):],size_bytes=len(v),sha256=sha256(v).hexdigest())
            for k,v in sorted(result.items()) if k.startswith(prefix) and k!=path]
        value['view_plan_requalification']=dict(policy_id='retained-view-layout-requalification-v1',
            origin_outcome_sha256=sha256(raw).hexdigest(),old_plan_id=old_plan,new_plan_id=new_plan,
            old_source_sha256=old_hash,new_source_sha256=new_hash,native='REUSED_ORIGINAL_RETURN',
            current_quality='REQUIRES_NORMAL_REQUALIFICATION')
        if before.get('view_projection'):
            value['view_plan_requalification']['source_reference']={
                'old':before['view_projection']['source_semantic_sha256'],
                'new':after['view_projection']['source_semantic_sha256']}
        if 'candidate' in value:
            prior=value['candidate'];old=canonical_sha256({k:v for k,v in before.items() if k!='input_plan_id'})
            _require(prior['music_sha256']==old,'FIT_ORIGIN_MUSIC_BINDING')
            value['candidate']={**prior,'music_sha256':canonical_sha256({k:v for k,v in after.items() if k!='input_plan_id'})}
        result[path]=canonical_json_bytes(value)
    return result


def _refinalize_fit_reference(files, candidate, score, engraving, renderer):
    """Run the existing finalizer from original raw, requiring identical PNG.

    New source-reference receipts are computed, never text-patched. Native
    return/performance bytes stay original; normal fit/clean gates run next.
    """
    from score_data_generator.contracts import canonical_json_bytes
    from score_data_generator.rendering.general_finalize import finalize_general_svg
    from score_data_generator.rendering.raster import rasterize_general
    from score_data_generator.rendering.text_outline import TextOutliner
    if renderer.text_outliner is None:
        renderer._text_outliner=TextOutliner(renderer.resource_root,reader=renderer.resource_reader)
    qualification=renderer.text_outliner.qualify(score.as_mapping(),page_layout=engraving.as_mapping()['page_layout'])
    result=dict(files);prefix=candidate+'/';path=prefix+'outcome.json';outcome=json.loads(files[path])
    for page in outcome['rendered']['pages']:
        raw=files[prefix+page['raw_svg']]
        final=finalize_general_svg(raw.decode('utf8'),renderer.text_outliner,qualification,
            score=score,engraving=engraving.as_mapping())
        png,evidence=rasterize_general(final)
        _require(png==files[prefix+page['png']],'VIEW_LAYOUT_REQUALIFICATION_CHANGED_PIXELS')
        result[prefix+page['final_svg']]=final;page['raster_evidence']=evidence
    outcome['files']=[dict(path=k[len(prefix):],size_bytes=len(v),sha256=sha256(v).hexdigest())
        for k,v in sorted(result.items()) if k.startswith(prefix) and k!=path]
    outcome['view_plan_requalification']['finalization']='COMMON_RAW_REPLAY_IDENTICAL_PNG'
    result[path]=canonical_json_bytes(outcome)
    return result


def _requalify_fit_performance(files, candidate, score, engraving):
    """Replay original MIDI when only its enclosing plan reference changed.

    Neither notes nor the private MEI may differ. The original report must
    validate against its original typed source before the single dependent
    source digest is rebound and independently checked against the new source.
    """
    from dataclasses import replace
    from score_data_generator.contracts import canonical_json_bytes
    from score_data_generator.core.score import Score
    from score_data_generator.rendering.performance_musical import projection, verify_musical_performance
    path=candidate+'/outcome.json';outcome=json.loads(files[path])
    origin=outcome.get('view_plan_requalification')
    if origin is None or 'performance_reference_replay' in origin:return files
    report=outcome['rendered']['performed_pitch'];source=score.as_mapping()
    _require(origin['new_plan_id']==source['input_plan_id']
        and origin['new_source_sha256']==score.semantic_sha256,'PERFORMANCE_REQUALIFICATION_SOURCE')
    previous_source={**source,'input_plan_id':origin['old_plan_id']}
    reference=origin.get('source_reference')
    if reference:
        _require(source.get('view_projection',{}).get('source_semantic_sha256')==reference['new'],
            'PERFORMANCE_REQUALIFICATION_SOURCE')
        previous_source['view_projection']={**source['view_projection'],'source_semantic_sha256':reference['old']}
    previous=Score.from_mapping(previous_source)
    _require(previous.semantic_sha256==origin['old_source_sha256'],'PERFORMANCE_ORIGINAL_SOURCE')
    old_layout=replace(engraving,semantic_sha256=previous.semantic_sha256)
    from score_data_generator.rendering.performance_musical import needs_projection
    use_private = score.profile.is_musical and needs_projection(score, engraving)
    _require(score.profile.is_grouped and previous.profile == score.profile and
        use_private == (previous.profile.is_musical and needs_projection(previous, old_layout)),
        'PERFORMANCE_REQUALIFICATION_SCOPE')
    if use_private:
        verify_musical_performance(previous, old_layout, report)
        before, old_mei = projection(previous, old_layout)
        after, new_mei = projection(score, engraving)
        rebound_projection = {**before.as_mapping(), 'input_plan_id': source['input_plan_id']}
        if reference:
            _require(rebound_projection.get('view_projection', {}).get('source_semantic_sha256') == reference['old'],
                'PERFORMANCE_ORIGINAL_SOURCE')
            rebound_projection['view_projection'] = {
                **rebound_projection['view_projection'], 'source_semantic_sha256': reference['new']}
        _require(old_mei == new_mei and rebound_projection == after.as_mapping(),
            'PERFORMANCE_PROJECTED_MUSIC_CHANGED')
        rebound = {**report, 'projection_score_sha256': after.semantic_sha256}
        verify_musical_performance(score, engraving, rebound)
        private_mei = 'IDENTICAL_BYTES'
    else:
        from score_data_generator.mei.general import write_general_mei
        from score_data_generator.rendering.performance_grouped import verify_grouped_native_performance
        _require(write_general_mei(previous, old_layout) == write_general_mei(score, engraving),
            'PERFORMANCE_PRINTED_MUSIC_CHANGED')
        verify_grouped_native_performance(previous, report, old_layout)
        verify_grouped_native_performance(score, report, engraving)
        rebound = report
        private_mei = 'NOT_APPLICABLE_DIRECT_PRINTED_MIDI'
    outcome['rendered']['performed_pitch']=rebound
    origin['performance_reference_replay']=dict(original_report_sha256=canonical_sha256(report),
        requalified_report_sha256=canonical_sha256(rebound),private_mei=private_mei,
        midi='ORIGINAL_BYTES_INDEPENDENTLY_REVERIFIED',native_calls=0)
    return {**files,path:canonical_json_bytes(outcome)}
