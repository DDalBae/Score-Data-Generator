"""Content observations reconstructed without composer, renderer or receipts."""
from fractions import Fraction
from score_data_generator.contracts import canonical_sha256
from score_data_generator.notation.variation_streams import normalize, lineage
from .contract import require


def fingerprints(source):
    voices={v['voice_id']:i for i,v in enumerate(source['voices'])}
    events=sorted(source['events'],key=lambda e:(voices[e['voice_id']],e['measure_index'],Fraction(e['onset']['numerator'],e['onset']['denominator']),e['event_id']))
    event_ids={e['event_id']:i for i,e in enumerate(events)}
    leaves={n['note_id']:(i,j) for i,e in enumerate(events) for j,n in enumerate(e['notes'])}
    tied={r['note_ids'][1] for r in source['relations'] if r['kind']=='tie'}
    first=next((n['sounding_midi'] for e in events for n in e['notes'] if 'sounding_midi' in n),None)
    exact=[];normalized=[];rhythm=[];contours=[];previous={}
    for e in events:
        notes=[];relative=[];fresh=[]
        for n in e['notes']:
            if 'sounding_midi' in n:
                notes.append([n['sounding_midi'],n['written_pitch']]);relative.append(n['sounding_midi']-first)
            else:
                # Drum identity is a hit, never fake pitched C4 or MIDI zero.
                hit={k:v for k,v in n.items() if k not in ('note_id',)}
                notes.append(hit);relative.append(hit)
            fresh.append(n['note_id'] not in tied)
        common=[voices[e['voice_id']],e['measure_index'],e['onset'],e['duration'],e['kind'],e['notated_duration'],fresh]
        exact.append([*common,notes]);normalized.append([*common,relative]);rhythm.append([*common,len(notes)])
        pitches=[n['sounding_midi'] for n in e['notes'] if n['note_id'] not in tied and 'sounding_midi' in n]
        voice=voices[e['voice_id']]
        if not e['notes']:previous.pop(voice,None)
        if pitches:
            pitch=min(pitches);contours.append([voice,None if voice not in previous else pitch-previous[voice],e['duration']]);previous[voice]=pitch
    relations=[]
    for r in source['relations']:
        relations.append([r['kind'],[event_ids[e] for e in r.get('event_ids',[])],
            [leaves[n] for n in r.get('note_ids',[])],r.get('ratio'),r.get('value')])
    roles=[v.get('role', 'kit_upper' if v.get('number')==1 else 'kit_kick') for v in source['voices']]
    base={'roles':roles,'measures':[m['duration'] for m in source['measures']],'relations':relations}
    # Instrument names, IDs, seed, key labels, views, page/font and cue overlays
    # do not enter normalized musical structure.
    return {'exact_content':canonical_sha256({**base,'events':exact}),
        'normalized_music':canonical_sha256({**base,'events':normalized}),
        'rhythm_activity_texture':canonical_sha256({**base,'events':rhythm}),
        'relative_contour':canonical_sha256(contours),
        'distance_vector':{'events':len(events),'fresh_leaves':sum(n['note_id'] not in tied for e in events for n in e['notes']),
            'rests':sum(not e['notes'] for e in events),'duration_kinds':len({(e['duration']['numerator'],e['duration']['denominator']) for e in events}),
            'chord_cardinalities':sorted({len(e['notes']) for e in events}),
            'tuplets':sum(r['kind']=='tuplet' for r in source['relations'])}}


