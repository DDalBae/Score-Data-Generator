"""Finite technique meanings; ordinary expression text has no implicit state."""
from types import MappingProxyType

POLICY = "instrument-techniques-v1"
BOWED_STRINGS = frozenset({"violin", "viola", "cello"})
# A directional bow stroke needs no double-stop, harmonic or string-division model.
BOW_DIRECTION_INSTRUMENTS = BOWED_STRINGS | {"double_bass"}
MUTED_BRASS = frozenset({"trumpet_bb", "horn_f"})
STATE_TEXT = MappingProxyType({("bowing_mode", "pizzicato"): "pizz.",
    ("bowing_mode", "arco"): "arco", ("mute_state", "muted"): "con sord.",
    ("mute_state", "open"): "open"})
DEFAULTS = MappingProxyType({"bowing_mode": "arco", "mute_state": "open"})

SHARED_STATE_POLICY = "capability-phrase-technique-states-v1"


def planned_shared_states(selection, seed, sections, parts):
    """Choose state intervals from immutable sections before creating notes.

    A state change is a musical selection, not a renamed glyph. In particular
    the material planner uses pizzicato intervals as rearticulation resources.
    Every selected interval ends at the next real section boundary.
    """
    if selection.get('technique_state_plan') is None:
        return []
    from .instrument_resources import selected
    from .rule_sampling import choose
    if not selected(selection) or selection['technique_state_plan'] != SHARED_STATE_POLICY:
        raise ValueError('SHARED_TECHNIQUE_STATE_SELECTION')
    if len(sections) < 2:
        raise ValueError('SHARED_TECHNIQUE_STATE_SECTION_BOUNDARY')
    rows = []
    for part in parts:
        name = part['instrument_id']
        axis = ('bowing_mode' if name in BOWED_STRINGS else
            'mute_state' if name in MUTED_BRASS else None)
        if axis is None:
            continue
        index = choose([SHARED_STATE_POLICY, seed, part['part_id'], 'section'], tuple(range(len(sections)-1)))
        for bar, value in ((sections[index]['start_measure'], 'pizzicato' if axis == 'bowing_mode' else 'muted'),
                           (sections[index+1]['start_measure'], DEFAULTS[axis])):
            rows.append(dict(part_id=part['part_id'], measure_index=bar, onset=[0, 1], axis=axis, value=value))
    if not rows:
        raise ValueError('SHARED_TECHNIQUE_STATE_NO_ELIGIBLE_RESOURCE')
    if len(rows) > 12:
        raise ValueError('SHARED_TECHNIQUE_STATE_FINITE_BOUND')
    return sorted(rows, key=lambda r:(r['part_id'],r['axis'],r['measure_index']))


def shared_state_request(plan):
    if plan.get('selection', {}).get('technique_state_plan') is None:
        return None
    return dict(policy_id=POLICY, states=planned_shared_states(plan['selection'], plan['component_seed'],
        plan['sections'], plan['topology']['parts']), bowings=[])


