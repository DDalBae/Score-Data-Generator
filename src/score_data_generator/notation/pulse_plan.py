"""Phrase-scale pulse planning shared by typed and portable rhythm owners.

Activity controls the *number* of latent atoms before duration and rests.
A written atom is not necessarily an attack. Exact reservations outrank
the contour, including within a clipped beat at a tuplet boundary.
"""
from collections import defaultdict
from fractions import Fraction
from functools import lru_cache

from .rule_sampling import RHYTHM_LIMITS, address
from .selection_law import draw, laws_for, mode_for

ALGORITHM = 'phrase-pulse-contours-and-metric-intents'


def selected(plan):
    from .music_development import interlocking
    return interlocking(plan) and plan.get('policy', plan)['sampling'].get('music_style') != 'strict-four-part-v1'


@lru_cache(maxsize=256)
def legal_counts(span, limit, *, plain_bases=None):
    """Counts with at least one completion, optionally in an undotted vocabulary."""
    if not 0 < span <= 1 or limit not in (4, 8, 16, 32):
        raise ValueError('PULSE_GRID_BOUND')
    ticks = span * 2 * limit
    if ticks.denominator != 1:
        return ()
    bases = (1,2,4,8,16,32)
    if plain_bases is not None:
        if not plain_bases or any(b not in bases or b > limit for b in plain_bases):
            raise ValueError('PULSE_PLAIN_BASE_BOUND')
        units = tuple(2*limit//b for b in plain_bases)
    else:
        units = tuple(k*limit//b for b in bases if b <= limit for k in (2,3))
    reachable = [1] + [0] * int(ticks)
    for t in range(1, len(reachable)):
        for unit in units:
            if unit <= t:
                reachable[t] |= reachable[t-unit] << 1
    return tuple(j for j in range(1,int(ticks)//2+1) if reachable[-1] & (1 << j))


def interpolate_pulses(count, ordinate, distance):
    """Project a phrase's density knots onto its exact sequence of groups.

    The ordinates are counts, never an adjustment to musical time. Different
    owners may choose different group lengths or eligible counts per pulse.
    """
    if type(count) is not int or count < 1:
        raise ValueError('PULSE_PROFILE_LENGTH')
    at = 0
    profile = []
    value = ordinate(at)
    while at < count-1:
        width = distance(at,count-1-at)
        if type(width) is not int or not 1 <= width <= count-1-at:
            raise ValueError('PULSE_PROFILE_DISTANCE')
        stop = at+width
        next_value = ordinate(stop)
        profile.extend(round(Fraction(value*(stop-j)+next_value*(j-at), width))
                       for j in range(at,stop))
        at, value = stop,next_value
    profile.append(value)
    return tuple(profile)


def _line(s, phrase, rows, groups, role):
    """Addressed breakpoints on a single voice clock, independent of bar lines."""
    identity = phrase['phrase_id']
    grade = int(s['difficulty'][1])
    peak = max(legal_counts(groups[0], RHYTHM_LIMITS[grade-1]))
    domain = tuple(range(1, peak+1))
    law, = laws_for(mode_for(s), s['root_seed'], 'pulse_curve', (identity,))
    count = len(rows) * len(groups)
    def ordinate(lo):
        row = rows[lo//len(groups)]
        activity = row['activity']
        # The ordinate is a count of atoms, never a MIDI pitch or a
        # performance rating. The time skeleton is chosen before the pitches.
        goal = (1 if activity in ('release','sparse','silence') else
                min(peak, (grade + 2) if activity == 'dense' else 1 + grade//2))
        if role == 'bass' or row.get('phrase_role') == 'held_inner':
            goal = max(1, goal-1)
        return draw(law, address(s,'rhythm',identity,'pulse_ordinate',lo), domain,
            costs=[7*abs(n-goal) for n in domain])
    def distance(lo, remaining):
        return draw(law,address(s,'rhythm',identity,'pulse_length',lo),
                    tuple(range(1,min(2*len(groups),remaining)+1)))
    return list(interpolate_pulses(count,ordinate,distance))


def _response_pace(row, role, material):
    """Give a recalled or inverted contour the *receiver's* activity.

    Without this step the inversion of a sparse lead made even a releasing
    voice equally dense for an entire phrase. Count latent atoms before
    applying the obligatory attacks of each metrical packet.
    """
    if row['activity'] in ('release', 'sparse') or row['phrase_role']=='held_inner':
        return [1 + (n-1)//2 for n in material]
    if row['activity']=='response' and row['phrase_role']!='lead' and role in ('melody','bass'):
        return [n - (n+1)//4 for n in material]
    return list(material)


def _phrase_resolution(policy, phrase, rows, groups, role):
    """Choose the amount of subdivision for one phrase before the events.

    A sixteenth is legal in both the balanced and detailed grades. In a
    balanced polyphonic texture the main gesture can use that resolution
    while a supporting gesture can leave space for it. The unit of the
    free draw here is one feasible peak count, including the full peak.
    """
    counts = legal_counts(groups[0], RHYTHM_LIMITS[int(policy['difficulty'][1])-1])
    maximum = counts[-1]
    # Preserve the distinction between a held pulse and any divided one.
    levels = tuple(n for n in counts if n*2 >= maximum and (maximum == 1 or n >= 2))
    identity = phrase['phrase_id']
    lead = any(row['phrase_role']=='lead' for row in rows)
    drive = any(row['activity']=='dense' for row in rows)
    focus = levels[0] + int(lead) + int(drive and role != 'bass')
    law, = laws_for(mode_for(policy), policy['root_seed'], 'phrase_resolution', (identity,))
    return draw(law, address(policy, 'rhythm', identity, 'phrase_resolution'), levels,
                costs=[8*abs(n-focus) for n in levels])


def _project_contour(material, top, resolution):
    """The articulation boundary between one and two is never rounded away."""
    if top == resolution:
        return list(material)
    # Project the positive subdivision distances upwards. In 6/8 a
    # 6-to-3 reduction used to turn a 2,2,2,1 bass into four 1s.
    return [1 + ((n-1)*(resolution-1) + top-2)//(top-1) for n in material]


def bind_contours(plan, voices):
    """Choose a density arc on the material timeline and bind actual references."""
    if not selected(plan):
        return
    from .tonal_grammar import metric_groups
    groups = metric_groups(plan['meter'])
    roles = dict(voices)
    s = plan['policy']
    items = {(b['voice_id'],b['measure_index']):b for b in plan['bars']}
    contours = {}
    # Use one clock per phrase for the balanced three-or-more-role path.
    # Guitar string resources and literal rhythm requests have other owners.
    balanced = (s['difficulty']=='D2' and 'bass' in roles.values() and
                'melody' in roles.values() and len(roles)>=3
                and bool({'support','broken_chord'}.intersection(roles.values())))
    maximum = max(legal_counts(groups[0],RHYTHM_LIMITS[int(s['difficulty'][1])-1]))
    resolutions = {}
    for p in plan['development']['phrases']:
        v = p['voice_id']
        rows = [items[v,m] for m in range(p['start_measure'],p['end_measure']+1)]
        line = _line(s,p,rows,groups,roles[v])
        resolution = (_phrase_resolution(s,p,rows,groups,roles[v]) if balanced else maximum)
        for j,row in enumerate(rows):
            resolutions[v,row['measure_index']] = resolution
            contours[v,row['measure_index']] = line[j*len(groups):(j+1)*len(groups)]
    for (v,m), row in items.items():
        d = row['development']
        key = d['material_voice'],d['material_measure']
        material = contours[key]
        if row['activity'] == 'silence':
            material = [1]*len(groups)
        elif d['rhythm_relation'] == 'complementary':
            # Invert the *pace* of the concurrent leader. Rhythm need
            # not be a mere rotation of the same string of durations.
            lead = next(p['lead_voice'] for p in plan['development']['sections']
                        if p['section_id'] == row['section_id'])
            material = [maximum+1-n for n in contours[lead,m]]
            key = v,m
        if balanced:
            # Invert the latent lead before applying the respondent's scale.
            # A direct quotation keeps the original material's resolution.
            material = _project_contour(material,maximum,resolutions[key])
        d['pulse_contour'] = (_response_pace(row, roles[v], material)
            if s['sampling']['logical_family']=='grouped_piano'
            and s['sampling']['variety']['accompaniment']=='auto' else list(material))
    _connect(plan, items, groups, roles)


def _opening_bass(plan, items, groups, roles, by_measure):
    """Select the time of the root, independently of its harmonic duty.

    Reserve every actual chromatic, suspension, cadence and response edge.
    A plain attack can be anticipated by another line in the same interval.
    The existing bass domain still assigns attack zero to the structural
    root. The preceding bar need not have ended on that root.
    """
    from .advanced_tonality import held_measure
    policy = plan['policy']
    sampling = policy['sampling']
    opts = sampling['variety']
    theory = plan['theory']
    if (sampling['logical_family'] not in ('grouped_piano','wind_string_trio','string_quartet')
            or sampling['harmony_mode'] != 'auto' or opts['accompaniment'] != 'auto'
            or opts.get('repetition_windows') or theory['style']=='strict-four-part-v1'
            or len(groups) < 2 or groups[0] not in (Fraction(1,4),Fraction(3,8))):
        return
    from .music_development import is_arrival_bar
    reserved = {h['advanced']['target_harmony'] for h in theory['intervals'] if h.get('advanced')}
    reserved.update(c[k] for c in theory.get('cadences',()) for k in ('from_harmony','to_harmony'))
    blocked = {m for t in theory.get('suspensions',())
               for m in (t['from_measure'], t['from_measure']+1)}
    blocked.update(c['measure_index'] for c in plan['development'].get('interactions',()))
    leaders = {z['section_id']:z['lead_voice'] for z in plan['development']['sections']}
    previous = None
    for (v, m), b in items.items():
        if (roles[v]!='bass' or b['bass_pattern']!='chord_member'
                or b['activity']=='silence' or b['phrase_role']=='lead'
                or m in blocked or is_arrival_bar(plan,m) or held_measure(theory,v,m) or b['development'].get('entry_plan')):
            continue
        initial = by_measure[m][0]
        if (initial['harmony_ref'] in reserved or initial['seventh'] or initial.get('advanced')
                or initial['production'].startswith('modulation_')
                or initial['production']=='cadential' or Fraction(*initial['onset'])
                or Fraction(*initial['duration'])<groups[0]):
            continue
        # Do not use a role label as evidence of an active partner.
        leader = leaders[b['section_id']]
        other = items[leader,m]
        opening = other['development'].get('entry_plan') or ('material',)
        if (leader==v or other['activity']=='silence' or opening[0].startswith('wait_')
                or roles[leader]=='broken_chord' and other['texture']=='offbeat_chords'):
            continue
        phrase = b['development']['phrase_id']
        law, = laws_for(mode_for(policy), policy['root_seed'], 'entry_connection', (phrase,))
        options = ['material', 'wait_eighth']
        grade = int(policy['difficulty'][1])
        if groups[0]==Fraction(1,4) and grade>=2:
            options.append('wait_sixteenth')
        # Preserve independent interior motion when there is room for it.
        if ((groups[0]==Fraction(3,8) or grade>=2)
                and b['development']['pulse_contour'][0]>=2):
            options.append('wait_pair')
        costs = [2*int(m>1)] + [3*int(m==1)+6*int(previous==m-1)]*(len(options)-1)
        choice = draw(law, address(policy,'rhythm',v,m,'root_entry'),options,costs=costs)
        if choice!='material':
            b['development']['entry_plan'] = [choice,*(['material']*(len(groups)-1))]
            previous = m


def _couple_bass(plan, items, groups, roles, by_measure):
    """Reserve actual long bass tones behind moving figures, not repeated heads.

    Only the interior of a single root obligation may be joined. Keep
    the exact first entry, explicit basses, suspensions, dialogue, repeated
    material and an independent final attack for a directed resolution.
    """
    from .advanced_tonality import held_measure
    s = plan['policy']
    opts = s['sampling']['variety']
    if (s['sampling']['logical_family'] != 'grouped_piano'
            or s['sampling']['harmony_mode'] != 'auto' or opts.get('repetition_windows')
            or opts['accompaniment'] != 'auto' or len(groups) < 2):
        return
    reserved = {m for x in plan['theory'].get('suspensions',())
                for m in (x['from_measure'],x['from_measure']+1)}
    reserved.update(c['measure_index'] for c in plan['development'].get('interactions',()))
    chord = next(v for v,role in roles.items() if role=='broken_chord')
    for (voice,m), row in items.items():
        if (roles[voice]!='bass' or m in reserved or row['bass_pattern'] != 'chord_member'
                or row['phrase_role']=='lead' or held_measure(plan['theory'],voice,m)):
            continue
        hs = by_measure[m]
        if len(hs)!=1:
            continue
        h, top = hs[0], items[chord,m]
        d = row['development']
        if d.get('entry_plan'):
            continue
        moving = top['texture']=='voiced_arpeggio'
        targets = d['pulse_contour']
        choices, costs = [None], [8 if moving else 0]
        directed = h.get('advanced') or h['seventh'] or h['production'].startswith('modulation_')
        for j in range(len(groups)-1):
            if (groups[j]!=groups[j+1] or min(targets[j:j+2])>2):
                continue
            if groups[j]+groups[j+1] not in (Fraction(1,2), Fraction(3,4)):
                continue
            choices.append(j)
            costs.append(2*max(0,sum(targets[j:j+2])-3)+
                         5*int(directed and j+2<len(groups) and moving))
        if len(choices)>1:
            law, = laws_for(mode_for(s),s['root_seed'],'entry_connection',(d['phrase_id'],))
            link = draw(law,address(s,'rhythm',voice,m,'bass_sustain'),choices,costs=costs)
            if link is not None:
                modes = ['material']*len(groups)
                modes[link:link+2] = ['span_head','span_tail']
                d['entry_plan'] = modes
                if directed and link+2==len(groups):
                    # A directed bass may cross the beat and answer later,
                    # but never lose its independently resolved last attack.
                    unit=groups[link]
                    available = tuple(clock for clock in crossing_clocks(unit,8)
                        if Fraction(2+clock[-1][1],2*clock[-1][0]) < unit)
                    clock=draw(law,address(s,'rhythm',voice,m,'bass_departure'),available,
                               costs=[3*(len(c)-2) for c in available])
                    d['pulse_join'] = [list(x) for x in clock]


def _connect(plan, items, groups, roles):
    """Make a real long note or a late entry only on an unreserved sonority."""
    from .advanced_tonality import held_measure
    from .music_development import cadence_approaches, is_arrival_bar, single_group_duties
    s = plan['policy']
    theory = plan['theory']
    if s['sampling']['logical_family'] == 'fretted_guitar':
        return  # Held strings and chord diagrams have a separate resource graph.
    by_measure = defaultdict(list)
    for h in theory['intervals']:
        by_measure[h['measure_index']].append(h)
    _opening_bass(plan,items,groups,roles,by_measure)
    _couple_bass(plan,items,groups,roles,by_measure)
    protected = {h['advanced']['target_harmony'] for h in theory['intervals'] if h.get('advanced')}
    protected.update(h['harmony_ref'] for h in theory['intervals'] if h.get('advanced'))
    blocked = cadence_approaches(theory) | {c['measure_index'] for c in plan['development'].get('interactions',())}
    blocked.update(m for c in theory.get('suspensions',()) for m in (c['from_measure'],c['from_measure']+1))
    duties = single_group_duties(theory)
    for (voice,m), row in items.items():
        role = roles[voice]
        d = row['development']
        if (m == 1 or m in blocked or is_arrival_bar(plan,m) or held_measure(theory,voice,m)
                or row['activity'] == 'silence' or (plan['kind']=='grouped' and role=='support') or role not in ('melody','support','bass')
                or d.get('entry_plan') == ['sustain'] or m in duties):
            continue
        hs = by_measure[m]
        if any(h['harmony_ref'] in protected or h['seventh'] or h['production'].startswith('modulation_')
               for h in hs):
            continue
        law, = laws_for(mode_for(s),s['root_seed'],'entry_connection',(d['phrase_id'],))
        modes = list(d.get('entry_plan', ['material']*len(groups)))
        if (role != 'bass' and len(hs)==1 and row['activity'] in ('sparse','release','response')
                and not (role=='support' and len([v for v,r in roles.items() if r=='support'])<2)):
            # Never swallow a prepared entry, chord edge, tuplet or slur.
            candidates = [j for j in range(len(groups)-1)
                          if modes[j:j+2]==['material','material'] and max(d['pulse_contour'][j:j+2])<=2]
            if candidates:
                j = draw(law,address(s,'rhythm',voice,m,'connected_span'), [None,*candidates],
                         costs=[4,*([0]*len(candidates))])
                if j is not None:
                    modes[j:j+2] = ['span_head','span_tail']
        if any(e!='material' for e in modes):
            d['entry_plan'] = modes
    _interlace(plan,items,groups,roles,by_measure)


@lru_cache(maxsize=8)
def crossing_clocks(pulse, limit):
    """Ordered notation in two pulses with a note sounding across the midpoint."""
    from .phrase_figures import partitions
    clocks = []
    for atoms in partitions(2*pulse,limit,4):
        if len(atoms)<2:
            continue
        t = Fraction()
        for base,dots in atoms:
            t += Fraction(2+dots,2*base)
            if t==pulse:
                break
        else:
            clocks.append(atoms)
    return tuple(clocks)


def _interlace(plan, items, groups, roles, harmonies):
    """Give one secondary line its own pulse over a stable harmonic span.

    Even a required harmony has interior time. Preserve its first attack,
    its exact end, every pitch obligation and independent steps within it.
    The join cannot consume a dialogue, rest, tie, or harmonic boundary.
    """
    from .advanced_tonality import held_measure
    s = plan['policy']
    family = s['sampling']['logical_family']
    if (family not in ('grouped_piano','wind_string_trio','string_quartet')
            or s['sampling']['harmony_mode'] != 'auto'
            or s['sampling']['variety'].get('repetition_windows')
            or family=='grouped_piano' and s['sampling']['variety']['accompaniment']!='auto'):
        return
    theory = plan['theory']
    reserved = {m for h in theory.get('suspensions',())
                for m in (h['from_measure'],h['from_measure']+1)}
    reserved.update(c['measure_index'] for c in plan['development'].get('interactions',()))
    grade = int(s['difficulty'][1])
    previous = None
    for m,hs in sorted(harmonies.items()):
        if m in reserved or m==1:
            continue
        starts = {Fraction(*h['onset']) for h in hs}
        available = {}
        for v,role in roles.items():
            if role == 'melody':
                # The accompaniment may lead a figure. In that case the
                # soprano can also carry across a beat, without swallowing
                # the last attack of the bar or a protected harmony change.
                if (family!='grouped_piano' or m==plan['measure_count']
                        or any(h.get('advanced') or h['production'].startswith('modulation_')
                               for h in hs)):
                    continue
            elif role not in ('support','bass') or (family=='grouped_piano' and role=='support'):
                continue
            row = items[v,m]
            d = row['development']
            if (row['activity']=='silence' or d.get('entry_plan') or row['phrase_role']=='lead'
                    or held_measure(theory,v,m) or role=='bass' and row['bass_pattern']!='chord_member'):
                continue
            for j,pulse in enumerate(groups[:-1]):
                if role=='melody' and j+2 == len(groups):
                    continue
                if groups[j+1]!=pulse or sum(groups[:j+1],Fraction()) in starts:
                    continue
                # Do not double a displaced attack with the very same
                # displacement in the partner voice. Preserve the reply.
                if any((other := items[partner,m]['development'].get('entry_plan'))
                       and len(other)>j+1 and other[j+1] in ('carry_eighth','span_tail')
                       for partner in roles if partner!=v):
                    continue
                clocks = crossing_clocks(pulse,8 if grade<=2 else 16)
                if clocks:
                    available[v,j] = clocks
        if not available:
            continue
        section = hs[0]['section_ref']
        law, = laws_for(mode_for(s),s['root_seed'],'pulse_relation',(section,))
        options = (None,*available)
        target = draw(law,address(s,'activity','cross_pulse',section,m),options,
                      costs=[5,*(4*int(v==previous) for v,_ in available)])
        if not target:
            previous = None
            continue
        v,j = target
        d = items[v,m]['development']
        n = min(4,sum(d['pulse_contour'][j:j+2]))
        choices = available[target]
        clock = draw(law,address(s,'rhythm','joined_pulses',d['material_phrase_id'],
                    d['material_measure'],v,j),choices,
                    costs=[4*abs(len(c)-n)+sum(dots for _,dots in c) for c in choices])
        modes = ['material']*len(groups)
        modes[j:j+2] = ['span_head','span_tail']
        d['entry_plan'] = modes
        d['pulse_join'] = [list(a) for a in clock]
        previous = v


def linked_packet(development, span):
    clock = tuple(map(tuple,development['pulse_join']))
    if clock not in crossing_clocks(span/2,16):
        raise ValueError('PULSE_JOIN_EXACT_TIME')
    return tuple((b,d,None) for b,d in clock),(),False


def span_tail(plan, voice, number):
    if not plan or 'development' not in plan:
        return None
    entries = next((row['development'].get('entry_plan',()) for row in plan['bars']
        if row['measure_index']==number and row['voice_id']==voice), ())
    if 'span_head' not in entries:
        return None
    head = entries.index('span_head')
    if tuple(entries[head+1:head+2]) != ('span_tail',):
        raise ValueError('PULSE_CONNECTED_GROUPS')
    return head+1


def metric_intents(plan, voice, role, eligible, remaining_slurs):
    """Allocate local spans on eligible groups, independently per phrase.

    Optional marks have a real empty choice. Ties, held carriers, delegated
    answers, explicit waits and harmonic resolutions own their groups first.
    No old bar-wide slur is silently narrowed.
    """
    from .music_development import is_arrival_bar, cadence_approaches
    from .tonal_grammar import metric_groups
    from .rule_music import roll_measure, fretted_harmonic_measure
    s = plan['policy']
    grade = int(s['difficulty'][1])
    groups = metric_groups(plan['meter'])
    theory = plan['theory']
    reserved = {n for c in theory.get('suspensions',()) for n in (c['from_measure'],c['from_measure']+1)}
    reserved |= {roll_measure(s, theory), fretted_harmonic_measure(s)}
    reserved.update(h['measure_index'] for h in theory['intervals'] if h.get('advanced'))
    reserved.update(cadence_approaches(theory))
    solo = s['sampling']['logical_family'] in ('pitched_marimba', 'solo_pitched_wind_brass')
    # A monophonic D5 has no polyphonic texture axes. Its pitched rhythm
    # and phrasing need two actual, disjoint groups. Include the first bar
    # when necessary. A cadence and a silence still own their time.
    mandatory = ('tuplet','slur') if solo and grade >= 5 else (
                 ('tuplet',) if solo and grade == 4 else ())
    if 'slur' in mandatory and not remaining_slurs:
        raise ValueError('NO_FEASIBLE_DOMAIN:solo_phrasing_capacity')
    choices = defaultdict(list)
    for b in plan['bars']:
        m = b['measure_index']
        if (b['voice_id'] != voice or not (0 if mandatory else 1) < m < plan['measure_count'] or m in reserved
                or is_arrival_bar(plan,m) or not eligible(voice,m)):
            continue
        d = b['development']
        if 'span_tail' in d.get('entry_plan',()):
            continue
        entries = d.get('entry_plan', ['material']*len(groups))
        if entries == ['sustain']:
            continue
        for g, span in enumerate(groups):
            if entries[g] != 'material' or span < Fraction(1,4):
                continue
            choices[d['phrase_id']].append((m,g,d['pulse_contour'][g],b['activity']))
    windows, slurs = [], []
    jobs = []
    if mandatory:
        # Choose a phrase first, not one ticket per group in long phrases.
        # A second owner may use a different group in the same phrase.
        if sum(map(len, choices.values())) < len(mandatory):
            raise ValueError('NO_FEASIBLE_DOMAIN:solo_metric_groups')
        occupied = set()
        for kind in mandatory:
            candidates = {p: [c for c in cells if c[0] not in occupied]
                          for p, cells in choices.items()}
            candidates = {p:v for p,v in candidates.items() if v} or choices
            law, = laws_for(mode_for(s), s['root_seed'], 'metric_reservation', ((voice,kind),))
            token = address(s,'rhythm',voice,'required_phrase',kind)
            phrase = draw(law,token,tuple(candidates),costs=[
                min(abs(c[2] - (3 if kind=='tuplet' else 2)) + 4*int(c[0]==1)
                    for c in cells) for cells in candidates.values()])
            cell = draw(law, [*token, phrase], candidates[phrase], costs=[
                3*abs(c[2]-3) if kind=='tuplet' else 6*int(c[2]<2)
                for c in candidates[phrase]])
            jobs.append((phrase, [cell], kind))
            occupied.add(cell[0])
            choices[phrase].remove(cell)
            if not choices[phrase]:
                del choices[phrase]
        # Only the other phrases can add freely sampled intent.
        for phrase, _, _ in jobs:
            choices.pop(phrase, None)
    jobs.extend((p, cells, None) for p, cells in choices.items())
    for phrase, candidates, required in jobs:
        law, = laws_for(mode_for(s),s['root_seed'],'metric_intent',((voice,phrase),))
        # A single group is allocated to one owner at most. The number of
        # ornaments depends on phrase duration, material and actual free room.
        kinds = ['none']
        weights = [5 if grade < 3 else 3]
        if grade >= 2 and len(slurs) < remaining_slurs:
            kinds.append('slur')
            weights.append(4 if any(n>=2 for _,_,n,_ in candidates) else 1)
        if grade >= 3:
            kinds.append('tuplet')
            weights.append(grade)
        kind = required or draw(law,address(s,'rhythm',voice,phrase,'group_intent'),kinds,weights=weights)
        if kind == 'none':
            continue
        def cost(candidate):
            m,g,n,activity = candidate
            if kind == 'slur':
                return 6*int(n<2)+3*int(activity=='release')
            return 3*abs(n-3)+5*int(activity in ('release','sparse'))
        m,g,_,activity = draw(law,address(s,'rhythm',voice,phrase,'intent_position'),candidates,
                              costs=[cost(c) for c in candidates])
        if kind == 'slur':
            slurs.append(dict(voice_id=voice,measure_index=m,group=g))
            continue
        # Leave a real eighth outside the local 3:2 window in compound
        # time. The three regular eighths of a dotted beat are not a triplet.
        onset = sum(groups[:g],Fraction())
        if groups[g] == Fraction(3,8):
            onset += draw(law,address(s,'rhythm',voice,phrase,'offset'),
                          (Fraction(),Fraction(1,8)))
        ratios = ((3,2),(5,4)) if grade >= 4 else ((3,2),)
        ratio = draw(law,address(s,'rhythm',voice,phrase,'division'),ratios)
        optional = activity in ('sparse','release') and role=='melody'
        pattern = draw(law,address(s,'rhythm',voice,phrase,'tail'),('notes','last_rest')) if optional else 'notes'
        windows.append(dict(voice_id=voice,measure_index=m,onset=[onset.numerator,onset.denominator],
                            span=[1,4],kind='flat',ratio=list(ratio),pattern=pattern))
    return windows, slurs