def observe(source):
    selection=source.get('score_variation',{}).get('policy',{})
    from score_data_generator.notation.rule_sampling import selected as sampled, address
    if sampled(selection):
        from .score_variation import validate_source
        observed=validate_source(source)
        return {'policy_id': selection['policy_id'], 'requested_difficulty': selection['difficulty'],
            'address': address(selection, 'structure'), 'fingerprints': fingerprints(source),
            'lineage': {'logical_family': selection['sampling']['logical_family'],
                'root_seed': selection['root_seed'], 'seed_index': selection['sampling']['seed_index'],
                'candidate_index': selection['sampling']['candidate_index']},
            'statistical_independence': 'NOT_CLAIMED',
            'native_coverage': 'NOT_INFERRED_FROM_SOURCE_SURVEY',
            **({'role_motion':observed['role_motion_observation']}
                if 'role_motion_observation' in observed else {})}
    if 'batch' not in selection:return None
    batch=normalize(selection['batch'])
    require(batch['kind']==source['score_variation']['kind'],'DIVERSITY_BATCH_KIND')
    from .score_variation import validate_source
    validate_source(source)
    return {'policy_id':batch['policy_id'],'requested_difficulty':selection['difficulty'],
        'address':batch,'lineage':lineage(batch),'fingerprints':fingerprints(source),
        'intentional_returns':[s['section_id'] for s in source['score_variation']['sections'] if s['function']=='return'],
        'statistical_independence':'NOT_CLAIMED','native_coverage':'NOT_INFERRED_FROM_SOURCE_SURVEY'}


STRUCTURE_OBSERVER = 'actual-music-structure-observer-v1'


def _ratio(value):
    return [value.numerator, value.denominator]


def _time(value):
    return Fraction(value['numerator'], value['denominator'])


def _declared_graph(source, voices):
    """Declaration only: no event-effect credit is earned by this graph."""
    strategy = source.get('composition_strategy') or {}
    form = (source.get('grammar_plan') or {}).get('policy', {}).get('section_form') or {}
    rows = strategy.get('sections') or form.get('sections') or (source.get('score_variation') or {}).get('sections') or []
    ids = {row['section_id']: i for i, row in enumerate(rows)}
    materials = {}
    graph, lengths = [], []
    for i, row in enumerate(rows):
        reference = row.get('reference')
        if isinstance(reference, str):
            require(reference in ids, 'STRUCTURE_REFERENCE_OWNER')
            reference = ids[reference]
        require(reference is None or type(reference) is int and 0 <= reference < i,
            'STRUCTURE_REFERENCE_ORDER')
        voice_rows = []
        for voice in row.get('voices', []):
            ref = voice.get('motive_ref')
            target = None
            if ref is not None:
                if ref['kind'] == 'section':
                    require(ref['ref'] in ids and ids[ref['ref']] < i, 'STRUCTURE_REFERENCE_ORDER')
                    target = ['section', ids[ref['ref']]]
                else:
                    key = ref['ref']
                    if key not in materials: materials[key] = len(materials)
                    target = ['material', materials[key]]
            # Operator types define the coarse graph; numerical parameters and
            # section lengths stay separate from this observation.
            voice_rows.append([voices[voice['voice_id']], target,
                [op['kind'] for op in voice.get('operations', [])]])
        graph.append([row.get('function'), reference, row.get('transformation'), voice_rows])
        lengths.append(row.get('measure_count', row.get('end_measure', row['start_measure']) - row['start_measure'] + 1))
    return {'rows': graph, 'fingerprint': canonical_sha256(graph), 'section_lengths': lengths,
        'effect_status': 'DECLARATION_ONLY_NO_ACTUAL_EFFECT_CREDIT'}


def _motif_token(row, first_pitch, first_duration):
    if row[0] == 'rest':
        return ['rest', _ratio(row[1] / first_duration)]
    _, pitches, hits, duration, accent = row
    return ['attack', [p - first_pitch for p in pitches] if pitches else [], hits,
        _ratio(duration / first_duration), accent]


def _motifs(rows, width):
    attacks = [i for i, row in enumerate(rows) if row[0] == 'attack']
    result = {}
    for start in range(max(0, len(attacks) - width + 1)):
        chunk = rows[attacks[start]:attacks[start + width - 1] + 1]
        anchor = chunk[0]
        first = min(anchor[1]) if anchor[1] else 0
        token = [_motif_token(row, first, anchor[3]) for row in chunk]
        digest = canonical_sha256(token)
        result[digest] = result.get(digest, 0) + 1
    return result


