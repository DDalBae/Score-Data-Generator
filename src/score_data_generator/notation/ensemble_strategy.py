"""Player resources and released time reserved before material/event allocation.

The existing ensemble context owns the selection. These derived rules are part
of the common material plan, not a second instrument or activity authority.
"""
from dataclasses import replace
from fractions import Fraction

from .ensemble_context import normalize, player_for, subgroup_state, effective_instrument


def voice_mode(selected, voices, voice, measure):
    player = player_for(selected, voice.part_id)
    members = [v for v in voices if v.part_id == voice.part_id]
    if player['subgroups']:
        state = subgroup_state(selected, player['player_id'], measure)
        group = player['subgroups'][members.index(voice)]
        if group not in state['active_subgroups']:
            return 'inactive', None
        if state['mode'] in ('unis', 'tutti') and voice != members[0]:
            return 'unison', members[0].voice_id
    for row in selected['unison_windows']:
        if row['follower_part_id'] == voice.part_id and row['start_measure'] <= measure <= row['end_measure']:
            return 'unison', next(v.voice_id for v in voices if v.part_id == row['leader_part_id'])
    return 'independent', None


def register_domains(selected, voices, parts, domains=None):
    """Intersect actual instance resources and declared unison obligations.

    This is a pre-selection legal domain, never a post-event clamp. A change
    can use the common tessitura of its actual instruments without treating the
    initial written transposition as permanent.
    """
    if selected is None:
        return domains
    normalize(selected)
    result = dict(domains or {})
    for voice in voices:
        part = next(p for p in parts if p.part_id == voice.part_id)
        domain = set(result.get(voice.voice_id, range(part.declared_range.sounding_min, part.declared_range.sounding_max + 1)))
        player = player_for(selected, voice.part_id)
        for change in player['changes']:
            profile = effective_instrument(selected, voice.part_id, change['measure_index'], Fraction(*change['onset']))
            domain &= set(range(profile['sounding_range'][0], profile['sounding_range'][1] + 1))
        result[voice.voice_id] = domain
    # Every unison edge is an equality constraint over the same sounding notes.
    edges = set()
    for voice in voices:
        for measure in range(1, 129):
            mode, leader = voice_mode(selected, voices, voice, measure)
            if mode == 'unison': edges.add((leader, voice.voice_id))
    for _ in range(len(voices)):
        changed = False
        for left, right in sorted(edges):
            common = result[left] & result[right]
            if not common: raise ValueError('ENSEMBLE_STRATEGY_EMPTY_UNISON_RESOURCE')
            if result[left] != common or result[right] != common: changed = True
            result[left] = result[right] = common
        if not changed: break
    return {k: tuple(sorted(v)) for k, v in result.items()}


def compile_rules(selected, voices, metric):
    if selected is None:
        return None
    from score_data_generator.contracts.composition_strategy import StrategyEnsembleRule
    normalize(selected, measure_count=len(metric))
    prefix = [Fraction(0)]
    for bar in metric: prefix.append(prefix[-1] + bar.duration)
    rest = {(v.voice_id, m.measure_index): [] for v in voices for m in metric}
    for voice in voices:
        player = player_for(selected, voice.part_id)
        for change in player['changes'][1:]:
            end = prefix[change['measure_index'] - 1] + Fraction(*change['onset'])
            begin = end - Fraction(1, 4)
            if begin < 0: raise ValueError('ENSEMBLE_STRATEGY_CHANGE_RELEASE_CAPACITY')
            for bar in metric:
                a, b = max(begin, bar.absolute_start), min(end, bar.absolute_start + bar.duration)
                if a < b: rest[(voice.voice_id, bar.measure_index)].append((a - bar.absolute_start, b - bar.absolute_start))
    rules = []
    for bar in metric:
        for voice in voices:
            mode, leader = voice_mode(selected, voices, voice, bar.measure_index)
            spans = ((Fraction(0), bar.duration),) if mode == 'inactive' else tuple(rest[voice.voice_id, bar.measure_index])
            rules.append(StrategyEnsembleRule(voice.voice_id, bar.measure_index, mode, leader, spans))
    # A unison is one musical instruction with two original owners. Release
    # obligations therefore constrain both owners before rhythm is sampled.
    by = {(r.voice_id, r.measure_index): i for i, r in enumerate(rules)}
    for _ in range(len(voices)):
        for i, rule in enumerate(rules):
            if rule.mode != 'unison': continue
            j = by[rule.source_voice_id, rule.measure_index]
            leader = rules[j]
            if leader.mode == 'inactive': raise ValueError('ENSEMBLE_STRATEGY_INACTIVE_UNISON_LEADER')
            spans = tuple(sorted(set(rule.rest_intervals + leader.rest_intervals)))
            rules[i] = replace(rule, rest_intervals=spans)
            rules[j] = replace(leader, rest_intervals=spans)
    return tuple(rules)


