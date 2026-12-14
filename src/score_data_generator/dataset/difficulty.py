"""Actual-source complexity and difficulty checks, without production imports.

Exact Fraction time and leaf ownership are read from the external source. A
profile label or a producer's old PASS receipt cannot substitute for this scan.
"""
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json

from .contract import require
from .music_density import measure_source_density, rational
from score_data_generator.notation.difficulty import selected, grade, BASES, DEPTHS
from score_data_generator.notation.variation_context import part_complexity


def _f(value):
    return Fraction(value['numerator'], value['denominator'])


def _hash(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def part_observations(source):
    """Actual per-part attacks, rests, relations and declared motion windows.

Tied continuations and nonmetrical grace are excluded from fresh attacks.
No repeat is excluded after inspecting the statistics; an intentional copied
bar is reported separately and is ineligible as a development obligation.
"""
    events = {e['event_id']: e for e in source['events']}
    staves = {s['staff_id']: s['part_id'] for s in source['staves']}
    tied = {r['note_ids'][1] for r in source['relations'] if r['kind'] == 'tie'}
    plan = source.get('score_variation', {})
    rows = []
    for part in source['parts']:
        pid = part['part_id']
        local = [e for e in events.values() if staves[e['semantic_staff_id']] == pid]
        vids = {e['voice_id'] for e in local}
        controls = [c for c in source.get('notation_controls', []) if c['voice_id'] in vids]
        relations = [r for r in source['relations'] if r['event_ids']
            and all(eid in events and staves[events[eid]['semantic_staff_id']] == pid for eid in r['event_ids'])]
        bars = []
        reentry = False; silent_before = False
        for measure in source['measures']:
            number = measure['number']
            es = sorted((e for e in local if e['measure_index'] == number), key=lambda e: (_f(e['onset']), e['event_id']))
            attacks = [e for e in es if any(n['note_id'] not in tied for n in e['notes'])]
            pitches = [n['sounding_midi'] for e in attacks for n in e['notes']
                if n['note_id'] not in tied and 'sounding_midi' in n]
            run = longest = 0; previous = None
            for p in pitches:
                run = run + 1 if p == previous else 1
                longest = max(longest, run); previous = p
            if silent_before and attacks:
                reentry = True
            silent_before = bool(es) and not any(e['notes'] for e in es)
            planned = [b for b in plan.get('bars', []) if b['voice_id'] in vids and b['measure_index'] == number]
            bars.append({'measure_index': number, 'fresh_attack_events': len(attacks),
                'fresh_note_leaves': sum(n['note_id'] not in tied for e in es for n in e['notes']),
                'rest_events': sum(not e['notes'] for e in es), 'whole_bar_silent': silent_before,
                'sounding_pitch_count': len(set(pitches)), 'longest_adjacent_equal_pitch': longest,
                'has_long_note': any(e['notes'] and _f(e['duration']) >= Fraction(1,4) for e in es),
                'rhythm': [[e['onset'], e['duration'], not bool(e['notes'])] for e in es],
                'declared_development': any(b.get('part_development', False) for b in planned),
                'declared_motion_window': any(b.get('motion_window', False) for b in planned)})
        rows.append({'part_id': pid, 'instrument_id': part.get('instrument_id'), 'bars': bars,
            'fresh_attack_events': sum(b['fresh_attack_events'] for b in bars),
            'tuplets': sum(r['kind'] == 'tuplet' for r in relations),
            'point_controls': sum(c['kind'] in ('dynamic', 'articulation') for c in controls),
            'span_controls': sum(c['kind'] == 'hairpin' for c in controls) + sum(r['kind'] == 'slur' for r in relations),
            'has_reentry_after_silent_bar': reentry,
            'rhythm_pattern_count': len({_hash(b['rhythm']) for b in bars})})
    return rows


def observe(source):
    """Measure metrical performed source; cue and grace references stay separate."""
    events, relations = source['events'], source['relations']
    voices = {v['voice_id']: v for v in source['voices']}
    tied = {r['note_ids'][1] for r in relations if r['kind'] == 'tie'}
    starts, duration = {}, Fraction()
    for measure in source['measures']:
        starts[measure['number']] = duration
        duration += _f(measure['duration'])
    boundaries = defaultdict(list)
    by_voice = defaultdict(list)
    by_bar = defaultdict(list)
    bases = Counter()
    for e in events:
        start = starts[e['measure_index']] + _f(e['onset'])
        end = start + _f(e['duration'])
        require(start < end, 'DIFFICULTY_EVENT_TIME')
        if e['notes']:
            boundaries[start].append((1, len(e['notes'])))
            boundaries[end].append((-1, len(e['notes'])))
        bases[e['notated_duration']['base']] += 1
        row = [e['onset'], e['duration'], e['kind'], len(e['notes']),
            sum(n['note_id'] not in tied for n in e['notes']), e['notated_duration']]
        by_bar[e['voice_id'], e['measure_index']].append(row)
        by_voice[e['voice_id']].append((start, end, e))
    active = peak = 0
    for point in sorted(boundaries):
        for change, count in sorted(boundaries[point]):
            active += change * count
            peak = max(peak, active)
    tuplets = {r['relation_id']: r for r in relations if r['kind'] == 'tuplet'}
    depths = []
    for r in tuplets.values():
        chain = {r['relation_id']}
        while r.get('parent_tuplet_id') is not None:
            require(r['parent_tuplet_id'] in tuplets and r['parent_tuplet_id'] not in chain,
                'DIFFICULTY_TUPLET_PARENT_CYCLE')
            r = tuplets[r['parent_tuplet_id']]
            chain.add(r['relation_id'])
        depths.append(len(chain))
    voice_rows = []
    for identity in voices:
        local = sorted(by_voice[identity])
        pitches = []
        leaps = []
        previous = None
        for _, _, e in local:
            values = sorted(n['sounding_midi'] for n in e['notes']
                if 'sounding_midi' in n and n['note_id'] not in tied)
            if not e['notes']:
                previous = None
            if values:
                pitches.extend(values)
                if previous is not None:
                    leaps.append(abs(values[0] - previous))
                previous = values[0]
        voice_rows.append({'voice_id': identity, 'role': voices[identity].get('role'),
            'hand': 'UNASSIGNED' if not source.get('piano_hand_plan') else 'SEE_EXPLICIT_NOTE_HAND_PLAN',
            'pitched_attacks': len(pitches), 'pitch_min': min(pitches) if pitches else None,
            'pitch_max': max(pitches) if pitches else None, 'max_attack_leap': max(leaps, default=0),
            'rhythm_activity_fingerprint': _hash([v for _, v in sorted(
                (bar, rows) for (voice, bar), rows in by_bar.items() if voice == identity)])})
    # Actual asynchronous attacks, not a declared number of parts/voices.
    attack_times = {v: {start for start, _, e in rows
        if any(n['note_id'] not in tied for n in e['notes'])} for v, rows in by_voice.items()}
    asynchronous = any(a != b for i, a in enumerate(attack_times.values())
        for b in list(attack_times.values())[i+1:])
    held_new = any(a < c < b for rows in by_voice.values() for a, b, e in rows if e['notes']
        for voice, times in attack_times.items() if voice != e['voice_id'] for c in times)
    textures = set()
    for rows in by_voice.values():
        if any(len(e['notes']) > 1 for _, _, e in rows):
            textures.add('simultaneous_chords')
        if any(len(e['notes']) == 1 and _f(e['duration']) <= Fraction(1, 8) for _, _, e in rows):
            textures.add('moving_single_notes')
        if any(e['notes'] and _f(e['duration']) >= Fraction(1, 2) for _, _, e in rows):
            textures.add('sustained_notes')
    from score_data_generator.notation.score_display import cross_staff_event_ids
    cross = len(cross_staff_event_ids(source))
    pitch_changes = any(len({n.get('sounding_midi') for _, _, e in rows for n in e['notes']
        if 'sounding_midi' in n}) >= 3 for rows in by_voice.values())
    kit = source['family'] == 'drumset'
    kit_offbeat = any(start.denominator >= 8 and e['notes'] for start, _, e in by_voice.get('voice_1_2', []))
    features = {'asynchronous_roles': asynchronous,
        'held_and_new_attacks': held_new, 'tuplet_structure': bool(tuplets),
        'display_routing': bool(cross), 'texture_contrast': len(textures) >= 2,
        'independent_kit_groove_fill': kit and asynchronous and kit_offbeat,
        'pitch_progression': pitch_changes}
    sections = []
    for section in source.get('score_variation', {}).get('sections', []):
        lo, hi = section['start_measure'], section['start_measure'] + section['measure_count']
        local = [e for e in events if lo <= e['measure_index'] < hi]
        section_time = sum((_f(m['duration']) for m in source['measures'] if lo <= m['number'] < hi), Fraction())
        fresh = sum(n['note_id'] not in tied for e in local for n in e['notes'])
        rate = Fraction(fresh, 1) / (4 * section_time)
        sections.append({'section_id': section['section_id'], 'fresh_attacks': fresh,
            'attacks_per_quarter': [rate.numerator, rate.denominator],
            'rests': sum(not e['notes'] for e in local)})
    density = measure_source_density(source)
    fresh_count = sum(n['note_id'] not in tied for e in events for n in e['notes'])
    pulse_off_attacks = sum(any(n['note_id'] not in tied for n in e['notes'])
        and (_f(e['onset']) / Fraction(1, 4)).denominator != 1 for e in events)
    result = {'schema_version': 'source-difficulty-observation-v1',
        'requested_difficulty': source.get('score_variation', {}).get('policy', {}).get('difficulty'),
        'event_count': len(events), 'note_leaves': sum(len(e['notes']) for e in events),
        'fresh_leaf_attacks': fresh_count,
        'fresh_leaf_attacks_per_quarter': rational(Fraction(fresh_count, 1) / (4 * duration)),
        'minimum_effective_duration': rational(min(_f(e['duration']) for e in events)),
        'off_quarter_attack_events': pulse_off_attacks,
        'tied_continuation_leaves': len(tied),
        'grace_leaves_nonmetrical': sum(len(g['notes']) for g in source.get('grace_groups', [])),
        'cue_performed_attacks': 0, 'rest_events': sum(not e['notes'] for e in events),
        'max_notated_base': max(bases, default=0), 'notated_base_counts': dict(sorted(bases.items())),
        'notated_dot_counts': dict(sorted(Counter(e['notated_duration']['dots'] for e in events).items())),
        'max_chord_cardinality': max((len(e['notes']) for e in events), default=0),
        'max_active_notes': peak, 'max_active_voices': density['max_simultaneously_active_voices'],
        'metrical_duration': density['metrical_duration'], 'max_tuplet_depth': max(depths, default=0),
        'duration_by_active_voice_count': density['duration_by_active_voice_count'],
        'local_tuplet_ratio_counts': density['complete_tuplet_ratio_counts'],
        'tuplet_count': len(tuplets), 'cross_staff_events': cross,
        'actual_textures': sorted(textures), 'feature_families': features,
        'feature_family_count': sum(features.values()), 'voices': voice_rows,
        'section_activity': sections,
        'rhythm_activity_texture_fingerprint': _hash([list(by_bar.values()), sorted(textures)]),
        'native_geometry': 'NOT_COMPUTED', 'human_playability': 'NOT_COMPUTED'}
    if part_complexity(source.get('score_variation')):
        result['parts'] = part_observations(source)
    return result


def validate(source):
    selection = source.get('score_variation', {}).get('policy')
    from score_data_generator.notation.rule_sampling import selected as sampled
    if sampled(selection):
        from score_data_generator.notation.capability_routing import resolve, validate_skeleton, policy_for
        route = resolve({'policy_id': policy_for(selection['sampling']['logical_family']), 'logical_family': selection['sampling']['logical_family']})
        first = source['state_timeline'][0]
        validate_skeleton(route, grade=selection['difficulty'], measures=len(source['measures']), rule_selection=selection,
            meter=(first['meter_count'], first['meter_unit']))
        result = observe(source)
        result['parts'] = part_observations(source)
        result['profile'] = selection['policy_id']
        result['family'] = route.logical_family
        result['difficulty_claim'] = 'PLANNED_RULE_LIMITS_AND_ACTUAL_OBSERVATIONS_NOT_HUMAN_GRADE'
        # A real phrasing relation is independent of density and polyphony.
        # A pair of point symbols alone does not earn this family.
        result['feature_families']['expressive_phrasing'] = bool(
            any(c['kind'] == 'hairpin' for c in source.get('notation_controls', []))
            and any(r['kind'] == 'slur' for r in source['relations']))
        result['feature_family_count'] = sum(result['feature_families'].values())
        unpitched = source['family'] == 'drumset'
        solo = len(source['voices']) == 1
        result['inapplicable_complexity_axes'] = (
            ['pitch_progression'] if unpitched else ['independent_kit_groove_fill']) + (
            ['asynchronous_roles', 'held_and_new_attacks'] if solo else [])
        result['applicable_complexity_axis_count'] = (len(result['feature_families'])
            - len(result['inapplicable_complexity_axes']))
        g = int(selection['difficulty'][1])
        require(result['max_notated_base'] <= (8,16,16,32,32)[int(selection['difficulty'][1])-1],
            'RULE_DIFFICULTY_WRITTEN_BASE_LIMIT')
        require(result['max_tuplet_depth'] <= 1, 'RULE_DIFFICULTY_TUPLET_DEPTH')
        if g >= 4:
            require(result['feature_family_count'] >= (2 if g == 4 else 3),
                'RULE_DIFFICULTY_REQUIRED_NON_DENSITY_FAMILIES')
            require(len({tuple(row['attacks_per_quarter']) for row in result['section_activity']}) >= 2,
                'RULE_DIFFICULTY_REQUIRED_ACTIVITY_CONTRAST')
        return result
    if not selected(selection):
        return None
    g = grade(selection)
    result = observe(source)
    kind = source['score_variation']['kind']
    require(result['max_notated_base'] <= BASES[g-1], 'DIFFICULTY_WRITTEN_BASE_LIMIT')
    require(result['max_tuplet_depth'] <= DEPTHS[g-1], 'DIFFICULTY_TUPLET_DEPTH_LIMIT')
    if g <= 2:
        require(result['max_chord_cardinality'] <= 3, 'DIFFICULTY_CHORD_LIMIT')
    if g == 1:
        require(not result['cross_staff_events'] and not result['grace_leaves_nonmetrical'],
            'DIFFICULTY_LOW_DISPLAY_OR_GRACE')
    if g == 2:
        require(result['off_quarter_attack_events'] or result['tied_continuation_leaves'],
            'DIFFICULTY_REQUIRED_OFF_PULSE_OR_TIE')
    if g >= 3 and kind in ('grouped', 'wind'):
        require(result['tuplet_count'] > 0, 'DIFFICULTY_REQUIRED_ACTUAL_TUPLET')
    if g >= 4:
        require(result['feature_family_count'] >= (2 if g == 4 else 3),
            'DIFFICULTY_REQUIRED_NON_DENSITY_FAMILIES')
        require(len({tuple(row['attacks_per_quarter']) for row in result['section_activity']}) >= 2,
            'DIFFICULTY_REQUIRED_ACTIVITY_CONTRAST')
    if part_complexity(selection) and kind == 'wind' and g >= 4:
        for part in result['parts']:
            bars = part['bars']
            development = [b for b in bars if b['declared_development']]
            require(len(development) >= 2 and development[-1]['measure_index'] - development[0]['measure_index'] > 1
                and all(b['fresh_attack_events'] >= 4 for b in development)
                and part['rhythm_pattern_count'] >= 2, 'DIFFICULTY_PART_DEVELOPMENT')
            require(any(b['has_long_note'] for b in bars) and part['has_reentry_after_silent_bar'],
                'DIFFICULTY_PART_RELEASE_REENTRY')
            require(part['point_controls'] >= 2 and part['span_controls'] >= 1,
                'DIFFICULTY_PART_EXPRESSION')
            if part['instrument_id'] in ('flute', 'clarinet_bb'):
                require(part['tuplets'] > 0, 'DIFFICULTY_PART_WIND_TUPLET')
            if part['instrument_id'] == 'cello':
                motion = [b for b in bars if b['declared_motion_window']]
                require(len(motion) >= 2 and all(b['sounding_pitch_count'] >= 3
                    and b['longest_adjacent_equal_pitch'] <= 3 for b in motion), 'DIFFICULTY_PART_BASS_MOTION')
        if g == 5 and source.get('view_projection') is None:
            require(result['max_tuplet_depth'] == 2 and result['notated_base_counts'].get(32, 0) > 0,
                'DIFFICULTY_D5_DISTRIBUTED_WIND_TECHNIQUES')
    return result