def observe_structure(source, *, max_events=65536, max_bins=16384):
    """Observe actual music without composing, rendering or trusting receipts.

    This is an explicitly versioned observation, not source validation or a
    quality score. Fresh attacks exclude tie arrivals (including held leaves of
    partial chords); fully tied events do not reset predecessors, rests do.
    Motif shingles omit absolute location and global transposition and use exact
    duration ratios. Their accent is bar-start versus other onset, not a claim
    about every meter's strong beats. Activity uses absolute quarter-note bins.
    These meanings deliberately do not change fingerprints() or observe().
    """
    require(type(max_events) is int and 1 <= max_events <= 65536
        and type(max_bins) is int and 1 <= max_bins <= 16384, 'STRUCTURE_OBSERVATION_BOUND')
    require(type(source) is dict and 1 <= len(source['voices']) <= 64
        and len(source['events']) <= max_events, 'STRUCTURE_SOURCE_SIZE')
    voice_ids = {v['voice_id']: i for i, v in enumerate(source['voices'])}
    require(len(voice_ids) == len(source['voices']), 'STRUCTURE_VOICE_IDENTITY')
    require(len({e['event_id'] for e in source['events']}) == len(source['events']),
        'STRUCTURE_EVENT_IDENTITY')
    starts, durations, total = [], [], Fraction()
    for measure in source['measures']:
        duration = _time(measure['duration'])
        require(duration > 0, 'STRUCTURE_MEASURE_DURATION')
        starts.append(total); durations.append(duration); total += duration
    bin_width = Fraction(1, 4)
    bin_count = (total.numerator * 4 + total.denominator - 1) // total.denominator
    require(0 < bin_count <= max_bins and bin_count * len(voice_ids) <= 262144,
        'STRUCTURE_ACTIVITY_SIZE')
    notes = {n['note_id']: (e, n) for e in source['events'] for n in e['notes']}
    require(len(notes) == sum(len(e['notes']) for e in source['events']), 'STRUCTURE_NOTE_IDENTITY')
    tied, successors = set(), {}
    for relation in source['relations']:
        if relation['kind'] != 'tie': continue
        a, b = relation['note_ids']
        require(a in notes and b in notes and a not in successors and b not in tied,
            'STRUCTURE_TIE_OWNER')
        successors[a] = b; tied.add(b)
    assignments = {}
    for assignment in (source.get('tablature') or {}).get('assignments', []):
        require(assignment['note_id'] not in assignments, 'STRUCTURE_TAB_NOTE_IDENTITY')
        assignments[assignment['note_id']] = assignment
    local = [[] for _ in voice_ids]
    for event in source['events']:
        require(event['voice_id'] in voice_ids and type(event['measure_index']) is int
            and 1 <= event['measure_index'] <= len(starts), 'STRUCTURE_EVENT_OWNER')
        bar = event['measure_index'] - 1
        onset, duration = _time(event['onset']), _time(event['duration'])
        require(onset >= 0 and duration > 0 and onset + duration <= durations[bar],
            'STRUCTURE_EVENT_TIME')
        local[voice_ids[event['voice_id']]].append((starts[bar] + onset, event))
    activity, observations, sequences, motif4, motif8, exact = [], [], [], [], [], []
    guitar_attacks, bass_holds = [], []
    for vi, voice in enumerate(source['voices']):
        rows = sorted(local[vi], key=lambda pair: (pair[0], pair[1]['event_id']))
        require(all(a + _time(e['duration']) <= b
            for (a, e), (b, _) in zip(rows, rows[1:])), 'STRUCTURE_VOICE_OVERLAP')
        bins = [[0, 0, Fraction(), Fraction(), 0, Fraction()] for _ in range(bin_count)]
        sequence, prior, run, longest, pairs, repeated = [], None, 0, 0, 0, 0
        attack_count = fresh_count = rests = fully_tied = partial = 0
        for absolute, event in rows:
            length = _time(event['duration']); end = absolute + length
            fresh = [n for n in event['notes'] if n['note_id'] not in tied]
            pitches = tuple(sorted(n['sounding_midi'] for n in fresh if 'sounding_midi' in n))
            hits = sorted(n['instrument_id'] for n in fresh if 'sounding_midi' not in n)
            signature = (pitches, tuple(hits))
            if not event['notes']:
                rests += 1; prior = None; run = 0
                sequence.append(('rest', length))
            elif not fresh:
                fully_tied += 1
            else:
                attack_count += 1; fresh_count += len(fresh)
                partial += len(fresh) < len(event['notes'])
                if prior is not None:
                    pairs += 1; repeated += signature == prior
                run = run + 1 if signature == prior else 1
                longest = max(longest, run); prior = signature
                sequence.append(('attack', pitches, hits, length,
                    'bar_start' if _time(event['onset']) == 0 else 'other_onset'))
            first_bin = absolute // bin_width
            last_bin = (end.numerator * 4 + end.denominator - 1) // end.denominator
            for bi in range(first_bin, last_bin):
                overlap = min(end, (bi + 1) * bin_width, total) - max(absolute, bi * bin_width)
                if overlap <= 0: continue
                bins[bi][2 if event['notes'] else 3] += overlap / bin_width
                bins[bi][4] = max(bins[bi][4], len(event['notes']))
                bins[bi][5] += overlap * len(event['notes']) / bin_width
            if fresh:
                bins[first_bin][0] += 1; bins[first_bin][1] += len(fresh)
            exact.append([vi, _ratio(absolute), _ratio(length), event['kind'],
                [n.get('sounding_midi') for n in event['notes']],
                [n.get('instrument_id') for n in event['notes']],
                [n['note_id'] not in tied for n in event['notes']]])
            if assignments and fresh:
                tab = [assignments.get(n['note_id']) for n in fresh]
                if any(a is not None for a in tab):
                    require(all(a is not None and a['event_id'] == event['event_id'] for a in tab),
                        'STRUCTURE_TAB_ATTACK_OWNER')
                    guitar_attacks.append([vi, _ratio(absolute), _ratio(length),
                        [[a['string_number'], a['fret'], n['sounding_midi']] for a, n in zip(tab, fresh)]])
            if voice.get('role') == 'bass':
                for note in fresh:
                    if 'sounding_midi' not in note: continue
                    cursor, seen, release = note['note_id'], set(), end
                    while cursor in successors:
                        require(cursor not in seen, 'STRUCTURE_TIE_CYCLE')
                        seen.add(cursor); cursor = successors[cursor]
                        later, leaf = notes[cursor]
                        require(later['voice_id'] == voice['voice_id']
                            and leaf.get('sounding_midi') == note['sounding_midi'], 'STRUCTURE_TIE_PITCH_OWNER')
                        begin = starts[later['measure_index'] - 1] + _time(later['onset'])
                        require(begin == release, 'STRUCTURE_TIE_TIME')
                        release = begin + _time(later['duration'])
                    bass_holds.append([vi, _ratio(absolute), _ratio(release), note['sounding_midi']])
        normalized = []
        previous_pitch = None
        for row in sequence:
            if row[0] == 'rest':
                normalized.append(['rest', _ratio(row[1])]); previous_pitch = None
            else:
                anchor = min(row[1]) if row[1] else None
                normalized.append(['attack', None if anchor is None or previous_pitch is None else anchor - previous_pitch,
                    [p - anchor for p in row[1]], row[2], _ratio(row[3]), row[4]])
                if anchor is not None: previous_pitch = anchor
        sequences.append(normalized)
        motif4.append(_motifs(sequence, 4)); motif8.append(_motifs(sequence, 8))
        activity.append([[a, b, _ratio(c), _ratio(d), e, _ratio(f)] for a, b, c, d, e, f in bins])
        observations.append(dict(voice_index=vi, declared_role=voice.get('role'),
            fresh_attack_events=attack_count, fresh_note_leaves=fresh_count, rest_events=rests,
            fully_tied_events=fully_tied, partial_tie_events=partial,
            eligible_adjacent_attack_pairs=pairs, equal_adjacent_attack_pairs=repeated,
            maximum_adjacent_equal_run=longest))
    # IDs, seed, names, pages and declared roles do not count as actual changes.
    actual = {'sequences': sequences, 'activity': activity}
    return dict(algorithm=STRUCTURE_OBSERVER, exact_event_fingerprint=canonical_sha256(exact),
        normalized_actual_fingerprint=canonical_sha256(actual),
        coarse_organization=_declared_graph(source, voice_ids), voices=observations,
        quarter_bins=activity, source_duration=_ratio(total), measure_durations=[_ratio(d) for d in durations],
        motif_sequences=sequences, motif4=motif4, motif8=motif8,
        guitar=dict(attacks=guitar_attacks, bass_holds=bass_holds,
            simultaneous_order='SOURCE_LEAF_ORDER_NOT_PROVEN_STRUM_ORDER',
            assigned_attack_count=len(guitar_attacks)),
        effect_status='ACTUAL_EVENTS_OBSERVED_DECLARATION_EFFECT_NOT_INFERRED',
        grace='EXCLUDED_FROM_BODY_ATTACK_METRIC', human_musicality='NOT_COMPUTED',
        native_coverage='NOT_INFERRED_FROM_SOURCE_OBSERVATION')


