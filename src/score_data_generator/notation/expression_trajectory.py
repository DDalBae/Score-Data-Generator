"""Addressed expression trajectories over an existing pre-event motif plan.

The portable reader reconstructs these choices from package-owned plan facts.
This owner never composes notes, reads producer state, or samples presentation.
"""
from fractions import Fraction

from .rule_sampling import choose, integer
from .phrase_expression import LEVELS, choose_touch, optional_mark, phrase_level


REPLY_TIMINGS = frozenset(('held_answer', 'handoff', 'overlap', 'delayed'))


def entry_subject(strategy, section, exchange, policy_id):
    """Derive the speaking placement from musical intent, never a saved mark."""
    from .selection_law import draw, laws_for
    from .expression_plan import RESOURCE_CONTEXT
    policy = strategy['selection']
    resource = policy_id == RESOURCE_CONTEXT
    role = 'response' if resource and exchange['timing_kind'] in REPLY_TIMINGS else 'call'
    if not resource or policy.get('development_scope') != 'independent':
        return role
    # An explicit opening handoff keeps its dynamic on the respondent.
    locked = section['start_measure'] == 1 and policy.get('phrase_interaction') not in (None, 'auto')
    domain = [role]
    if not locked:
        if role == 'response':
            domain.append('call')
        if exchange.get('return_placement_id'):
            domain.append('return')
    def cost(item):
        if item == 'return':
            return -4 if section['function'] == 'return' else 1
        return 5 * int(item != role)
    ident = section['section_id']
    seed = strategy['component_seed']
    law, = laws_for(policy['selection_mode'], seed, 'expression_subject', (ident,))
    return draw(law, [policy_id, seed, 'expression', 'subject', ident], domain,
                costs=list(map(cost, domain)))


def _landmarks(strategy, exchanges, attacks, policy_id):
    """Bind a selected call, answer or later reprise to its sounding slots."""
    result = {}
    for section in strategy['sections']:
        ident = section['section_id']
        exchange = exchanges[ident]
        chosen = entry_subject(strategy, section, exchange, policy_id)
        slots = attacks.get(exchange[chosen+'_placement_id'], ())
        if len(slots) < 2 or slots[0]['voice_id'] != slots[-1]['voice_id']:
            raise ValueError('EXPRESSION_CONTEXT_MOTIF_ATTACKS')
        result[ident] = (chosen, slots)
    return result


