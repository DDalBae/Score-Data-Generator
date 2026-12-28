"""Coordinate instrumental entries on the harmonic clock, before Cell allocation."""
from collections import defaultdict
from fractions import Fraction

from .binary_rhythm import split_binary
from .rule_sampling import address
from .selection_law import draw, laws_for, mode_for

PAIR_ENTRIES = ('wait_pair_short_long', 'wait_pair_long_short', 'wait_pair')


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
    if mode == 'span_head':
        hold = split_binary(span)
        if len(hold) != 1:
            raise ValueError('CONNECTED_PULSE_CANNOT_BE_WRITTEN')
        return hold, (), False
    if mode == 'span_tail':
        raise ValueError('CONNECTED_PULSE_DOUBLE_ATTACK')
    if mode in ('material','cover'):
        return None
    if mode in PAIR_ENTRIES:
        # All three gestures leave two distinct slots for missing degrees.
        # The unequal gestures enter earlier and reverse the stress contour.
        if span not in (Fraction(1, 4), Fraction(3, 8)):
            raise ValueError('PHRASE_RESPONSE_METRIC_SPLIT')
        if mode == 'wait_pair':
            wait = Fraction(1, 8)
            first = (span - wait) / 2
        else:
            wait = Fraction(1, 16)
            first = (span - 2*wait) / 2
            if mode == 'wait_pair_long_short':
                first += wait
        values = split_binary(wait) + split_binary(first) + split_binary(span - wait - first)
        if len(values) != 3:
            raise ValueError('PHRASE_RESPONSE_METRIC_SPLIT')
        return values, (0,), False
    delay = {'wait_eighth': Fraction(1, 8), 'wait_sixteenth': Fraction(1, 16)}[mode]
    if span not in (Fraction(1, 4), Fraction(3, 8)) or delay >= span:
        raise ValueError('PHRASE_RESPONSE_METRIC_SPLIT')
    rest, note = split_binary(delay), split_binary(span-delay)
    if len(note) != 1:
        raise ValueError('PHRASE_RESPONSE_SPLIT')
    return rest + note, (0,), False


def _piano_coordination(plan, roles, bars, harmonies, blocked):
    """Choose a finite phrase of complementary carrier clocks.

    A bass hold keeps its real root, harmony boundary and exact duration.
    The off-centre arpeggio carries the weak eighth across a beat. Both
    are decisions before cell allocation, never edits to completed notes.
    """
    from .path_sampling import sample_paths
    from .advanced_tonality import held_measure
    from .tonal_grammar import metric_groups
    policy = plan['policy']
    opts = policy['sampling']['variety']
    if (opts['accompaniment'] != 'auto' or opts.get('repetition_windows') or
            plan['theory']['style'] == 'strict-four-part-v1'):
        return
    chord = next(v for v, role in roles.items() if role == 'broken_chord')
    bass = next(v for v, role in roles.items() if role == 'bass')
    melody = next(v for v, role in roles.items() if role == 'melody')
    last = None
    guards = {h['advanced']['target_harmony'] for values in harmonies.values()
              for h in values if h.get('advanced')}
    groups = metric_groups(plan['meter'])
    for phrase in plan['development']['phrases']:
        if phrase['voice_id'] != chord:
            continue
        measures = range(phrase['start_measure'], phrase['end_measure']+1)
        name = phrase['phrase_id']
        law, = laws_for(mode_for(plan), policy['root_seed'], 'texture_phrase', (name,))
        domains = []
        for m in measures:
            rows, hs = bars[m], harmonies[m]
            safe = (m not in blocked and len(hs) == 1 and not hs[0]['seventh']
                    and not hs[0].get('advanced') and hs[0]['harmony_ref'] not in guards
                    and not hs[0]['production'].startswith('modulation_')
                    and not any(held_measure(plan['theory'], v, m) for v in (bass,chord)))
            choices = ['pulse']
            # Only interior pulses move. An arrival still has its original
            # first attack. Never consume a protected bass or borrowed voice.
            if (safe and rows[bass]['bass_pattern']=='chord_member'
                    and rows[bass]['phrase_role'] != 'lead'
                    and rows[chord]['texture'] != 'sustained_chords'):
                choices.append('pedal')
            if (safe and rows[chord]['texture']=='voiced_arpeggio'
                    and tuple(plan['meter']) in ((3,4),(4,4))):
                choices.append('syncopate')
            domains.append(choices)
        def edge(previous, choice, j):
            m = measures[j]
            low, high, line = bars[m][bass], bars[m][chord], bars[m][melody]
            full = high['texture']=='voiced_arpeggio'
            calm = low['activity'] in ('release','sparse')
            cost = 5*int(choice == previous and choice != 'pulse')
            if choice == 'pulse' and full:
                cost += 7 if line['activity'] != 'silence' else 1
            elif choice == 'pedal':
                cost += 0 if calm else 7
            elif choice == 'syncopate':
                cost += 3 if calm else 0
            return choice, cost
        result = sample_paths(tuple(tuple(d) for d in domains), last, edge,
            law=law, address=address(policy,'rhythm',chord,name,'joint_pulse'))
        path = tuple(domains[j][choice] for j,choice in enumerate(result.path))
        for m, choice in zip(measures, path, strict=True):
            if choice == 'pedal':
                bars[m][bass]['bass_pattern'] = 'held'
            elif choice == 'syncopate':
                index = draw(law, address(policy,'rhythm',chord,name,m,'carry'),
                             tuple(range(1,len(groups))))
                entries = ['material'] * len(groups)
                entries[index] = 'carry_eighth'
                bars[m][chord]['development']['entry_plan'] = entries
        last = path[-1]


