"""Addressed expression trajectories over an existing pre-event motif plan.

The portable reader reconstructs these choices from package-owned plan facts.
This owner never composes notes, reads producer state, or samples presentation.
"""
from fractions import Fraction

from .rule_sampling import choose, integer


def required_targets(source, original_targets):
    """Project an admitted vocabulary to its deterministic pre-event obligations.

    Never infer requirements from the controls actually present: deleting a
    selected control must still fail source and final-geometry validation.
    """
    from .expression_plan import CONTEXT_POLICY_V2, RESOURCE_CONTEXT, context_targets
    selection = (source.get('musical_notation') or {}).get('expression_plan', {})
    if selection.get('policy_id') not in (CONTEXT_POLICY_V2, RESOURCE_CONTEXT):
        return sorted(original_targets)
    from .attachment_plan import selected as combined
    if combined(source.get('musical_notation')):
        vocabulary = set(context_targets(selection['density'], selection['technique_targets'],
            policy=selection['policy_id']))
        explicit = {row['target'] for row in source['musical_notation']['occurrence_plan']['occurrences']}
        actual = set()
        if 'events' in source:
            from .expression_plan import resolve_plan, context_slurs
            actual = {row['target'] for row in resolve_plan(source, selection)}
            if context_slurs(source, selection):
                actual.add('relation:slur')
        # Required explicit targets survive even when they overlap the admitted
        # automatic vocabulary. Automatic conflicts bind only after realization.
        return sorted((set(original_targets) - vocabulary) | explicit | actual)
    plan = occurrences(source, selection)
    selected = {r['target'] for r in plan['points'] + plan['hairpins']}
    if slur_intents(source, selection, occurrence_plan=plan):
        selected.add('relation:slur')
    vocabulary = set(context_targets(selection['density'], selection['technique_targets'],
        policy=selection['policy_id']))
    return sorted((set(original_targets) - vocabulary) | selected)


def slur_intents(source, selection, *, occurrence_plan=None):
    """Select legato windows from planned rhythm, before source events exist.

    A trajectory is not itself a slur: rests, material changes and planned
    breath releases separate its attack runs. Sustain-only windows cannot
    promise two fresh attacks. Actual attachment checks those obligations
    against notes/ties and display staff; this function never reads controls
    or relations that happen to have survived in a produced source.
    """
    from .expression_plan import CONTEXT_POLICIES, _context_occurrences
    from .ensemble_context import continuation_owner
    if selection.get('policy_id') not in CONTEXT_POLICIES or selection['density'] == 'sparse':
        return {}
    plan = occurrence_plan if occurrence_plan is not None else _context_occurrences(source, selection)
    strategy = source['composition_strategy']
    voices = strategy['topology']['voices']
    q = lambda value: Fraction(**value)
    position = lambda row: (row['measure_index'], q(row['onset']))
    rules = {(r['voice_id'], r['measure_index']): (r['mode'], r['source_voice_id'])
        for r in strategy.get('ensemble_rules', ())}
    carries = {(r['voice_id'], r['measure_index'], Fraction(0))
        for r in strategy.get('boundaries', ()) if r['kind'] == 'prepared_seventh_resolution'}
    sections = {m: s['section_id'] for s in strategy['sections']
        for m in range(s['start_measure'], s['end_measure'] + 1)}
    # Rhythm has already been compiled by the metric owner. Use its declared
    # meter timeline only for exact adjacency across a local bar boundary.
    changes = {r['measure_index']: tuple(r['meter'])
        for r in (strategy.get('meter_timeline') or {}).get('changes', ())}
    meter = (strategy['meter_count'], strategy['meter_unit'])
    durations = {}
    for bar in range(1, len(source['measures']) + 1):
        meter = changes.get(bar, meter)
        durations[bar] = Fraction(*meter)
    result = {}
    for span in plan['hairpins']:
        if not span['target'].startswith('hairpin:'):
            continue
        a, b = span['start'], span['end']
        owners = [v for v in voices if v['part_id'] == a['part_id'] and v['role'] == a['voice_role']]
        if len(owners) != 1:
            raise ValueError('EXPRESSION_PLAN_ROLE_NOT_UNIQUE')
        voice = owners[0]['voice_id']
        rows = sorted((s for s in strategy['rhythm_slots'] if s['voice_id'] == voice
            and a['measure_index'] <= s['measure_index'] <= b['measure_index']), key=position)
        if 'onset' in a:
            rows = [s for s in rows if position(s) >= position(a)]
        if 'onset' in b:
            rows = [s for s in rows if position(s) <= position(b)]
        pitched = [s for s in rows if not s['rest']]
        if not pitched:
            raise ValueError('EXPRESSION_CONTEXT_MOTIF_ATTACKS')
        releases = set()
        for point in plan['points']:
            anchor = point['anchor']
            if (point['target'].startswith(('breath:', 'caesura:'))
                    and anchor['part_id'] == a['part_id'] and anchor['voice_role'] == a['voice_role']):
                local = [s for s in pitched if s['measure_index'] == anchor['measure_index']]
                if 'onset' in anchor:
                    local = [s for s in local if position(s) == position(anchor)]
                if local:
                    releases.add(position(local[0 if anchor['event_selector'] == 'first_pitched' else -1]))
        runs, run, previous, context = [], [], None, None
        for slot in rows:
            owner = continuation_owner(rules, voice, slot['measure_index'], slot['measure_index'])
            windows = [w for w in strategy['windows'] if w['voice_id'] == owner
                and w['start_measure'] <= slot['measure_index'] <= w['end_measure']]
            if owner is not None and len(windows) != 1:
                raise ValueError('EXPRESSION_PHRASING_WINDOW_OWNER')
            fresh = (not slot['rest'] and owner is not None and windows[0]['activity'] != 'sustain'
                and (owner, *position(slot)) not in carries)
            key = (sections[slot['measure_index']], slot.get('placement_id'), owner)
            contiguous = previous is None or (
                previous['measure_index'] == slot['measure_index']
                and q(previous['onset']) + q(previous['duration']) == q(slot['onset'])) or (
                previous['measure_index'] + 1 == slot['measure_index'] and q(slot['onset']) == 0
                and q(previous['onset']) + q(previous['duration']) == durations[previous['measure_index']])
            if not fresh or not contiguous or context != key:
                if len(run) >= 2:
                    runs.append((position(run[0]), position(run[-1])))
                run = []
            if fresh:
                run.append(slot)
            previous, context = slot, key
            if position(slot) in releases:
                if len(run) >= 2:
                    runs.append((position(run[0]), position(run[-1])))
                run, previous, context = [], None, None
        if len(run) >= 2:
            runs.append((position(run[0]), position(run[-1])))
        if runs:
            result[span['id']] = tuple(runs)
    return result