def phrase_bowing(plan, parts):
    """Choose a single player and an audible pizzicato episode before attack allocation.

    Draw a player, then one eligible (entry, return) in that player. Only the returning attack receives
    a bow direction. Do not split a prepared suspension, held pedal or a reserved
    long tone, even when the pitch would be reachable on either side.
    """
    from .rule_sampling import address, choose
    from .selection_law import draw, laws_for, mode_for

    policy = plan['policy']
    mode = mode_for(policy) or 'context_weighted'
    law, = laws_for(mode, policy['root_seed'], 'bowing', ('episode',))
    starts = {s['start_measure'] for s in plan['sections']}
    lead = {s['section_id']: s['lead_voice'] for s in plan.get('development', {}).get('sections', ())}
    theory = plan.get('theory') or {}
    reserved = {(x['voice_id'], x['from_measure']+k) for x in theory.get('suspensions', ())
                for k in (0, 1)}
    reserved.update((x['voice_id'], x['start_measure']+k)
                    for x in theory.get('pedals', ()) for k in range(3))
    players = {}
    for index, part in enumerate(parts, 1):
        if part['instrument_id'] not in BOWED_STRINGS:
            continue
        voice = f'voice_{index}_1'
        bars = {b['measure_index']:b for b in plan['bars'] if b['voice_id']==voice}
        held = {m for m, b in bars.items() if (voice, m) in reserved
                or 'sustain' in b.get('development', {}).get('entry_plan', ())}
        active = {m for m, b in bars.items() if b['activity'] != 'silence'} - held
        options, costs = [], []
        for entry in sorted(active):
            for end in range(entry+1, min(plan['measure_count'], entry+4)+1):
                if end in held:
                    break
                if end not in active:
                    continue
                start, returned = bars[entry], bars[end]
                options.append((entry, end))
                costs.append(3*(entry not in starts) + 4*(end not in starts)
                             + 3*(start['activity'] not in ('dense', 'response'))
                             + 2*(lead.get(returned['section_id']) != voice))
        if options:
            players[part['part_id']] = options, costs
    if not players:
        raise ValueError('NO_FEASIBLE_DOMAIN:automatic_bowing_planned_attack')
    owner = choose(address(policy, 'expression', 'technique', 'string_part'), tuple(players))
    options, costs = players[owner]
    begin, end = draw(law, address(policy, 'expression', 'technique', 'bow_episode', owner),
                      options, costs=costs)
    direction = choose(address(policy,'expression','technique','bow'), ('up', 'down'))
    return dict(policy_id=POLICY_V2,
                states=[dict(part_id=owner, measure_index=m, axis='bowing_mode', value=value)
                        for m,value in ((begin,'pizzicato'), (end,'arco'))],
                bowings=[dict(part_id=owner, measure_index=end, direction=direction)])


def planned_state_at(rows, part, axis, measure):
    matches = [r for r in rows if r['part_id'] == part and r['axis'] == axis and r['measure_index'] <= measure]
    return max(matches, key=lambda r:r['measure_index'])['value'] if matches else DEFAULTS[axis]


POLICY_V2 = "instrument-techniques-v2"
STATE_TEXT_V2 = MappingProxyType({**STATE_TEXT,
    ("contact_point", "ponticello"): "sul pont.", ("contact_point", "tasto"): "sul tasto",
    ("contact_point", "ordinario"): "ord.", ("bow_material", "wood"): "col legno",
    ("bow_material", "hair"): "arco", ("string_division", "non_divisi"): "non div.",
    ("string_division", "ordinary"): "ord.", ("flutter", "on"): "flz.", ("flutter", "off"): "ord."})
DEFAULTS = MappingProxyType({**DEFAULTS, "contact_point":"ordinario", "bow_material":"hair",
    "string_division":"ordinary", "flutter":"off"})


def state_text(policy):
    return STATE_TEXT_V2 if policy == POLICY_V2 else STATE_TEXT


def eligible_technique_axis(instrument, axis):
    if axis in {"contact_point", "bow_material", "string_division"}:
        return instrument in BOWED_STRINGS
    if axis == "mute_state" and instrument in BOWED_STRINGS:
        return True
    if axis == "flutter":
        return instrument in {"flute", "clarinet_bb", "trumpet_bb", "horn_f"}
    return eligible(instrument, axis)


def eligible(instrument, axis):
    return instrument in (BOWED_STRINGS if axis == "bowing_mode" else MUTED_BRASS if axis == "mute_state" else ())


def validate_combined_states(rows):
    """Apply simultaneous axis changes together, then check the active state."""
    from fractions import Fraction
    groups = {}
    for row in rows:
        onset = row['onset']
        time = Fraction(**onset) if isinstance(onset, dict) else Fraction(*onset)
        groups.setdefault((row['part_id'], row['measure_index'], time), {})[row['axis']] = row['value']
    active = {}
    for (part, _, _), changes in sorted(groups.items()):
        state = active.setdefault(part, dict(DEFAULTS))
        state.update(changes)
        if state['bow_material'] == 'wood' and state['bowing_mode'] == 'pizzicato':
            raise ValueError('TECHNIQUE_COL_LEGNO_DURING_PIZZICATO')