def _assign_articulation(plan):
    """Reserve the name held_inner for an actual, continuous obligation."""
    from .advanced_tonality import held_measure
    for row in plan['bars']:
        if row.get('phrase_role') != 'held_inner':
            continue
        d = row['development']
        if d.get('entry_plan') == ['sustain'] or held_measure(
                plan['theory'], row['voice_id'], row['measure_index']):
            continue
        row['phrase_role'] = 'resting' if row['activity']=='silence' else 'sparse_line'
        d['rhythm_relation'] = 'independent'


def _answer_at_change(plan, rows, lanes, lead, phrase, m, group, span, law, prior):
    """Let the leader and bass state a triad before a single answering voice.

    The harmony owner checks coverage across the *interval*. The supporting
    or upper lane still has two real attacks for missing degrees even if
    the other voices double the root. Keep the structural downbeat.
    """
    policy = plan['policy']
    if span == Fraction(1, 4) and policy['difficulty'] == 'D1':
        return None
    choices = [v for v in lanes if v != lead
               and rows[v]['development'].get('entry_plan') != ['sustain']]
    if not choices:
        return None
    # A new harmony may state its opening together. Otherwise prefer a
    # staggered answer, alternating available players across changes.
    voice = draw(law, address(policy, 'activity', 'change_response', phrase, m, group),
                 [None, *choices], costs=[10, *(5 * int(v == prior) for v in choices)])
    if voice:
        count = int(Fraction(*plan['meter']) / span)
        entries = rows[voice]['development'].setdefault('entry_plan', ['material'] * count)
        # Keep the D1 eighth-note ceiling and the actual lead's metric onset.
        entries[group] = ('wait_pair' if policy['difficulty']=='D1' else draw(
            law, address(policy,'rhythm','response_length',phrase,m,group,voice), PAIR_ENTRIES,
            costs=[2*int(rows[voice]['activity']=='sparse'),1,0]))
    return voice


def _cover_short_group(rows, supports, hs, duties, groups):
    """Count available degree choices, not chairs in the section.

    When the outer voices double the root, a background lane may double
    it too. Give the moving part two positions for the missing tones of
    a short triad. A seventh or an altered harmony also needs this room.
    """
    from .tonal_grammar import mobile_support
    mobile = [v for v in supports if mobile_support(rows[v])]
    candidates = mobile or supports
    voice = min(candidates, key=lambda v: (
        rows[v]['phrase_role'] != 'lead', rows[v]['activity'] == 'sparse', v))
    positions = {sum(groups[:j], Fraction()): j for j in duties}
    for h in hs:
        j = positions.get(Fraction(*h['onset']))
        if j is None or len(mobile) >= 2 and not (h.get('advanced') or h.get('seventh')):
            continue
        d = rows[voice]['development']
        entries = d.setdefault('entry_plan', ['material'] * len(groups))
        entries[j] = 'cover'