def _phrase_releases(strategy, count):
    """Identify releases followed by real silence across every voice of the player."""
    voices = {v['voice_id']: v['part_id'] for v in strategy['topology']['voices']}
    changes = {r['measure_index']: tuple(r['meter'])
        for r in (strategy.get('meter_timeline') or {}).get('changes', ())}
    meter = (strategy['meter_count'], strategy['meter_unit'])
    starts = [Fraction(0)]
    for bar in range(1, count + 1):
        meter = changes.get(bar, meter)
        starts.append(starts[-1] + Fraction(*meter))
    by_part = {}
    for slot in strategy['rhythm_slots']:
        if slot['rest']:
            continue
        onset = Fraction(**slot['onset'])
        start = starts[slot['measure_index'] - 1] + onset
        owner = voices[slot['voice_id']]
        by_part.setdefault(owner, []).append((start, start + Fraction(**slot['duration']),
            (slot['voice_id'], slot['measure_index'], onset)))
    releases = set()
    for intervals in by_part.values():
        end = Fraction(-1)
        ending = []
        for start, stop, slot_key in sorted(intervals):
            if start > end:
                releases.update(ending)
            if stop > end:
                end, ending = stop, [slot_key]
            elif stop == end:
                ending.append(slot_key)
        if end < starts[-1]:
            releases.update(ending)
    return releases


def _mallet_roll_anchors(strategy):
    """Pre-event motif attacks eligible for the bounded measured roll.

    Keep the same vocabulary in planning and replay. The portable reader checks
    the actual notes, groups and tie endpoints independently after allocation.
    """
    ties = set()
    for boundary in strategy.get('boundaries') or ():
        if boundary['kind'] == 'prepared_seventh_resolution':
            voice = boundary['voice_id']
            ties.add((voice, boundary['preparation_measure'], Fraction(**boundary['preparation_onset'])))
            ties.add((voice, boundary['measure_index'], Fraction()))
    independent = {(row['voice_id'], bar)
        for row in strategy['windows'] if row['activity'] != 'sustain'
        for bar in range(row['start_measure'], row['end_measure'] + 1)}
    independent.difference_update((rule['voice_id'], rule['measure_index'])
        for rule in strategy.get('ensemble_rules') or () if rule['mode'] in ('inactive', 'unison'))
    return {(s['voice_id'], s['measure_index'], Fraction(**s['onset'])) for s in strategy['rhythm_slots']
        if (s['voice_id'], s['measure_index']) in independent and not s['rest']
        and not s.get('tuplet_group') and Fraction(**s['duration']) >= Fraction(1, 4)} - ties


