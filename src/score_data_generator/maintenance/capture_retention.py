"""Discard only byte-identical completed-child scratch after content rechecking.

This command certifies retention safety, not musical/optical quality: the final
product stays byte-for-byte unchanged. It never treats a cached quality receipt
as evidence that a different or missing payload is safe to remove. Inputs,
attempts, source runs, child records and request/terminal records are retained.
"""
from pathlib import Path
import re

from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict
from score_data_generator.filesystem.locations import protected_output_roots
from score_data_generator.dataset.contract import canonical_digest, digest, read_file, require
from score_data_generator.filesystem.operation_lock import (
    checked_regular, file_identity, operation_lock, sync_directory,
)
from score_data_generator.filesystem.safety import directory, files as tree_files, safe_parts, validate_external_root

_POLICY = 'completed-capture-child-compaction-v1'
_MAX_METADATA = 32 * 1024 * 1024
_MAX_PAYLOAD = 128 * 1024 * 1024
_MAX_FILES = 100000


def _record(root, name):
    raw = read_file(root, name, max_bytes=_MAX_METADATA, single_link=True)
    value = parse_json_strict(raw)
    require(type(value) is dict and value.get('record_sha256') == canonical_digest(
        {k: v for k, v in value.items() if k != 'record_sha256'}), 'COMPACT_RECORD_DIGEST')
    return value, digest(raw)


def _publish_record(root, name, value):
    data = canonical_json_bytes({**value, 'record_sha256': canonical_digest(value)})
    require(len(data) <= _MAX_METADATA, 'COMPACT_RECORD_BOUND')
    target = root / name
    if target.exists() or target.is_symlink():
        require(read_file(root, name, max_bytes=_MAX_METADATA, single_link=True) == data,
                'COMPACT_RECORD_CHANGED')
        return
    pending = root / (name + '.pending')
    if pending.exists() or pending.is_symlink():
        require(read_file(root, pending.name, max_bytes=_MAX_METADATA, single_link=True) == data,
                'COMPACT_PENDING_RECORD_CHANGED')
    else:
        from score_data_generator.dataset.shared_writer import write_durable
        write_durable(pending, data)
    require(not target.exists(), 'COMPACT_RECORD_APPEARED')
    pending.rename(target)
    sync_directory(root)


def _descriptor(item):
    require(type(item) is dict and set(item) == {'path', 'size_bytes', 'sha256', 'media_type'},
            'COMPACT_PAYLOAD_DESCRIPTOR')
    parts = safe_parts(item['path'], 'capture payload')
    require(parts[0] == 'samples' and len(parts) >= 3, 'COMPACT_PAYLOAD_SCOPE')
    require(type(item['size_bytes']) is int and 0 <= item['size_bytes'] <= _MAX_PAYLOAD,
            'COMPACT_PAYLOAD_SIZE')
    require(type(item['sha256']) is str and re.fullmatch('[a-f0-9]{64}', item['sha256']),
            'COMPACT_PAYLOAD_HASH')
    require(item['media_type'] in {'application/json', 'image/png', 'application/mei+xml'},
            'COMPACT_PAYLOAD_MEDIA')


def _payload(root, item):
    raw = read_file(root, item['path'], max_bytes=_MAX_PAYLOAD,
                    expected_size=item['size_bytes'], single_link=True)
    require(digest(raw) == item['sha256'], 'COMPACT_PAYLOAD_CONTENT')
    return raw


def _allowed_child_name(name):
    parts = safe_parts(name, 'child scratch payload')
    if len(parts) == 1:
        return name in {'page.png', 'truth.json', 'transform.json'}
    if len(parts) != 2:
        return False
    if parts[0] == 'staff_targets':
        return parts[1] in {'metadata.json', 'amodal_staff_coverage.png',
                           'overlap_ignore.png', 'sampling_valid_mask.png'}
    return parts[0] == 'appearance' and bool(re.fullmatch('[a-z][a-z0-9_]*[.]png', parts[1]))