def _multiset_distance(left, right):
    keys = set(left) | set(right)
    union = sum(max(left.get(k, 0), right.get(k, 0)) for k in keys)
    return None if not union else Fraction(sum(abs(left.get(k, 0) - right.get(k, 0)) for k in keys), union)


def compare_structure(left, right):
    """Cheap axis distances; no joint quality scalar or acceptance threshold."""
    require(left['algorithm'] == right['algorithm'] == STRUCTURE_OBSERVER, 'STRUCTURE_OBSERVER_VERSION')
    motif = []
    for key in ('motif4', 'motif8'):
        a, b = {}, {}
        # Voice index stays meaningful; rename/label changes do not.
        for target, value in ((a, left[key]), (b, right[key])):
            for vi, rows in enumerate(value):
                target.update({(vi, k): count for k, count in rows.items()})
        distance = _multiset_distance(a, b)
        motif.append(None if distance is None else _ratio(distance))
    numerator = denominator = Fraction()
    zero = [0, 0, [0, 1], [0, 1], 0, [0, 1]]
    for vi in range(max(len(left['quarter_bins']), len(right['quarter_bins']))):
        a = left['quarter_bins'][vi] if vi < len(left['quarter_bins']) else []
        b = right['quarter_bins'][vi] if vi < len(right['quarter_bins']) else []
        for bi in range(max(len(a), len(b))):
            aa, bb = a[bi] if bi < len(a) else zero, b[bi] if bi < len(b) else zero
            for x, y in zip(aa, bb):
                x = Fraction(*x) if isinstance(x, list) else Fraction(x)
                y = Fraction(*y) if isinstance(y, list) else Fraction(y)
                numerator += abs(x - y); denominator += max(x, y)
    return dict(exact_event_equal=left['exact_event_fingerprint'] == right['exact_event_fingerprint'],
        normalized_actual_equal=left['normalized_actual_fingerprint'] == right['normalized_actual_fingerprint'],
        declared_graph_equal=left['coarse_organization']['fingerprint'] == right['coarse_organization']['fingerprint'],
        graph_actual_effect='NOT_ESTABLISHED_BY_GRAPH_COMPARISON',
        motif4_multiset_distance=motif[0], motif8_multiset_distance=motif[1],
        activity_l1_over_componentwise_max=None if not denominator else _ratio(numerator / denominator))