def _defer_counterline(plan, rows, lead, moving, roles, m, phrase, law, groups):
    """An interior leader can speak before the upper part at a plain change."""
    top = next((v for v in moving if roles[v]=='melody'),None)
    if not top or top==lead or rows[top]['phrase_role']=='lead':
        return
    if m == 1 and (roles[lead]=='broken_chord' or rows[top]['activity']=='dense'):
        return
    if lead not in rows or rows[lead]['activity']=='silence':
        return
    if roles[lead]=='broken_chord' and rows[lead]['texture']=='offbeat_chords':
        return
    policy = plan['policy']
    if policy['sampling']['variety'].get('repetition_windows'):
        return
    d = rows[top]['development']
    if d.get('entry_plan') or rows[top]['activity']=='silence':
        return
    options = ['material','wait_eighth']
    if groups[0]==Fraction(1,4) and int(policy['difficulty'][1])>=2:
        options.append('wait_sixteenth')
    entry = draw(law,address(policy,'rhythm','counterline',phrase,m,top),
                 options,costs=[9,*([0]*(len(options)-1))])
    if entry!='material':
        d['entry_plan'] = [entry,*(['material']*(len(groups)-1))]


def _open_for_reply(row, reserved, voice):
    entries = row['development'].get('entry_plan', ())
    if voice in reserved or entries and entries[0] == 'cover':
        return True
    reserved.add(voice)
    return False


def opening_before_goal(theory, intervals, span):
    """Can a support answer in pulse one without displacing a required edge?"""
    from .tonal_grammar import CADENTIAL_MOTIONS
    if len(intervals) != 2:
        return False
    a, b = intervals
    ref = a['harmony_ref']
    if (a['measure_index'] != b['measure_index'] or Fraction(*a['onset'])
            or Fraction(*a['duration']) != Fraction(*b['onset'])
            or Fraction(*b['onset']) < span or Fraction(*b['onset']) % span
            or a['production'] not in ('cadential', 'prolongation', 'functional_transition')
            or b['production'] != 'cadential' or a['seventh']
            or a.get('advanced') or b.get('advanced')):
        return False
    if any(h.get('advanced') and h['advanced']['target_harmony'] == ref
           for h in theory['intervals']):
        return False
    if any(c['to_harmony'] == ref for c in theory['cadences']):
        return False
    return any(c.get('kind') in CADENTIAL_MOTIONS and c['from_harmony'] == ref
               and c['to_harmony'] == b['harmony_ref'] for c in theory['cadences'])