def _snapshot(product, workspace):
    request, request_sha = _record(workspace, 'REQUEST.json')
    terminal, terminal_sha = _record(workspace, 'TERMINAL.json')
    require(set(request) == {'schema_version', 'binding', 'record_sha256'}
        and request['schema_version'] == 'omr_capture_journal_v1', 'COMPACT_REQUEST_SCHEMA')
    binding = request['binding']
    require(type(binding) is dict and set(binding) == {'request', 'source', 'code', 'extension'}
        and binding['extension'] is None, 'COMPACT_SINGLE_PAGE_SCOPE')
    require(set(terminal) == {'binding_sha256', 'capture_sha256', 'record_sha256'}
        and terminal['binding_sha256'] == canonical_digest(binding), 'COMPACT_TERMINAL_BINDING')
    value, capture_sha = _record(product, 'CAPTURE.json')
    require(capture_sha == terminal['capture_sha256'], 'COMPACT_TERMINAL_CONTENT')
    require(set(value) == {'schema_version', 'source', 'parents', 'rows', 'files', 'result', 'record_sha256'}
        and value['schema_version'] == 'omr_clean_capture_product_v1', 'COMPACT_PRODUCT_SCHEMA')
    require(type(value['result']) is dict and value['result'].get('status') == 'CAPTURE_COMPLETE',
            'COMPACT_PRODUCT_NOT_COMPLETE')
    provenance = value['source']
    require(type(provenance) is dict and provenance.get('kind') == 'accepted_clean_capture_source_v1'
        and provenance.get('base') == binding['source'] and provenance.get('native_generation_loads') == 0,
            'COMPACT_SOURCE_BINDING')
    plan = provenance.get('capture_plan')
    require(type(plan) is dict and provenance.get('capture_plan_sha256') == canonical_digest(plan),
            'COMPACT_CAPTURE_PLAN')
    for key in ('pages', 'captures', 'budgets', 'retain_existing_children'):
        require(plan.get(key) == binding['request'].get(key), 'COMPACT_REQUEST_PLAN')
    require(plan.get('profile') == binding['request'].get('profile'), 'COMPACT_REQUEST_PROFILE')
    require(type(value['files']) is list and len(value['files']) <= _MAX_FILES,
            'COMPACT_FILE_COUNT')
    inventory = {}
    states = {}
    for item in value['files']:
        _descriptor(item)
        require(item['path'] not in inventory, 'COMPACT_DUPLICATE_PAYLOAD')
        inventory[item['path']] = item
    require(list(inventory) == sorted(inventory), 'COMPACT_FILE_ORDER')
    actual = {p.relative_to(product).as_posix() for p in tree_files(product)}
    require(actual == {'CAPTURE.json', *inventory}, 'COMPACT_PRODUCT_MEMBERSHIP')
    for path, item in inventory.items():
        _payload(product, item)
        states[path] = file_identity(checked_regular(product / path))
    require(type(value['rows']) is list and len(value['rows']) <= _MAX_FILES, 'COMPACT_ROWS')
    rows = {r['sample_id']: r for r in value['rows']}
    require(len(rows) == len(value['rows']), 'COMPACT_DUPLICATE_ROW')
    derived_ids = plan.get('derived_sample_ids')
    require(type(derived_ids) is list and len(derived_ids) == len(set(derived_ids))
        and all(type(s) is str and s in rows and rows[s]['clean_parent_id'] != s for s in derived_ids),
            'COMPACT_DERIVED_MEMBERSHIP')
    derived_set = set(derived_ids)
    derived = [r for r in value['rows'] if r['sample_id'] in derived_set]
    require(provenance.get('derived_rows_sha256') == canonical_digest(derived), 'COMPACT_DERIVED_ROWS')
    candidates, child_records, seen = [], [], set()
    for ordinal, sample_id in enumerate(derived_ids):
        prefix = f'children/{ordinal:06d}'
        child, child_sha = _record(workspace, prefix + '/CHILD.json')
        require(child.get('ordinal') == ordinal and child.get('binding_sha256') == canonical_digest(binding)
            and child.get('row') == rows[sample_id], 'COMPACT_CHILD_BINDING')
        require(type(child.get('files')) is list, 'COMPACT_CHILD_FILES')
        image_path = rows[sample_id]['roles'].get('image')
        require(type(image_path) is str and image_path.endswith('/page.png'), 'COMPACT_CHILD_IMAGE')
        logical_prefix = image_path[:-len('page.png')]
        names = set()
        for item in child['files']:
            require(type(item) is dict and set(item) == {'name', 'path', 'size_bytes', 'sha256', 'media_type'},
                    'COMPACT_CHILD_FILE_SCHEMA')
            name = item['name']
            require(_allowed_child_name(name) and name not in names, 'COMPACT_CHILD_FILE_SCOPE')
            names.add(name)
            descriptor = {k: v for k, v in item.items() if k != 'name'}
            require(item['path'] == logical_prefix + name and inventory.get(item['path']) == descriptor,
                    'COMPACT_CHILD_PAYLOAD_BINDING')
            scratch = prefix + '/' + name
            require(scratch not in seen, 'COMPACT_DUPLICATE_SCRATCH')
            seen.add(scratch)
            candidates.append({'scratch': scratch, **descriptor})
        require({'page.png', 'truth.json', 'transform.json'} <= names, 'COMPACT_CHILD_REQUIRED_FILES')
        child_records.append({'path': prefix + '/CHILD.json', 'sha256': child_sha})
    plan_record = {'policy': _POLICY, 'capture_sha256': capture_sha, 'request_sha256': request_sha,
                   'terminal_sha256': terminal_sha, 'child_records': child_records, 'files': candidates}
    return plan_record, states


