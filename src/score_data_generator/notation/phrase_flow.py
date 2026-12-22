"""Coordinate instrumental entries on the harmonic clock, before Cell allocation."""
from collections import defaultdict
from fractions import Fraction

from .binary_rhythm import split_binary
from .rule_sampling import address
from .selection_law import draw, laws_for, mode_for


def sustained(plan, voice, number):
    if not plan or 'development' not in plan:
        return False
    return any(b['voice_id'] == voice and b['measure_index'] == number
               and tuple(b.get('development', {}).get('entry_plan', ())) == ('sustain',)
               for b in plan['bars'])


def entry_packet(entries, group, span):
    """One sustained note, or a measured rest and a fresh answering attack."""
    if entries[0] == 'sustain':
        values = split_binary(span)
        if group or len(entries) != 1 or len(values) != 1:
            raise ValueError('PHRASE_SUSTAIN_PARTITION')
        return values, (), False
    mode = entries[group]
    if mode in ('material','cover'):
        return None
    delay = {'wait_eighth': Fraction(1, 8), 'wait_sixteenth': Fraction(1, 16)}[mode]
    if span not in (Fraction(1, 4), Fraction(3, 8)) or delay >= span:
        raise ValueError('PHRASE_RESPONSE_METRIC_SPLIT')
    rest, note = split_binary(delay), split_binary(span-delay)
    if len(note) != 1:
        raise ValueError('PHRASE_RESPONSE_SPLIT')
    return rest + note, (0,), False


def bind_entries(plan, voices):
    from .advanced_tonality import held_measure
    from .music_development import evolving, single_group_duties
    from .tonal_grammar import metric_groups
    if not evolving(plan):
        return
    policy = plan['policy']
    family = policy['sampling']['logical_family']
    if family not in ('wind_string_trio','string_quartet','grouped_piano'):
        return
    mode, seed = mode_for(policy), policy['root_seed']
    theory = plan['theory']
    groups = metric_groups(plan['meter'])
    roles = dict(voices)
    bars = defaultdict(dict)
    for row in plan['bars']:
        bars[row['measure_index']][row['voice_id']] = row
    intents = {s['section_id']:s for s in plan['development']['sections']}
    harmonies = defaultdict(list)
    for h in theory['intervals']:
        harmonies[h['measure_index']].append(h)
    locked = {c[k] for c in theory['cadences'] for k in ('from_harmony','to_harmony')}
    locked.update(h['advanced']['target_harmony'] for h in theory['intervals'] if h.get('advanced'))
    blocked = {d['measure_index'] for d in plan['development'].get('interactions',())}
    blocked.update(m for t in theory.get('suspensions',()) for m in (t['from_measure'],t['from_measure']+1))
    previous = None
    duties = single_group_duties(theory) if family == 'string_quartet' else {}
    for m, rows in sorted(bars.items()):
        hs = harmonies[m]
        # A quartet may expose just one inner instrument while the other
        # rests. If both outer voices double the root, one fresh inner note
        # cannot supply the two missing defining degrees. Reserve the same
        # capacity as in a trio, before rhythmic allocation.
        supports = [v for v,b in rows.items() if roles[v]=='support'
                    and b['activity']!='silence' and not held_measure(theory,v,m)]
        if len(supports)==1 and m in duties and m not in blocked:
            d = rows[supports[0]]['development']
            d['entry_plan'] = ['cover' if j in duties[m] else 'material' for j in range(len(groups))]
        if m in blocked or any(h.get('advanced') or h['harmony_ref'] in locked or
                               h['production'].startswith('modulation_') for h in hs):
            previous = None
            continue
        moving = [v for v,row in rows.items() if roles[v] in ('melody','support')
                  and row['activity'] != 'silence' and not held_measure(theory,v,m)]
        if not moving:
            continue
        lead = intents[rows[moving[0]]['section_id']]['lead_voice']
        phrase = rows[moving[0]]['development']['phrase_id']
        law, = laws_for(mode, seed, 'interlocking_entries', (phrase,))
        # Only a single unchanged chord can carry a full-bar inner part.
        # Keep another moving part for the actual horizontal figure.
        if len(hs) == 1 and len(moving) > 1 and not hs[0]['seventh']:
            options = [v for v in moving if roles[v] == 'support' and v != lead and
                       (rows[v].get('phrase_role') == 'held_inner' or rows[v]['activity'] == 'release')]
            if options:
                hold = draw(law, address(policy,'activity','inner_hold',phrase,m),
                            [None,*options], costs=[5,*[0 for _ in options]])
                if hold is not None:
                    rows[hold]['development']['entry_plan'] = ['sustain']
                    moving.remove(hold)
        # A new harmonic slot reserves its head. In between slots, a
        # continuing line can leave room for a different player's entrance.
        edges = {Fraction(*h['onset']) for h in hs}
        at = Fraction()
        for g, span in enumerate(groups):
            if at not in edges and at:
                opts = [v for v in moving if v != previous] or moving
                costs = [3 if v == lead else 0 for v in opts]
                answering = draw(law, address(policy,'activity','answer_lane',phrase,m,g),
                                 [None,*opts], costs=[4,*costs])
                if answering:
                    choices = ('wait_eighth', 'wait_sixteenth') if (
                        span == Fraction(1,4) and int(policy['difficulty'][1]) >= 2) else ('wait_eighth',)
                    d = rows[answering]['development']
                    entries = d.setdefault('entry_plan', ['material']*len(groups))
                    entries[g] = draw(law,address(policy,'rhythm','answer_delay',d['phrase_id'],m,g),choices)
                previous = answering
            at += span
