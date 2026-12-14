"""Independent rational-tree source reconstruction without Cell/composer code."""
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio


def validate_windows(source):
    from score_data_generator.notation.rational_tuplets import normalize
    policy = normalize(source['grammar_plan']['policy']['metric_rhythm'])
    voices = {v['voice_id'] for v in source['voices']}
    groups = {r['relation_id']: r for r in source['relations'] if r['kind'] == 'tuplet'}
    require(len(groups) <= 512, 'RATIONAL_GROUP_TOTAL_CAP')
    seen, owned = set(), {}
    for window in policy['windows']:
        if window['voice_id'] not in voices:
            require(source.get('view_projection') is not None, 'RATIONAL_VIEW_OWNER')
            continue
        if window.get('boundary')=='across_measures':
            from .rational_boundaries import validate_window
            used,members=validate_window(source,window,groups)
            require(not seen.intersection(used) and not set(owned).intersection(members),'RATIONAL_OVERLAPPING_WINDOWS')
            seen.update(used);owned.update(members)
            continue
        start, span = Fraction(*window['onset']), Fraction(*window['span'])
        rows = sorted((e for e in source['events'] if e['voice_id'] == window['voice_id']
            and e['measure_index'] == window['measure_index'] and start <= _ratio(e['onset']) < start + span),
            key=lambda e: _ratio(e['onset']))
        roots = [r for r in groups.values() if r.get('parent_tuplet_id') is None and rows
            and r['event_ids'] == [e['event_id'] for e in rows]]
        require(len(roots) == 1, 'RATIONAL_ROOT_MEMBERSHIP')
        cursor, ordinal = start, 0
        def visit(identity, parent, ratio, children, factors, depth):
            nonlocal cursor, ordinal
            require(depth <= 4 and identity in groups and identity not in seen, 'RATIONAL_TREE_IDENTITY')
            seen.add(identity)
            group = groups[identity]
            require(group['ratio'] == ratio and group.get('parent_tuplet_id') == parent
                and 'parent_tuplet_id' in group and group['voice_id'] == window['voice_id']
                and group['staff_id'] == rows[0]['semantic_staff_id'] and not group['note_ids']
                and not group['beam_levels'] and not group['breaks'] and group['value'] is None,
                'RATIONAL_LOCAL_GROUP_AUTHORITY')
            product = factors[0] * ratio[0], factors[1] * ratio[1]
            lo = ordinal
            for index, node in enumerate(children):
                if node['kind'] == 'group':
                    visit(identity + '_' + str(index), identity, node['ratio'], node['children'], product, depth + 1)
                    continue
                require(ordinal < len(rows), 'RATIONAL_LEAF_COUNT')
                event = rows[ordinal]
                duration = Fraction(product[1], node['base'] * product[0]) * sum(
                    (Fraction(1, 2**i) for i in range(node['dots'] + 1)), Fraction(0))
                require(duration.denominator <= 2**20 and event['event_id'] not in owned
                    and event['voice_id'] == group['voice_id'] and event['semantic_staff_id'] == group['staff_id']
                    and event['tuplet_group_id'] == identity and event['beam_group_id'] is None
                    and event['notated_duration'] == {'base': node['base'], 'dots': node['dots'], 'tuplet_ratio': list(product)}
                    and _ratio(event['onset']) == cursor and _ratio(event['duration']) == duration
                    and event['kind'] == ('rest' if node['rest'] else 'note')
                    and len(event['notes']) == int(not node['rest']), 'RATIONAL_EFFECTIVE_LEAF')
                owned[event['event_id']] = identity
                cursor += duration; ordinal += 1
            require(group['event_ids'] == [e['event_id'] for e in rows[lo:ordinal]], 'RATIONAL_ORDERED_MEMBERS')
        visit(roots[0]['relation_id'], None, window['ratio'], window['children'], (1, 1), 1)
        require(ordinal == len(rows) and cursor == start + span, 'RATIONAL_WINDOW_EXACT_SUM')
    require(seen == set(groups), 'RATIONAL_ORPHAN_OR_CYCLE')
    expected_beams={r['relation_id']+'_beam' for r in groups.values() if r.get('parent_tuplet_id') is None
        and any(e['event_id'] in r['event_ids'] and e['beam_group_id']==r['relation_id']+'_beam' for e in source['events'])}
    require({r['relation_id'] for r in source['relations'] if 'fragment_policy' in r}==expected_beams,'GLOBAL_BEAM_ORPHAN')
    for event in source['events']:
        require((event['event_id'] in owned) == (event['tuplet_group_id'] is not None)
            == (event['notated_duration']['tuplet_ratio'] is not None), 'RATIONAL_UNDECLARED_LEAF')
    return owned