def _distributed_sections(strategy, landmarks, maximum, reply, *, key):
    """Spend a bounded phrase budget over the sounding timeline.

    Each selected section supplies a real gesture, not a mark on a nominal
    downbeat. Later entries keep their full vote even in a large ensemble.
    An explicitly requested exchange can still own the first gesture.
    """
    from .selection_law import draw, laws_for
    seed = strategy['component_seed']
    policy = strategy['selection']
    sections = strategy['sections']
    end = max(s['end_measure'] for s in sections)
    # At most four points and two spans per trajectory. Longer scores
    # need more landmarks, but the 16/8 resource contract is unchanged.
    limit = min(4, maximum + (end-1)//12, len(sections))
    by_zone = {}
    ordered = {}
    for section in sections:
        ident = section['section_id']
        _, slots = landmarks[ident]
        when = slots[0]['measure_index']
        by_zone.setdefault((when-1)*limit//end, []).append(ident)
        ordered[ident] = section
    first = min(sections, key=lambda s:s['start_measure'])
    locked = policy.get('phrase_interaction') not in (None, 'auto') and reply(first)
    used = set()
    chosen = []
    # First spend one vote per non-empty time window. The remaining
    # places are drawn without replacement from the unused sections.
    rounds = list(sorted(by_zone.items()))
    rounds.extend((limit+k, list(ordered)) for k in range(limit-len(rounds)))
    for zone, candidates in rounds:
        domain = tuple(i for i in candidates if i not in used)
        law, = laws_for(policy['selection_mode'], seed, 'expression_windows', (zone,))
        def pressure(ident):
            row = ordered[ident]
            actor = landmarks[ident][1][0]['voice_id']
            return (5*int(not reply(row)) + 4*int(actor in chosen)
                    + 2*int(row['function'] not in ('contrast','return','development')))
        selected = (first['section_id'] if locked and first['section_id'] in domain
                    else draw(law,[*key,'landmark',zone],domain,costs=list(map(pressure, domain))))
        used.add(selected)
        chosen.append(landmarks[selected][1][0]['voice_id'])
    return [s for s in sections if s['section_id'] in used]


def _placement_order(strategy, attacks, points, independent):
    """Balance technique opportunities in time before the point cap applies."""
    placements = strategy['placements']
    if not independent:
        yield from enumerate(placements)
        return
    from .selection_law import draw, laws_for
    voices = {v['voice_id']:v['part_id'] for v in strategy['topology']['voices']}
    length = max(s['end_measure'] for s in strategy['sections'])
    seed = strategy['component_seed']
    buckets = {}
    for index, p in enumerate(placements):
        slots = attacks.get(p['placement_id'])
        if slots:
            # Place the zone at the actual candidate anchor.
            bar = slots[-1]['measure_index']
            buckets.setdefault((bar-1)*4//length, []).append(index)
    while buckets and len(points)<16:
        seen = [r['anchor']['part_id'] for r in points]
        used = [r['anchor']['measure_index'] for r in points]
        zones = tuple(sorted(buckets))
        iteration = sum(len(a) for a in buckets.values())
        law, = laws_for(strategy['selection']['selection_mode'],seed,
                         'technique_time', (iteration,))
        key = [seed,'placement_time',iteration]
        zone = draw(law,key,zones,costs=[6*sum((b-1)*4//length==z for b in used)
                                         for z in zones])
        # Distinct parts get a vote independently of their number of
        # placements. No one highly subdivided voice gets extra weight.
        groups = {}
        for index in buckets[zone]:
            actor = voices[placements[index]['voice_id']]
            groups.setdefault(actor,[]).append(index)
        part = draw(law,[*key,'part'],tuple(groups),costs=[5*seen.count(p) for p in groups])
        index = draw(law,[*key,part,'episode'],groups[part])
        buckets[zone].remove(index)
        if not buckets[zone]:
            del buckets[zone]
        yield index,placements[index]


def _secondary_entries(strategy, density, points):
    """Plan additional part entries from real silences in the retained full score.

    A first sounding slot or an entry after a rest cannot be a tied carry.
    Resolve every anchor again against the leaf ownership of the actual part.
    """
    from .selection_law import laws_for
    from .instrument_resources import group
    topology = strategy['topology']
    voices = topology['voices']
    parts = {p['part_id']: p for p in topology['parts']}
    distributed = strategy['selection'].get('development_scope') == 'independent'
    if (len(parts)==1 and not distributed) or density=='sparse':
        return []
    seed = strategy['component_seed']
    marked = {r['anchor']['part_id'] for r in points if r['target'].startswith('dynamic:')}
    occupied = {(r['anchor']['part_id'],r['anchor']['measure_index']) for r in points
                if r['target'].startswith('dynamic:')}
    blocked = {r['voice_id'] for r in strategy.get('ensemble_rules', ())}
    windows = {(w['voice_id'], m): w for w in strategy['windows']
               for m in range(w['start_measure'], w['end_measure'] + 1)}
    by_voice = {}
    for slot in strategy['rhythm_slots']:
        by_voice.setdefault(slot['voice_id'], []).append(slot)
    candidates = []
    for voice in voices:
        vid, pid = voice['voice_id'], voice['part_id']
        if (pid in marked and not distributed or vid in blocked or group(parts[pid]['instrument_id']) == 'unpitched'
                or sum(v['part_id'] == pid and v['role'] == voice['role'] for v in voices) != 1):
            continue
        quiet = True
        for slot in sorted(by_voice.get(vid, ()), key=lambda s: (s['measure_index'], Fraction(**s['onset']))):
            entry, quiet = quiet and not slot['rest'], slot['rest']
            if not entry:
                continue
            bar = slot['measure_index']
            if (pid,bar) in occupied or pid in marked and bar==1:
                continue
            window = windows.get((vid, bar))
            if not window or window['activity'] == 'sustain':
                continue
            role = window['role']
            episode = (pid, vid, bar, slot['onset'])
            if not optional_mark(strategy, density, episode, 'entry', emphasis=4 * int(bar > 1)):
                continue
            center = 'mf' if role in ('lead', 'counterline') else 'mp'
            law, = laws_for(strategy['selection']['selection_mode'], seed, 'phrase_marks', (episode,))
            level = phrase_level(law, [seed, 'entry_level', episode], center)
            anchor = dict(part_id=pid, voice_role=voice['role'], measure_index=bar,
                          event_selector='pitched_at_onset', onset=slot['onset'])
            priority = (pid in marked, bar == 1, integer([seed, 'entry_order', episode], 2**63), vid, bar)
            candidates.append((priority, anchor, level))
    extra = []
    assigned = set()
    for _, anchor, level in sorted(candidates, key=lambda item: item[0]):
        if len(points) + len(extra) >= 16:
            break
        if anchor['part_id'] not in assigned:
            assigned.add(anchor['part_id'])
            extra.append(dict(id=f'part_reentry_{len(extra)}', anchor=anchor, target='dynamic:' + level))
    return extra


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
    from .expression_plan import CONTEXT_POLICIES, RESOURCE_CONTEXT, _context_occurrences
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
    phrase_entries = selection['policy_id'] == RESOURCE_CONTEXT
    if phrase_entries:
        # Legato belongs to the motif. A held dynamic can carry a slur and
        # an accented swell can remain detached. Do not emit a phantom wedge.
        candidates = [(p['id'], p['anchor'], None) for p in plan['points']
                      if p['id'].endswith('_entry') and p['target'].startswith('dynamic:')]
    else:
        candidates = [(h['id'], h['start'], h['end']) for h in plan['hairpins']
                      if h['target'].startswith('hairpin:')]
    for ident, a, b in candidates:
        owners = [v for v in voices if v['part_id'] == a['part_id'] and v['role'] == a['voice_role']]
        if len(owners) != 1:
            raise ValueError('EXPRESSION_PLAN_ROLE_NOT_UNIQUE')
        voice = owners[0]['voice_id']
        if phrase_entries:
            entry = next((s for s in strategy['rhythm_slots']
                          if s['voice_id'] == voice and position(s) == position(a)), None)
            if not entry or not entry.get('placement_id'):
                raise ValueError('EXPRESSION_CONTEXT_MOTIF_ENTRY')
            placement = entry['placement_id']
            if any(r['anchor'] == a and r['target'] == 'articulation:staccato' for r in plan['points']):
                continue
            if not optional_mark(strategy, selection['density'], (a['part_id'], placement), 'legato'):
                continue
            b = max((s for s in strategy['rhythm_slots'] if s['voice_id'] == voice
                     and s.get('placement_id') == placement and not s['rest']), key=position)
        rows = sorted((s for s in strategy['rhythm_slots'] if s['voice_id'] == voice
            and a['measure_index'] <= s['measure_index'] <= b['measure_index']), key=position)
        if 'onset' in a:
            rows = [s for s in rows if position(s) >= position(a)]
        if 'onset' in b:
            rows = [s for s in rows if position(s) <= position(b)]
        pitched = [s for s in rows if not s['rest']]
        if not pitched:
            raise ValueError('EXPRESSION_CONTEXT_MOTIF_ATTACKS')
        detached = {position(p['anchor']) for p in plan['points']
                    if p['target'] in ('articulation:staccato','articulation:staccatissimo')
                    and p['anchor']['part_id'] == a['part_id']
                    and p['anchor']['voice_role'] == a['voice_role']
                    and 'onset' in p['anchor']}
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
                and (owner, *position(slot)) not in carries and position(slot) not in detached)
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
            result[ident] = tuple(runs)
    return result


def _phrase_releases(strategy, count, *, ensemble=False):
    """Breathing space for one player, or a shared caesura for a pause mark.

    Automatic fermatas need an actual break (at least a sixteenth here)
    or the sounding end of the score. No implicit performance time is added.
    """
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
        owner = None if ensemble else voices[slot['voice_id']]
        by_part.setdefault(owner, []).append((start, start + Fraction(**slot['duration']),
            (slot['voice_id'], slot['measure_index'], onset)))
    releases = set()
    for intervals in by_part.values():
        end = Fraction(-1)
        ending = []
        for start, stop, slot_key in sorted(intervals):
            if start > end and (not ensemble or start-end >= Fraction(1,16)):
                releases.update(ending)
            if stop > end:
                end, ending = stop, [slot_key]
            elif stop == end:
                ending.append(slot_key)
        if end < starts[-1] or (ensemble and end == starts[-1]):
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


def touch_location(strategy, slots, pressure, law, address, closing):
    """Choose a fresh attack from the actual material, before the final arc."""
    from .selection_law import draw
    placement = next(p for p in strategy['placements'] if p['placement_id'] == slots[0]['placement_id'])
    material = next(m for m in strategy['materials'] if m['material_id'] == placement['material_id'])
    atoms = [material['atoms'][s['atom_index']] for s in slots]
    duration = [Fraction(**s['duration']) for s in slots]
    def separated(i):
        if i+1 == len(slots):
            return closing
        left, right = slots[i], slots[i+1]
        if right['measure_index'] != left['measure_index']:
            return Fraction(**right['onset']) > 0
        return Fraction(**left['onset'])+duration[i] < Fraction(**right['onset'])
    def cost(i):
        rank = atoms[i]['rank_offset']
        peak = (i > 0 and i+1 < len(atoms) and
                (rank-atoms[i-1]['rank_offset'])*(rank-atoms[i+1]['rank_offset']) > 0)
        released = duration[i] > duration[0] or separated(i)
        return -3*int(atoms[i]['emphasis']) - 4*peak - 5*int(released and pressure<0) - 3*int(
            i>0 and duration[i] < duration[i-1] and pressure>0)
    index = draw(law, [*address,'site'], range(len(slots)),
                 costs=[cost(i) for i in range(len(slots))])
    return slots[index], duration[index], separated(index)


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
        return resource_context and exchanges[section['section_id']]['timing_kind'] in REPLY_TIMINGS
    independent = resource_context and strategy['selection'].get('development_scope') == 'independent'
    attacks = {}
    for slot in strategy['rhythm_slots']:
        if not slot['rest'] and slot.get('placement_id'):
            attacks.setdefault(slot['placement_id'], []).append(slot)
    for group_slots in attacks.values():
        group_slots.sort(key=lambda r: (r['measure_index'], Fraction(**r['onset'])))
    if independent:
        landmarks = _landmarks(strategy, exchanges, attacks, selection['policy_id'])
        sections = _distributed_sections(strategy,landmarks,maximum,express_reply,key=prefix)
    else:
        sections = sorted(strategy['sections'], key=lambda s: (
            not (strategy['selection'].get('phrase_interaction') and s['start_measure'] == 1 and express_reply(s)),
            not express_reply(s), integer([*prefix, 'section', s['section_id']], 2**63), s['section_id']))[:maximum]
    points, spans = [], []
    # Choose a shared arc as well as individual directions. In the more
    # spacious reading a swell may be carried by the next statement, while
    # each exchange keeps one exact entry dynamic on its original player.
    spacious = (resource_context and not independent and selection['density']=='rich'
                and strategy['selection'].get('selection_mode')
                and choose([*prefix, 'dynamic_pacing'], (False, True), weights=(4,1)))
    for section in sorted(sections, key=lambda s: s['start_measure']):
        ident = section['section_id']
        interaction = exchanges[ident]
        if independent:
            role, slots = landmarks[ident]
            response_expression = role == 'response'
            voice = voices[slots[0]['voice_id']]
        else:
            response_expression = express_reply(section)
            placement_key = 'response_placement_id' if response_expression else 'call_placement_id'
            voice = voices[interaction['response_voice_id'] if response_expression else interaction['leader_voice_id']]
            slots = attacks.get(interaction[placement_key], ())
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
        levels = LEVELS if resource_context else ('p', 'mf', 'f')
        if trajectory == 'hold':
            first = (phrase_level(law, [*prefix, ident, 'held_dynamic'], 'mf' if pressure >= 0 else 'mp')
                     if independent else choose([*prefix, ident, 'held_dynamic'], levels))
            last = None
        else:
            pairs = (('pp','mp'),('p','f'),('mp','ff'),('mf','f')) if resource_context else (('p', 'mf'), ('p', 'f'), ('mf', 'f'))
            if independent:
                pairs = tuple((lo, hi) for j,lo in enumerate(levels) for hi in levels[j+1:])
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
        if independent and selection['density'] != 'sparse':
            mark_at, duration, separated = touch_location(strategy, slots, pressure, law,
                [*prefix,ident], closing)
            articulation = choose_touch(law, [*prefix,ident,'articulation'], duration, pressure,
                lifted=lifted and mark_at is slots[0], separated=separated,
                available=selection['technique_targets'])
            if articulation is not None:
                points.append(dict(id=ident+'_emphasis', target='articulation:'+articulation,
                                   anchor=anchor(mark_at,'first_pitched')))
        elif selection['density'] != 'sparse':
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
        pauses = (_phrase_releases(strategy, len(source['measures']), ensemble=True)
                  if independent and 'fermata:normal' in selection['technique_targets'] else set())
        paused = set()
        for index, placement in _placement_order(strategy, attacks, points, independent):
            if len(points) >= 16:
                break
            voice = voices[placement['voice_id']]
            slots = attacks.get(placement['placement_id'], ())
            if not slots: continue
            part = part_at(parts[voice['part_id']], slots[-1])
            family = group(part['instrument_id'])
            end = slots[-1]
            release_key = (voice['voice_id'],end['measure_index'],Fraction(**end['onset']))
            can_pause = (release_key in pauses and Fraction(**end['duration']) >= Fraction(1,8)
                         and end['measure_index'] not in paused)
            eligible = ['fermata:normal'] if not independent or can_pause else []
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
            # Keep the resting place and instrument technique available even
            # in an unornamented phrase. A trill requires time to speak.
            ornament_sites = [s for s in (slots if independent else [slot])
                               if Fraction(**s['duration']) >= Fraction(1,8)
                               and part_at(parts[voice['part_id']], s)['instrument_id'] == part['instrument_id']]
            if strategy['selection'].get('selection_mode'):
                episode = (voice['part_id'], placement['placement_id'])
                if (not ornament_sites
                        or not optional_mark(strategy, selection['density'], episode, 'ornament')):
                    eligible = [t for t in eligible if not t.startswith('ornament:')]
                if not eligible:
                    continue
            key = [*prefix,'resource_gesture',placement['placement_id']]
            if independent:
                # An ornament family is one possibility, independent of
                # the number of supported ornament shapes. Preserve the
                # pressure to *omit* a pause in the middle of a running line.
                family_codes = {None:[None]}
                for opt in eligible:
                    family_codes.setdefault(opt.split(':')[0],[]).append(opt)
                law, = laws_for(strategy['selection']['selection_mode'], strategy['component_seed'],
                                 'technique', (placement['placement_id'],))
                release = (voice['voice_id'],slot['measure_index'],Fraction(**slot['onset'])) in releases
                pressure = {None: 0, 'fermata': (1 if release else 2),
                            'ornament': 4 if selection['density']=='sparse' else 1,
                            'breath': -2, 'articulation': 0, 'tremolo_single': 0}
                kind = draw(law, key, tuple(family_codes),
                            costs=[pressure[opt] for opt in family_codes])
                target = draw(law, [*key,'variant'], family_codes[kind])
                if kind == 'ornament':
                    # Draw the family once, then pick among real articulated
                    # attacks. The last written leaf may be too short.
                    slot = draw(law, [*key, 'ornament_site'], ornament_sites,
                        costs=[0 if s is ornament_sites[-1] else 2 for s in ornament_sites])
            else:
                target = choose(key, (None,*eligible))
            if target is None: continue
            if target == 'tremolo_single:measured' and slot not in roll_slots:
                slot = choose([*prefix, 'roll_anchor', placement['placement_id']], roll_slots)
            a = dict(part_id=voice['part_id'], voice_role=voice['role'], measure_index=slot['measure_index'],
                event_selector='pitched_at_onset', onset=slot['onset'])
            key = gesture_key(a, target)
            if key in used: continue
            used.add(key)
            if target == 'fermata:normal':
                paused.add(slot['measure_index'])
            points.append(dict(id=f'resource_{index}',target=target,anchor=a))
            if len(points)>=16: break
        if strategy['selection'].get('selection_mode') and len(points) < 16:
            # Re-entry dynamics use the remaining room; they must not consume
            # a slot needed by the technique of the original placement.
            points.extend(_secondary_entries(strategy, selection['density'], points))
    actual = {r['target'] for r in points + spans}
    if not resource_context and not set(selection['technique_targets']) <= actual:
        raise ValueError('EXPRESSION_CONTEXT_TECHNIQUE_NO_ELIGIBLE_MOTIF')
    return normalize_plan(dict(policy_id=PART_POLICY, points=points, hairpins=spans),
        measure_count=len(source['measures']), contextual=True,resource_context=resource_context)