def _phrase_pressure(strategy, slots, arrival, closing):
    """Signed change in texture and pace across a real reserved gesture.

    Compare sounding players rather than counting duration fragments. A held
    instrument still contributes to the texture; its tied subdivisions never
    imply acceleration. The motif itself has fresh, pre-reserved attacks.
    """
    owner = {v['voice_id']: v['part_id'] for v in strategy['topology']['voices']}

    def accompaniment(at):
        position = Fraction(**at['onset'])
        active = set()
        for row in strategy['rhythm_slots']:
            if (row['rest'] or row['measure_index'] != at['measure_index']
                    or owner[row['voice_id']] == owner[at['voice_id']]):
                continue
            begin = Fraction(**row['onset'])
            if begin <= position < begin + Fraction(**row['duration']):
                active.add(owner[row['voice_id']])
        return len(active)

    opening, ending = slots[0], slots[-1]
    first_duration = Fraction(**opening['duration'])
    last_duration = Fraction(**ending['duration'])
    texture = accompaniment(ending) - accompaniment(opening)
    return (max(-2, min(2, texture)) + int(last_duration < first_duration)
            - int(last_duration > first_duration)
            + 2*int(arrival == 'open_tension') - int(arrival == 'common_tone')
            - 2*int(closing and arrival != 'open_tension'))