def rule_at(plan, voice, measure):
    return next((r for r in plan.ensemble_rules or () if r.voice_id == voice and r.measure_index == measure), None)


def independent(plan, voice, measure):
    row = rule_at(plan, voice, measure)
    return row is None or row.mode == 'independent'


def available(plan, voice, measure, onset, duration):
    row = rule_at(plan, voice, measure)
    return row is None or row.mode == 'independent' and not any(onset < b and a < onset + duration for a, b in row.rest_intervals)


def reserve_rests(plan, metric, slots):
    from score_data_generator.contracts.composition_strategy import StrategyRhythmSlot
    from .strategy_materials import _partition
    result = list(slots)
    for rule in plan.ensemble_rules or ():
        if rule.mode == 'unison': continue
        merged = []
        for a, b in rule.rest_intervals:
            if merged and a <= merged[-1][1]: merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else: merged.append((a, b))
        for a, b in merged:
            if any(s.voice_id == rule.voice_id and s.measure_index == rule.measure_index and s.onset < b and a < s.onset + s.duration for s in result):
                raise ValueError('ENSEMBLE_STRATEGY_OBLIGATION_REST_CONFLICT')
            lengths = (b - a,) if a == 0 and b == metric[rule.measure_index - 1].duration else _partition(plan.component_seed, ('instrument_release', rule.voice_id, rule.measure_index), b - a, 16, 'spare')
            for length in lengths:
                result.append(StrategyRhythmSlot(rule.voice_id, rule.measure_index, a, length, True))
                a += length
    return result


def bind_unison_slots(plan):
    """Reference the leader's planned rhythm; pitches are selected only once."""
    slots = list(plan.rhythm_slots)
    by = {(s.voice_id, s.measure_index): [] for s in slots}
    for slot in slots: by[slot.voice_id, slot.measure_index].append(slot)
    for rule in plan.ensemble_rules or ():
        if rule.mode != 'unison': continue
        originals = by.get((rule.source_voice_id, rule.measure_index), [])
        if not originals: raise ValueError('ENSEMBLE_STRATEGY_UNISON_RHYTHM_ABSENT')
        if any(s.placement_id for s in by.get((rule.voice_id, rule.measure_index), [])):
            raise ValueError('ENSEMBLE_STRATEGY_UNISON_MATERIAL_AUTHORITY')
        copied = [replace(s, voice_id=rule.voice_id, placement_id=None, atom_index=None,
            required_pitch_class=None, required_sounding_pitch=None,
            source_voice_id=rule.source_voice_id,
            tuplet_group=(s.tuplet_group + '_' + rule.voice_id) if s.tuplet_group else None) for s in originals]
        slots = [s for s in slots if (s.voice_id, s.measure_index) != (rule.voice_id, rule.measure_index)] + copied
        by[rule.voice_id, rule.measure_index] = copied
    order = {v.voice_id: i for i, v in enumerate(plan.topology.voices)}
    return replace(plan, rhythm_slots=tuple(sorted(slots, key=lambda s: (order[s.voice_id], s.measure_index, s.onset))))
