"""Small R5 support/observed joins, not an independent symbol catalogue."""
from collections import Counter, defaultdict

from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.contracts.json_codec import parse_json_strict
from score_data_generator.filesystem.records import publish_report
from score_data_generator.execution.store import content_inventory




def capture_coverage(plan, outcomes, root, *, export_index=False):
    accepted = {p['score_id']: outcomes[p['score_id']]['metadata'] for p in plan.parents if p['score_id'] in outcomes and outcomes[p['score_id']]['status'] == 'PASSED'}
    effects, families, severities = (defaultdict(set), defaultdict(set), Counter())
    continuations = defaultdict(set)
    masks = support_maps = total_bytes = score_pixels = 0
    rows = []
    for identity, metadata in accepted.items():
        family = metadata['music']['family']
        products = [('', metadata), *((v['directory'] + '/', v['metadata']) for v in metadata.get('score_views', []))]
        for child in (child for _, product in products for child in product['children']):
            for effect in child['effects']:
                effects[effect].add(identity)
                families[effect].add(family)
            severities[child['severity']] += 1
        for doc in (doc for _, product in products for doc in product['capture_quality']['continuity'].values()):
            for kind, count in doc['chain_counts'].items():
                if count:
                    continuations[kind].add(identity)
            if doc['middle_page_chains']:
                continuations['endpoint_free_middle_page'].add(identity)
        sample = root / 'samples' / identity
        for entry in content_inventory(sample):
            name = entry['path']
            total_bytes += entry['size_bytes'] if 'size_bytes' in entry else (sample / name).stat().st_size
            masks += int('staff_targets/' in name and name.endswith('.png'))
            support_maps += int('/appearance/' in name and name.endswith('.png'))
        for render in (render for _, product in products for render in product['renders']):
            for page in render['pages']:
                score_pixels += page['raster_size'][0] * page['raster_size'][1] * (1 + len(next((p for p in plan.parents if p['score_id'] == identity))['capture_specs']))
        for directory, _ in products:
            for line in (sample / directory / 'staff_view.jsonl').read_bytes().splitlines():
                row = parse_json_strict(line)
                prefix = 'samples/' + identity + '/' + directory
                for key in ('image', 'staff_truth', 'transform'):
                    if row.get(key):
                        row[key] = prefix + row[key]
                row['targets'] = {key: prefix + value for key, value in row['targets'].items()}
                row['appearance_support'] = {key: prefix + value for key, value in row.get('appearance_support', {}).items()}
                rows.append(row)
    debt = {name: {'required_parents': count, 'accepted_parents': len(effects[name])} for name, count in plan.content['capture_quotas'].items() if len(effects[name]) < count}
    if total_bytes > plan.content['budgets']['max_payload_bytes'] or score_pixels > plan.content['budgets']['max_total_score_pixels']:
        raise ValueError('R5_ACTUAL_AGGREGATE_BYTE_OR_PIXEL_BUDGET')
    index_bytes = b''.join((canonical_json_bytes(row) + b'\n' for row in rows))
    if export_index:
        publish_report(root / 'staff_view.jsonl', index_bytes)
    elif (root / 'staff_view.jsonl').read_bytes() != index_bytes:
        raise ValueError('R5_AGGREGATE_STAFF_VIEW_MISMATCH')
    return {'status': 'SATISFIED' if not debt else 'DEBT_REMAINING', 'coverage_debt': debt, 'effect_parent_counts': {k: len(v) for k, v in sorted(effects.items())}, 'effect_families': {k: sorted(v) for k, v in sorted(families.items())}, 'severity_child_counts': dict(sorted(severities.items())), 'continuity_parent_counts': {k: len(v) for k, v in sorted(continuations.items())}, 'staff_view_rows': len(rows), 'mandatory_staff_masks': masks, 'appearance_support_maps': support_maps, 'payload_bytes': total_bytes, 'score_pixels': score_pixels, 'visible_staff_ink': 'NOT_COMPUTED', 'rendered_staff_contribution': 'NOT_COMPUTED', 'staff_source': 'actual_final_svg_truth_export_not_image_recognition', 'training_admitted': False}