def bind_entries(plan, voices):
    from .advanced_tonality import held_measure
    from .music_development import interlocking, single_group_duties
    from .tonal_grammar import metric_groups
    if not interlocking(plan):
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
    arrivals = {c['to_harmony'] for c in theory['cadences']}
    departures = {c['from_harmony'] for c in theory['cadences']}
    cadential = arrivals | departures
    resolutions = {h['advanced']['target_harmony'] for h in theory['intervals'] if h.get('advanced')}
    locked = cadential | resolutions
    plain_departures = departures - arrivals - resolutions
    blocked = {d['measure_index'] for d in plan['development'].get('interactions',())}
    blocked.update(m for t in theory.get('suspensions',()) for m in (t['from_measure'],t['from_measure']+1))
    if family=='grouped_piano':
        _piano_coordination(plan, roles, bars, harmonies, blocked)
    previous = None
    tuplet_capacity = set()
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
        elif len(supports)>1 and m in duties and m not in blocked:
            _cover_short_group(rows, supports, hs, duties[m], groups)
        protected = {h['harmony_ref'] for h in hs if h.get('advanced')
                     or h['production'].startswith('modulation_') or h['harmony_ref'] in locked}
        mandatory = bool(protected)
        if m in blocked:
            previous = None
            continue
        moving = [v for v,row in rows.items() if roles[v] in ('melody','support')
                  and row['activity'] != 'silence' and not held_measure(theory,v,m)]
        if not moving:
            continue
        lead = intents[rows[moving[0]]['section_id']]['lead_voice']
        phrase = rows[moving[0]]['development']['phrase_id']
        law, = laws_for(mode, seed, 'interlocking_entries', (phrase,))
        # An unchanged triad can carry one sustained secondary line. Keep
        # an independent sounding support for the missing harmonic degrees.
        if (len(hs)==1 and not hs[0]['seventh'] and not hs[0].get('advanced')
                and (not mandatory or hs[0]['production']=='cadential')
                and len(moving)>1 and m not in duties):
            available = [v for v in supports if v != lead and
                         rows[v].get('phrase_role')=='held_inner']
            if available:
                # A cadence reserves its arrival and the outer voices,
                # not every subsequent tick in a supporting line.
                alternatives = available if len(supports)>1 else [None,*available]
                hold = draw(law,address(policy,'activity','inner_hold',phrase,m),
                            alternatives, costs=[7 if v is None else 0 for v in alternatives])
                if hold is not None:
                    rows[hold]['development']['entry_plan'] = ['sustain']
                    moving.remove(hold)
        # The arrival owns its actual pulse, not every entrance earlier
        # in this bar. Keep the two outer attacks and leave the complete
        # arrival unchanged. The two attacks can cover different degrees
        # when required. The pitch owner keeps intentional unisons legal.
        if (family in ('wind_string_trio','string_quartet') and mandatory
                and opening_before_goal(theory, hs, groups[0])
                and not policy['sampling']['variety'].get('repetition_windows')
                and all(rows[v]['activity'] != 'silence' and not held_measure(theory, v, m)
                        for v, role in roles.items() if role in ('melody', 'bass'))):
            lanes = [v for v in supports if v in moving and rows[v]['phrase_role'] != 'lead']
            previous = _answer_at_change(plan, rows, lanes, lead, phrase, m, 0,
                                         groups[0], law, previous)
            continue
        # A cadence across a barline still reserves the upper approach
        # and structural bass. An inner voice may answer on its own time
        # in a whole plain triad before the arrival. No obligation moves.
        approach = (family in ('wind_string_trio','string_quartet') and len(hs)==1
                    and hs[0]['harmony_ref'] in plain_departures
                    and not hs[0]['seventh'] and not hs[0].get('advanced')
                    and not hs[0]['production'].startswith('modulation_')
                    and Fraction(*hs[0]['duration'])==Fraction(*plan['meter'])
                    and not Fraction(*hs[0]['onset']))
        if approach:
            mandatory = False
        if mandatory and (family=='grouped_piano' or len(protected)==len(hs)
                or any(h['harmony_ref'] in cadential or h['production']=='cadential' for h in hs)):
            previous = None
            continue
        # On ordinary triads stagger one answer, preserving the current
        # leader, structural bass, pickups and protected changes.
        edges = {Fraction(*h['onset']): h for h in hs}
        if not approach and len(hs)==1 and not hs[0]['seventh'] and family in (
                'wind_string_trio','string_quartet','grouped_piano'):
            _defer_counterline(plan,rows,lead,moving,roles,m,phrase,law,groups)
        # On ordinary opening triads let the lead and bass establish the
        # pulse while a third voice answers. Keep one clearly audible pair.
        interlock = (family in ('wind_string_trio','string_quartet')
                     and any(roles[v] == 'melody' for v in moving)
                     and any(role == 'bass' for role in roles.values()))
        # An inner leader was formerly the only eligible answer in a trio,
        # then excluded as its own responder. At an interior change the top
        # can answer alongside the other legal candidates. Use one draw so
        # the other players never all leave the same opening empty.
        upper_answer = (interlock and lead in supports and len(hs)>1
                        and any(roles[v]=='bass' and rows[v]['activity']!='silence' for v in roles))
        at = Fraction()
        for g, span in enumerate(groups):
            if mandatory and (at not in edges or edges[at]['harmony_ref'] in protected):
                previous = None
                at += span
                continue
            if (interlock and at in edges and not edges[at]['seventh']
                    and (m>1 or roles[lead]=='melody' or g and upper_answer)):
                lanes = [v for v in supports if v in moving]
                if upper_answer and (g or m > 1):
                    lanes.extend(v for v in moving if roles[v]=='melody'
                                 and rows[v]['phrase_role']!='lead'
                                 and not rows[v]['development'].get('entry_plan'))
                # The pulse owner reserves tuplets from remaining *groups*
                # after entry choices. A 'cover' slot was never available
                # to it. Keep a complete free group when this is the first
                # genuinely eligible opening for the voice.
                if m > 1 and not g and int(policy['difficulty'][1]) >= 3 and not approach:
                    lanes = [v for v in lanes if _open_for_reply(rows[v], tuplet_capacity, v)]
                if lanes:
                    previous = _answer_at_change(plan, rows, lanes, lead, phrase, m, g,
                                                 span, law, previous)
            elif at not in edges and at and not approach:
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
    _assign_articulation(plan)
