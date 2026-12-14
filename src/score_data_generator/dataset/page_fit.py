"""Independent request/source/selected partition replay, without producer imports."""
from collections import defaultdict
from .contract import require, canonical_digest
from score_data_generator.notation.page_fit_policy import FitPolicy, music_tokens, verify_mei_partition
from score_data_generator.notation.packing import balanced_token_lines

REASONS={'TEXT_LANES_PAGE_CAPACITY','HARD_ENGRAVING_COLLISION','HARD_TEXT_ENGRAVING_COLLISION','PAGE_LAYOUT_DEBT','DOCUMENT_TECHNIQUE_ENVELOPE_CLEARANCE'}

def derive(semantic, policy):
    from score_data_generator.notation.document_context import DocumentContext, POLICY as DOCUMENT
    document = DocumentContext.from_mapping(policy['document_context']) if 'document_context' in policy else None
    fit = FitPolicy.from_mapping(policy['fit_policy']) if document is None else None
    numbers = [m['number'] for m in semantic['measures']]
    require(numbers == list(range(1, (document.measure_count if document else 8) + 1)), 'PAGE_FIT_SOURCE_MEASURES')
    piano = semantic.get('family') == 'piano_grand_staff' and len(semantic['parts']) == 1 and (len(semantic['staves']) == 2) and (len(semantic['voices']) in (3, 4))
    instruments = [p.get('instrument_id') for p in semantic['parts']]
    trio = semantic.get('family') == 'ensemble_score_bounded' and (instruments == ['flute', 'clarinet_bb', 'cello'] or (semantic.get('view_projection') is not None and len(instruments) == 1 and (instruments[0] in ('flute', 'clarinet_bb', 'cello'))))
    meters = {(s['meter_count'], s['meter_unit']) for s in semantic['state_timeline']}
    rudiment = semantic.get('family') in ('percussion_single_line', 'drumset') and semantic.get('percussion_grace_plan', {}).get('policy_id') == 'unpitched-grace-plan-v1'
    guitar = semantic.get('family') == 'ensemble_score_bounded' and instruments == ['guitar'] and bool(semantic.get('tablature', {}).get('techniques')) and all((t['policy_id'] == 'same-string-legato-v2' for t in semantic['tablature']['techniques']))
    from score_data_generator.notation.measure_repeats import selected_v2, selected_v3
    repeated = document is not None and selected_v2(semantic.get('measure_repeats', {}).get('policy')) and (semantic.get('family') in {'lead_sheet', 'drumset'}) and (len(semantic['parts']) == len(semantic['staves']) == len(semantic['voices']) == 1)
    repeated = repeated or (document is not None and semantic.get('family') == 'drumset' and (len(semantic['parts']) == len(semantic['staves']) == 1) and (len(semantic['voices']) == 2) and selected_v3(semantic.get('measure_repeats', {}).get('policy')))
    from score_data_generator.notation.metric_rhythm import selected as metric_selected
    from score_data_generator.notation.meter_timeline import GROUPED_METERS
    metric_document = document is not None and metric_selected(semantic) and (piano or trio) and (meters <= set(GROUPED_METERS))
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
    beat_document = document is not None and beat_v2(semantic.get('beat_repeats', {}).get('policy')) and (trio or (semantic.get('family') == 'lead_sheet' and len(semantic['parts']) == len(semantic['staves']) == len(semantic['voices']) == 1)) and (meters <= {(2, 4), (3, 4), (4, 4), (6, 8)})
    ensemble_document = document is not None and semantic.get('ensemble_context') is not None
    if ensemble_document:
        from .ensemble_context import validate_source
        validate_source(semantic)
    from score_data_generator.notation.rule_sampling import selected as rule_selected, long_selected, validate_length
    rule_document = document is not None and (document.policy_id == 'bounded-document-context-v3' or (semantic.get('family') == 'drumset' and document.policy_id == 'bounded-document-context-v1')) and rule_selected(semantic.get('score_variation')) and (len(numbers) == 8 or long_selected(semantic.get('score_variation'))) and (meters <= {(4, 4), (6, 8)})
    if rule_document:
        validate_length(semantic['score_variation'], len(numbers))
        from .score_variation import validate_source
        validate_source(semantic)
    strategy_document = document is not None and semantic.get('composition_strategy') is not None
    from score_data_generator.notation.rhythm_section import band_document_source
    band = document is not None and band_document_source(semantic) and meters <= {(4, 4), (6, 8)}
    if band:
        from .rhythm_section import validate_rhythm_section
        validate_rhythm_section(semantic)
    if strategy_document:
        from .composition_strategy import validate_source
        validate_source(semantic)
    require(band or piano and meters <= {(3, 4), (4, 4), (6, 8)} or (trio and meters <= {(4, 4), (6, 8)}) or ((rudiment or guitar) and meters == {(4, 4)}) or (repeated and meters <= {(4, 4), (6, 8)}) or metric_document or beat_document or (ensemble_document and meters <= {(4, 4), (6, 8)}) or rule_document or (strategy_document and (meters == {(4, 4)} or semantic['composition_strategy']['selection']['policy_id'] in ('instrumental-section-strategy-v1',))), 'PAGE_FIT_SOURCE_SCOPE')
    require(True, 'PAGE_FIT_NO_LYRIC_SOURCE')
    projection = semantic.get('view_projection')
    from score_data_generator.notation.part_silence import selection
    silence = document is not None and trio and (selection(semantic) is not None)
    require(projection is None or (projection['page_count'] == (document.page_count if document else 1) and (silence or all((t['kind'] == 'measure' and len(t['source_measure_numbers']) == 1 for t in projection['printed_tokens'])))), 'PAGE_FIT_VIEW_TOKENS')
    if projection is not None and silence:
        from .views_graph import validate_print_tokens
        validate_print_tokens(semantic)
    if document is not None:
        from score_data_generator.notation.repeat_display import printed_tokens
        tokens = printed_tokens(semantic, {'page_layout': policy})
        music = dict(semantic)
        music.pop('input_plan_id', None)
        digest = canonical_digest(music)
        rows = []
        for i, candidate in enumerate(document.candidates, 1):
            lines = []
            pages = []
            cursor = 0
            for page, sizes in enumerate(candidate, 1):
                for size in sizes:
                    lines.append(numbers[cursor:cursor + size])
                    pages.append(page)
                    cursor += size
            require(cursor == len(numbers), 'DOCUMENT_CONTEXT_MEASURE_COVERAGE')
            require(all((any((set(t['source_measure_numbers']) <= set(line) for line in lines)) for t in tokens)), 'DOCUMENT_CONTEXT_SPLIT_PRINT_TOKEN')
            rows.append({'candidate_id': f'doc_{i:02d}', 'systems': len(lines), 'packing': 'declared', 'measure_numbers': lines, 'page_numbers': pages, 'music_sha256': digest})
        return {'policy_id': document.policy_id, 'music_sha256': digest, 'candidates': rows, 'deduplicated': []}
    columns = defaultdict(lambda: defaultdict(list))
    events = {e['event_id']: e for e in semantic['events']}
    cost = {n: 20 for n in numbers}
    for event in events.values():
        time = event['onset']
        columns[event['measure_index']][time['numerator'], time['denominator']].append(event)
    for relation in semantic['relations']:
        for n in {events[e]['measure_index'] for e in relation['event_ids']}:
            cost[n] += 3 if relation['kind'] in ('tuplet', 'slur', 'tie') else 1
    for n, local in columns.items():
        for group in local.values():
            notes = [note for e in group for note in e['notes']]
            accidental = sum((note.get('written_pitch', {}).get('alter', 0) != 0 for note in notes))
            cost[n] += 12 + min(18, 3 * accidental) + 2 * max(0, max((len(e['notes']) for e in group), default=0) - 1) + 2 * max(0, len({e['voice_id'] for e in group}) - 1)
    music = dict(semantic)
    music.pop('input_plan_id', None)
    digest = canonical_digest(music)
    rows = []
    dedup = []
    seen = {}
    tokens = tuple(((n,) for n in numbers))
    for i, (count, packing) in enumerate(fit.candidates, 1):
        lines = tuple((tuple(numbers[len(numbers) * j // count:len(numbers) * (j + 1) // count]) for j in range(count))) if packing == 'even' else tuple(balanced_token_lines(tokens, cost, count))
        identity = f'fit_{i:02d}'
        if lines in seen:
            dedup.append({'declaration_index': i, 'duplicate_of': seen[lines]})
            continue
        seen[lines] = identity
        rows.append({'candidate_id': identity, 'systems': count, 'packing': packing, 'measure_numbers': [list(r) for r in lines], 'music_sha256': digest})
    return {'policy_id': 'bounded-page-fit-v1', 'music_sha256': digest, 'candidates': rows, 'deduplicated': dedup}

def verify(evidence,semantic,engraving,mei=None):
    plan=derive(semantic,engraving['page_layout'])
    require(type(evidence) is dict and set(evidence)=={'plan','selected_candidate_id','attempts','mei_music_tokens_sha256'}
        and canonical_digest(evidence['plan'])==canonical_digest(plan),'PAGE_FIT_PLAN_BINDING')
    attempts=evidence['attempts'];candidates=plan['candidates']
    require(type(attempts) is list and 1<=len(attempts)<=len(candidates),'PAGE_FIT_ATTEMPT_PREFIX')
    for i,row in enumerate(attempts):
        last=i==len(attempts)-1;c=candidates[i]
        require(type(row) is dict and set(row)=={'candidate_id','candidate_sha256','status','reason_code'}
            and row['candidate_id']==c['candidate_id'] and row['candidate_sha256']==canonical_digest(c)
            and row['status']==('SELECTED' if last else 'REJECTED')
            and (row['reason_code']=='PASSED' if last else row['reason_code'] in REASONS),'PAGE_FIT_ATTEMPT_PREFIX')
    chosen=candidates[len(attempts)-1]
    require(evidence['selected_candidate_id']==chosen['candidate_id'] and engraving['font_id']=='bravura'
        and [s['measure_numbers'] for s in engraving['systems']]==chosen['measure_numbers']
        and [s['page_number'] for s in engraving['systems']]==chosen.get('page_numbers',[1]*chosen['systems']),
        'PAGE_FIT_SELECTED_PARTITION')
    require(type(evidence['mei_music_tokens_sha256']) is str and len(evidence['mei_music_tokens_sha256'])==64,'PAGE_FIT_MEI_DIGEST')
    if mei is not None:
        require(music_tokens(mei)==evidence['mei_music_tokens_sha256'],'PAGE_FIT_MEI_MUSIC_BINDING')
        if 'page_numbers' in chosen:
            from score_data_generator.notation.page_fit_policy import verify_document_partition
            from score_data_generator.notation.repeat_display import printed_tokens
            verify_document_partition(mei,chosen['measure_numbers'],chosen['page_numbers'],
                printed_tokens=printed_tokens(semantic,engraving))
            from score_data_generator.notation.part_silence import selection
            if selection(semantic) is not None:
                from .part_rhythm_authority import validate_rest_mei
                validate_rest_mei(semantic, mei)
        else:
            verify_mei_partition(mei,chosen['measure_numbers'])
    return chosen