def _unchanged_records(product, workspace, plan):
    for root, name, expected in ((product, 'CAPTURE.json', plan['capture_sha256']),
            (workspace, 'REQUEST.json', plan['request_sha256']),
            (workspace, 'TERMINAL.json', plan['terminal_sha256'])):
        require(digest(read_file(root, name, max_bytes=_MAX_METADATA, single_link=True)) == expected,
                'COMPACT_BINDING_CHANGED_DURING_OPERATION')
    for record in plan['child_records']:
        require(digest(read_file(workspace, record['path'], max_bytes=_MAX_METADATA,
            single_link=True)) == record['sha256'], 'COMPACT_CHILD_RECORD_CHANGED')


def compact_capture(output, *, apply=False, protected=()):
    """Plan by default; apply removes only current proven duplicate child files.

    Completed-input and musical qualification are not rerun. The retention gate
    checks every final payload's current bytes and the complete journal binding;
    nothing in the final product is changed. A matching predeletion plan permits
    idempotent continuation after interruption, never arbitrary missing scratch.
    """
    require(type(apply) is bool, 'COMPACT_APPLY_FLAG')
    protected = (*protected, *protected_output_roots(Path(__file__).resolve().parents[3]))
    product = validate_external_root(Path(output), protected)
    directory(product, 'completed capture product')
    workspace = validate_external_root(product.with_name(product.name + '.capture-work'), protected)
    directory(workspace, 'capture workspace')
    require(not (workspace / 'product').exists(), 'COMPACT_UNPUBLISHED_STAGE')
    preliminary, _ = _record(workspace, 'REQUEST.json')
    declared = preliminary.get('binding', {}).get('request', {}).get('sources')
    require(type(declared) is list and declared, 'COMPACT_SOURCE_ROOTS')
    require(all(type(s) is dict and type(s.get('run_root')) is str
        and Path(s['run_root']).is_absolute() for s in declared), 'COMPACT_SOURCE_ROOT_SCHEMA')
    source_roots = tuple(Path(s['run_root']) for s in declared)
    with operation_lock(product, 'capture', protected=(*protected, *source_roots)):
        plan, final_states = _snapshot(product, workspace)
        # Request sources are never candidates, including a maliciously aliased
        # source root inside either the output or its scratch workspace.
        request, _ = _record(workspace, 'REQUEST.json')
        roots = request['binding']['request'].get('sources')
        require(type(roots) is list and roots, 'COMPACT_SOURCE_ROOTS')
        for source in roots:
            require(type(source) is dict and type(source.get('run_root')) is str
                and Path(source['run_root']).is_absolute(),
                    'COMPACT_SOURCE_ROOT_SCHEMA')
            for root in (product, workspace):
                validate_external_root(root, (Path(source['run_root']),))
        plan_path = workspace / 'COMPACTION.json'
        existing = plan_path.exists() or plan_path.is_symlink()
        if existing:
            saved, _ = _record(workspace, plan_path.name)
            require({k: v for k, v in saved.items() if k != 'record_sha256'} == plan,
                    'COMPACT_PLAN_CHANGED')
        pending = []
        already_removed = 0
        for item in plan['files']:
            path = workspace / item['scratch']
            state = checked_regular(path, allow_missing=True)
            if state is None:
                require(existing, 'COMPACT_SCRATCH_MISSING_WITHOUT_PLAN')
                already_removed += 1
                continue
            descriptor = {k: item[k] for k in ('path', 'size_bytes', 'sha256', 'media_type')}
            original = _payload(product, descriptor)
            duplicate = read_file(workspace, item['scratch'], max_bytes=_MAX_PAYLOAD,
                expected_size=item['size_bytes'], single_link=True)
            require(original == duplicate, 'COMPACT_SCRATCH_NOT_IDENTICAL')
            pending.append((item, file_identity(state)))
        _unchanged_records(product, workspace, plan)
        for path, identity in final_states.items():
            require(file_identity(checked_regular(product / path)) == identity, 'COMPACT_FINAL_FILE_CHANGED')
        if apply:
            _publish_record(workspace, plan_path.name, plan)
        removed, logical_bytes = [], 0
        for item, expected_identity in pending if apply else ():
            path = workspace / item['scratch']
            require(file_identity(checked_regular(path)) == expected_identity, 'COMPACT_SCRATCH_CHANGED')
            require(file_identity(checked_regular(product / item['path'])) == final_states[item['path']],
                    'COMPACT_KEEPER_CHANGED')
            descriptor = {k: item[k] for k in ('path', 'size_bytes', 'sha256', 'media_type')}
            require(_payload(product, descriptor) == read_file(workspace, item['scratch'],
                max_bytes=_MAX_PAYLOAD, expected_size=item['size_bytes'], single_link=True),
                'COMPACT_CHANGED_BEFORE_UNLINK')
            # Close the read/stat window as far as a cooperating-writer lock
            # permits. This is not protection from a hostile privileged actor.
            require(file_identity(checked_regular(path)) == expected_identity, 'COMPACT_SCRATCH_CHANGED')
            path.unlink()
            sync_directory(path.parent)
            removed.append(item['scratch'])
            logical_bytes += item['size_bytes']
        _unchanged_records(product, workspace, plan)
        if apply:
            _publish_record(workspace, 'COMPACTED.json', {'policy': _POLICY,
                'plan_sha256': canonical_digest(plan), 'files': len(plan['files']),
                'logical_bytes': sum(item['size_bytes'] for item in plan['files'])})
        return {'status': 'COMPACTED' if apply else 'COMPACTION_PLANNED',
            'policy': _POLICY, 'product': str(product), 'workspace': str(workspace),
            'candidate_files': len(plan['files']), 'remaining_before_apply': len(pending),
            'already_removed_files': already_removed, 'removed_files': len(removed),
            'removed_logical_bytes': logical_bytes, 'candidate_paths': [i['scratch'] for i in plan['files']],
            'removed_paths': removed, 'disk_space_reclaimed_bytes': None,
            'preserved': ['final product', 'REQUEST.json', 'TERMINAL.json', 'CHILD.json', 'inputs', 'attempts'],
            'verification_scope': 'current complete payload bytes and journal binding; no new music-quality claim'}