def occurrences(source, selection):
    from .expression_plan import PART_POLICY, normalize_plan, _technique_capabilities, RESOURCE_CONTEXT
    strategy = source.get('composition_strategy', {})
    if strategy.get('selection', {}).get('policy_id') not in ('instrumental-section-strategy-v1',):
        raise ValueError('EXPRESSION_CONTEXT_STRATEGY_REQUIRED')
    prefix = [selection['policy_id'], strategy['component_seed'], 'expression']
    resource_context = selection['policy_id'] == RESOURCE_CONTEXT
    if resource_context:
        from .instrument_resources import selected
        if not selected(strategy['selection']) or not strategy.get('instrument_resources'):
            raise ValueError('EXPRESSION_RESOURCE_PLAN_REQUIRED')
    voices = {v['voice_id']: v for v in strategy['topology']['voices']}
    parts = {p['part_id']: p for p in strategy['topology']['parts']}
    def part_at(part, slot):
        if not source.get('ensemble_context'):
            return part
        from .ensemble_context import effective_instrument
        active = effective_instrument(source['ensemble_context']['selection'], part['part_id'],
            slot['measure_index'], Fraction(**slot['onset']))
        return {**part, 'instrument_id': active['instrument_id']}
    maximum = {'sparse': 1, 'normal': 2, 'rich': 3}[selection['density']]
    exchanges = {r['section_id']: r for r in strategy['interactions']}
    releases = _phrase_releases(strategy, len(source['measures'])) if resource_context else set()
    def express_reply(section):
        return resource_context and exchanges[section['section_id']]['timing_kind'] in (
            'held_answer', 'handoff', 'overlap', 'delayed')
    sections = sorted(strategy['sections'], key=lambda s: (
        not (strategy['selection'].get('phrase_interaction') and s['start_measure'] == 1 and express_reply(s)),
        not express_reply(s), integer([*prefix, 'section', s['section_id']], 2**63), s['section_id']))[:maximum]
    points, spans = [], []
    # Choose a shared arc as well as individual directions. In the more
    # spacious reading a swell may be carried by the next statement, while
    # each exchange keeps one exact entry dynamic on its original player.
    independent = resource_context and strategy['selection'].get('development_scope') == 'independent'
    spacious = (resource_context and not independent and selection['density']=='rich'
                and strategy['selection'].get('selection_mode')
                and choose([*prefix, 'dynamic_pacing'], (False, True), weights=(4,1)))
    for section in sorted(sections, key=lambda s: s['start_measure']):
        ident = section['section_id']
        interaction = exchanges[ident]
        response_expression = express_reply(section)
        placement_key = 'response_placement_id' if response_expression else 'call_placement_id'
        voice = voices[interaction['response_voice_id'] if response_expression else interaction['leader_voice_id']]
        slots = [s for s in strategy['rhythm_slots']
            if s.get('placement_id') == interaction[placement_key] and not s['rest']]
        if len(slots) < 2:
            raise ValueError('EXPRESSION_CONTEXT_MOTIF_ATTACKS')
        def anchor(slot, selector):
            if resource_context:
                return dict(part_id=voice['part_id'], voice_role=voice['role'],
                    measure_index=slot['measure_index'], event_selector='pitched_at_onset', onset=slot['onset'])
            return dict(part_id=voice['part_id'], voice_role=voice['role'],
                measure_index=slot['measure_index'], event_selector=selector)
        a, b = anchor(slots[0], 'first_pitched'), anchor(slots[-1], 'last_pitched')
        purpose = section['function']
        arrival = interaction.get('arrival_function') if response_expression else None
        trajectories = (('crescendo', 'contrast', 'hold') if arrival == 'open_tension'
            else ('release', 'hold', 'contrast') if arrival == 'common_tone'
            else ('release', 'release', 'hold', 'contrast') if purpose == 'return'
            else ('contrast', 'contrast', 'crescendo', 'release') if purpose == 'contrast'
            else ('crescendo', 'crescendo', 'hold', 'contrast'))
        shape = None
        lifted = False
        pressure = 0
        if resource_context and strategy['selection'].get('selection_mode'):
            # These are actual timed attacks, including displaced entries,
            # rather than the nominal end of the section or printed page.
            closing = (voice['voice_id'], slots[-1]['measure_index'],
                       Fraction(**slots[-1]['onset'])) in releases
            lifted = Fraction(**slots[0]['onset']) > 0
            opening_duration = Fraction(**slots[0]['duration'])
            broadens = Fraction(**slots[-1]['duration']) > opening_duration
            shape = ('release' if closing and arrival != 'open_tension'
                     else 'crescendo' if arrival == 'open_tension'
                     else 'release' if broadens else 'contrast' if lifted else 'hold')
            if independent:
                pressure = _phrase_pressure(strategy, slots, arrival, closing)
                if pressure:
                    shape = 'crescendo' if pressure > 0 else 'release'
            # Harmonic tension can also arrive quietly, and an echo can
            # swell. Keep the actual gesture as a preference in rich music.
            palette = ('crescendo','release','hold','contrast') if selection['density']=='rich' else ()
            trajectories = tuple(dict.fromkeys((*trajectories, shape, *palette)))
        if independent:
            from .selection_law import draw, laws_for
            law, = laws_for(strategy['selection']['selection_mode'], strategy['component_seed'],
                'phrase_expression', (ident,))

        def select(address, values, costs):
            if independent:
                return draw(law, address, values, costs=costs)
            return choose(address, values, costs=costs)

        trajectory = select([*prefix, ident, purpose, 'trajectory'], trajectories,
            [(3 + 3*abs(pressure)) * int(t != shape) for t in trajectories] if shape else None)
        if spacious:
            trajectory = 'hold'
        levels = ('pp','p','mp','mf','f','ff') if resource_context else ('p', 'mf', 'f')
        if trajectory == 'hold':
            first = choose([*prefix, ident, 'held_dynamic'], levels)
            last = None
        else:
            pairs = (('pp','mp'),('p','f'),('mp','ff'),('mf','f')) if resource_context else (('p', 'mf'), ('p', 'f'), ('mf', 'f'))
            first, last = select([*prefix, ident, 'dynamic_pair'], pairs,
                [3*abs(levels.index(b) - levels.index(a) - 1 - abs(pressure))
                 for a, b in pairs] if independent else None)
            if trajectory == 'release' or (trajectory == 'contrast'
                    and integer([*prefix, ident, 'contrast_direction'], 2)):
                first, last = last, first
        points.append(dict(id=ident+'_entry', target='dynamic:'+first, anchor=a))
        if last is not None:
            points.append(dict(id=ident+'_arrival', target='dynamic:'+last, anchor=b))
        if trajectory in ('crescendo', 'release'):
            spans.append(dict(id=ident+'_tension', target='hairpin:'+('cres' if trajectory=='crescendo' else 'dim'), start=a, end=b))
        if selection['density'] != 'sparse':
            duration = Fraction(**slots[0]['duration'])
            domain = (None, 'tenuto', 'accent') + (('staccato',) if duration <= Fraction(1, 4) else ())
            emphasis = ('accent' if shape == 'crescendo' or (shape and lifted)
                        else 'tenuto' if shape == 'release'
                        else 'staccato' if duration <= Fraction(1,8) else None)
            articulation = select([*prefix, ident, 'articulation'], domain,
                [3 * int(t != emphasis) for t in domain] if shape else None)
            if articulation is not None:
                points.append(dict(id=ident+'_emphasis', target='articulation:'+articulation, anchor=a))
        part = part_at(parts[voice['part_id']], slots[-1])
        first_part = part_at(parts[voice['part_id']], slots[0])
        if ('pedal:span' in selection['technique_targets']
                and first_part['instrument_id'] == part['instrument_id'] == 'piano'):
            spans.append(dict(id=ident+'_pedal', target='pedal:span', start=a, end=b))
        if ('breath:comma' in selection['technique_targets']
                and (not resource_context or (voice['voice_id'], slots[-1]['measure_index'],
                    Fraction(**slots[-1]['onset'])) in releases)
                and 'breath' in _technique_capabilities(part, role=voice['role'])):
            points.append(dict(id=ident+'_release', target='breath:comma', anchor=b))
    if resource_context:
        # Opportunities belong to actual pre-event motif placements, including
        # responding parts. They do not depend on whichever controls survived.
        from .instrument_resources import group
        from .instrument_techniques import BOW_DIRECTION_INSTRUMENTS, shared_state_request, planned_state_at
        state_rows = (shared_state_request(strategy) or {}).get('states', [])
        def gesture_key(anchor, target):
            return (anchor['part_id'], anchor['voice_role'], anchor['measure_index'],
                Fraction(**anchor['onset']), target.split(':')[0])
        used = {gesture_key(r['anchor'], r['target']) for r in points}
        roll_anchors = (_mallet_roll_anchors(strategy)
            if 'tremolo_single:measured' in selection['technique_targets'] else set())
        for index, placement in enumerate(strategy['placements']):
            voice = voices[placement['voice_id']]
            slots = [s for s in strategy['rhythm_slots'] if s.get('placement_id') == placement['placement_id'] and not s['rest']]
            if not slots: continue
            part = part_at(parts[voice['part_id']], slots[-1])
            family = group(part['instrument_id'])
            eligible = ['fermata:normal']
            if family in ('wind','bowed','fretted','keyboard','vocal'): eligible += ['ornament:trill','ornament:mordent','ornament:turn']
            if part['instrument_id'] in BOW_DIRECTION_INSTRUMENTS and planned_state_at(
                    state_rows, voice['part_id'], 'bowing_mode', slots[-1]['measure_index']) == 'arco':
                eligible += ['articulation:upbow','articulation:downbow']
            slot = slots[-1]
            if (family in ('wind', 'vocal') and (voice['voice_id'], slot['measure_index'],
                    Fraction(**slot['onset'])) in releases and
                    'breath' in _technique_capabilities(part, role=voice['role'])):
                eligible.append('breath:comma')
            roll_slots = [s for s in slots if (voice['voice_id'], s['measure_index'], Fraction(**s['onset'])) in roll_anchors
                and group(part_at(parts[voice['part_id']], s)['instrument_id']) == 'struck_pitched']
            if roll_slots:
                eligible.append('tremolo_single:measured')
            eligible = [t for t in eligible if t in selection['technique_targets']]
            if not eligible: continue
            target = choose([*prefix,'resource_gesture',placement['placement_id']], (None,*eligible))
            if target is None: continue
            if target == 'tremolo_single:measured' and slot not in roll_slots:
                slot = choose([*prefix, 'roll_anchor', placement['placement_id']], roll_slots)
            a = dict(part_id=voice['part_id'], voice_role=voice['role'], measure_index=slot['measure_index'],
                event_selector='pitched_at_onset', onset=slot['onset'])
            key = gesture_key(a, target)
            if key in used: continue
            used.add(key)
            points.append(dict(id=f'resource_{index}',target=target,anchor=a))
            if len(points)>=16: break
    actual = {r['target'] for r in points + spans}
    if not resource_context and not set(selection['technique_targets']) <= actual:
        raise ValueError('EXPRESSION_CONTEXT_TECHNIQUE_NO_ELIGIBLE_MOTIF')
    return normalize_plan(dict(policy_id=PART_POLICY, points=points, hairpins=spans),
        measure_count=len(source['measures']), contextual=True,resource_context=resource_context)