def _bounded_edit(left, right, cap):
    if len(left) > cap or len(right) > cap:
        return {'status': 'NOT_COMPUTED_SEQUENCE_BOUND', 'left_tokens': len(left), 'right_tokens': len(right)}
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (a != b)))
        previous = current
    denominator = max(len(left), len(right))
    return {'status': 'COMPUTED', 'distance': _ratio(Fraction(previous[-1], denominator or 1)),
        'left_tokens': len(left), 'right_tokens': len(right)}


def summarize_structure_cohort(observations, *, nearest=3, alignment_cap=128):
    """All cheap pairs, then bounded alignment for the union of axis neighbors.

    Mapping keys are declared slot IDs and None means rejected/unavailable.
    No slot is silently removed from the pair denominator. Neighbors are ranked
    separately by graph, motif4 and activity, ties by slot ID. Detailed alignment
    uses whole position-free per-voice token sequences, not a local-match claim.
    """
    require(type(observations) is dict and 1 <= len(observations) <= 256
        and all(type(k) is str for k in observations)
        and type(nearest) is int and 1 <= nearest <= 3
        and type(alignment_cap) is int and 1 <= alignment_cap <= 256, 'STRUCTURE_COHORT_BOUND')
    keys = sorted(observations); available = [k for k in keys if observations[k] is not None]
    # Bound the all-pair loop independently of individual source limits. This
    # observer never turns an oversized cohort into a silently sampled one.
    work = 0
    for i, a in enumerate(available):
        for b in available[i + 1:]:
            aa, bb = observations[a]['quarter_bins'], observations[b]['quarter_bins']
            work += sum(max(len(aa[v]) if v < len(aa) else 0,
                len(bb[v]) if v < len(bb) else 0)
                for v in range(max(len(aa), len(bb)))) * 6
    require(work <= 16777216, 'STRUCTURE_PAIR_WORK_BOUND')
    pairs, lookup = [], {}
    for i, a in enumerate(available):
        for b in available[i + 1:]:
            row = dict(left=a, right=b, **compare_structure(observations[a], observations[b]))
            pairs.append(row); lookup[a, b] = row
    selected = set(); neighbors = {}
    axes = ('declared_graph_equal', 'motif4_multiset_distance', 'activity_l1_over_componentwise_max')
    for a in available:
        neighbors[a] = {}
        for axis in axes:
            ranked = []
            for b in available:
                if a == b: continue
                row = lookup[tuple(sorted((a, b)))]; value = row[axis]
                if value is None: continue
                distance = Fraction(not value) if axis == 'declared_graph_equal' else Fraction(*value)
                ranked.append((distance, b))
            chosen = [b for _, b in sorted(ranked)[:nearest]]
            neighbors[a][axis] = chosen
            selected.update(tuple(sorted((a, b))) for b in chosen)
    alignments = []; alignment_work = 0
    for a, b in sorted(selected):
        aa, bb = observations[a]['motif_sequences'], observations[b]['motif_sequences']
        voices = []
        for i in range(max(len(aa), len(bb))):
            left, right = aa[i] if i < len(aa) else [], bb[i] if i < len(bb) else []
            cost = len(left) * len(right)
            if len(left) <= alignment_cap and len(right) <= alignment_cap:
                if alignment_work + cost > 4194304:
                    voices.append(dict(status='NOT_COMPUTED_COHORT_ALIGNMENT_BOUND',
                        left_tokens=len(left), right_tokens=len(right)))
                    continue
                alignment_work += cost
            voices.append(_bounded_edit(left, right, alignment_cap))
        alignments.append(dict(left=a, right=b, voices=voices))
    total_pairs = len(keys) * (len(keys) - 1) // 2
    return dict(algorithm=STRUCTURE_OBSERVER, declared_slots=len(keys), observed_slots=len(available),
        unavailable_slots=[k for k in keys if observations[k] is None], declared_pairs=total_pairs,
        computed_pairs=len(pairs), unavailable_pairs=total_pairs - len(pairs), pairs=pairs,
        nearest_per_axis=neighbors, alignments=alignments,
        alignment_dynamic_cells=alignment_work, pair_activity_components=work,
        remaining_alignments='NOT_COMPUTED_NOT_SELECTED_BY_BOUNDED_NEIGHBORS',
        acceptance_thresholds='NOT_APPLIED_BY_OBSERVER', human_musicality='NOT_COMPUTED')
