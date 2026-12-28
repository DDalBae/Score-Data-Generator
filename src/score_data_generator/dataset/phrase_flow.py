"""Measure realised phrase motion from current score bytes, including silent time."""
from collections import Counter, defaultdict
from fractions import Fraction


def _time(value):
    return Fraction(value['numerator'], value['denominator'])


def _ratio(part, total):
    return dict(numerator=part, denominator=total)


def _duration(value):
    return [value.numerator, value.denominator]


def _check_lead_in(source, row, intervals, group, pulse, arrivals):
    """A split cadence still needs a real statement and a real landing."""
    plan = source['score_variation']
    m, v = row['measure_index'], row['voice_id']
    theory = plan['theory']
    parts = {p['voice_id']:p['role'] for p in source['voices']}
    if (group or len(intervals) != 2 or parts.get(v) != 'support'
            or row['phrase_role'] == 'lead' or row['activity'] == 'silence'
            or plan['policy']['sampling']['logical_family'] not in ('wind_string_trio','string_quartet')
            or any(s['section_id']==row['section_id'] and s['lead_voice']==v
                   for s in plan['development']['sections'])):
        raise ValueError('PHRASE_ENTRY_CADENCE_OWNER')
    a,b = sorted(intervals, key=lambda h:Fraction(*h['onset']))
    goal = Fraction(*b['onset'])
    if (Fraction(*a['onset']) or Fraction(*a['duration']) != goal
            or goal < pulse or goal % pulse or a['seventh']
            or a.get('advanced') or b.get('advanced')
            or a['production'] not in ('cadential','prolongation','functional_transition')
            or b['production'] != 'cadential' or a['harmony_ref'] in arrivals
            or any(t['from_measure'] in (m, m-1) for t in theory.get('suspensions', ()))
            or any(h.get('advanced') and h['advanced']['target_harmony']==a['harmony_ref']
                   for h in theory['intervals'])
            or not any(c['from_harmony']==a['harmony_ref'] and c['to_harmony']==b['harmony_ref']
                       for c in theory['cadences'])):
        raise ValueError('PHRASE_ENTRY_CADENCE_EDGE')
    held = {n for rel in source.get('relations', ()) if rel['kind']=='tie'
            for n in rel.get('note_ids', ())[1:]}
    fresh = {(e['voice_id'], _time(e['onset'])) for e in source['events']
             if e['measure_index']==m and any(n['note_id'] not in held for n in e['notes'])}
    outer = {p for p,role in parts.items() if role in ('melody','bass')}
    if (len(outer)!=2 or not all((p,t) in fresh for p in outer for t in (0,goal))
            or (v,goal) not in fresh or sum(p==v and t<pulse for p,t in fresh)<2):
        raise ValueError('PHRASE_ENTRY_CADENCE_ATTACK')


def entry_audit(source):
    """Check realised entry cells against exact beat positions, after slur priority."""
    plan = source.get('score_variation') or {}
    selected = [b for b in plan.get('bars', ()) if (b.get('development') or {}).get('entry_plan')]
    if not selected:
        return {}
    by_voice = defaultdict(list)
    for e in source['events']:
        by_voice[e['voice_id'], e['measure_index']].append(
            (_time(e['onset']), _time(e['duration']), bool(e['notes'])))
    slurs = (source['grammar_plan']['policy'].get('metric_rhythm') or {}).get('slurs', ())
    connected = {(s['voice_id'], s['measure_index']) for s in slurs if 'group' not in s}
    length = Fraction(*plan['meter'])
    pulse = Fraction(3, 8) if plan['meter'] == [6, 8] else Fraction(1, 4)
    theory = plan.get('theory') or {}
    arrivals = {c['to_harmony'] for c in theory.get('cadences', ())}
    chords = defaultdict(list)
    for h in theory.get('intervals', ()):
        chords[h['measure_index']].append(h)
    result = Counter()
    for b in selected:
        key = b['voice_id'], b['measure_index']
        rows = sorted(by_voice[key])
        entries = b['development']['entry_plan']
        if tuple(entries) == ('sustain',):
            if rows != [(0, length, True)]:
                raise ValueError('PHRASE_ENTRY_HOLD')
            result['sustain'] += 1
            continue
        if len(entries)*pulse != length:
            raise ValueError('PHRASE_ENTRY_GRID')
        bridge = b['development'].get('pulse_join')
        if bridge is not None:
            if (not 2<=len(bridge)<=4 or entries.count('span_head')!=1
                    or entries.count('span_tail')!=1):
                raise ValueError('PHRASE_ENTRY_JOIN_MEMBERS')
            start = entries.index('span_head')*pulse
            stop = start + 2*pulse
            hs = plan['theory']['intervals']
            if not any(h['measure_index']==key[1] and Fraction(*h['onset'])<=start
                       and Fraction(*h['onset'])+Fraction(*h['duration'])>=stop for h in hs):
                raise ValueError('PHRASE_ENTRY_JOIN_HARMONY')
            expected = []
            at = start
            for base,dots in bridge:
                if (type(base) is not int or type(dots) is not int or dots not in (0,1)
                        or base not in (2,4,8,16) or at==start+pulse):
                    raise ValueError('PHRASE_ENTRY_JOIN_DIVISION')
                t = Fraction(2+dots, 2*base)
                expected.append((at,t,True))
                at += t
            if (entries[entries.index('span_head')+1:][:1]!=['span_tail']
                    or at!=stop or [e for e in rows if start<=e[0]<stop]!=expected):
                raise ValueError('PHRASE_ENTRY_JOIN_TIME')
            result['pulse_join'] += 1
        for g, mode in enumerate(entries):
            if mode == 'material' or bridge is not None and mode in ('span_head','span_tail'):
                continue
            at = g*pulse
            local = [e for e in rows if at <= e[0] < at+pulse]
            if mode == 'span_head':
                if entries[g+1:g+2]!=['span_tail'] or local != [(at, 2*pulse, True)]:
                    raise ValueError('PHRASE_ENTRY_SPAN_HEAD')
            elif mode == 'span_tail':
                if not g or entries[g-1]!='span_head' or local:
                    raise ValueError('PHRASE_ENTRY_SPAN_TAIL')
            elif mode == 'carry_eighth':
                # Validate the sounding interval from events, independently
                # of the generator's GroupedCell packet or a carrier label.
                eighth = Fraction(1, 8)
                if (pulse != 2*eighth or not g
                        or (at-eighth, pulse, True) not in rows
                        or local != [(at+eighth, eighth, True)]):
                    raise ValueError('PHRASE_ENTRY_CARRY')
            elif mode == 'cover':
                if len(local)<2 or not all(e[2] for e in local):
                    raise ValueError('PHRASE_ENTRY_COVER')
            elif mode in ('wait_pair','wait_pair_short_long','wait_pair_long_short'):
                hs = chords[key[1]]
                if any(h['harmony_ref'] in arrivals for h in hs):
                    _check_lead_in(source, b, hs, g, pulse, arrivals)
                if key in connected:
                    if len(local) < 2 or not all(e[2] for e in local):
                        raise ValueError('PHRASE_ENTRY_SLUR')
                    result['continuous_for_slur'] += 1
                    continue
                # Reconstruct all three durations from the declared gesture
                # and actual meter. Never trust the planner's packet lengths.
                if mode == 'wait_pair':
                    wait = Fraction(1, 8)
                    first = (pulse-wait)/2
                else:
                    if plan.get('policy', {}).get('difficulty')=='D1':
                        raise ValueError('PHRASE_ENTRY_ANSWER_GRADE')
                    wait = Fraction(1, 16)
                    first = Fraction(1 if pulse==Fraction(1, 4) else 2, 16)
                    if mode=='wait_pair_long_short':
                        first += wait
                if local != [(at, wait, False), (at+wait, first, True),
                             (at+wait+first, pulse-wait-first, True)]:
                    raise ValueError('PHRASE_ENTRY_ANSWER_PAIR')
            elif mode in ('wait_eighth', 'wait_sixteenth'):
                if key in connected:
                    if not local or not all(e[2] for e in local):
                        raise ValueError('PHRASE_ENTRY_SLUR')
                    result['continuous_for_slur'] += 1
                    continue
                wait = Fraction(1, 8 if mode=='wait_eighth' else 16)
                if local != [(at, wait, False), (at+wait, pulse-wait, True)]:
                    raise ValueError('PHRASE_ENTRY_ACTUAL')
            else:
                raise ValueError('PHRASE_ENTRY_KIND')
            result[mode] += 1
    return dict(result)


def coordination(source):
    """Audit overlap and motion without assigning musical intent from a label.

    Intersect actual sounding slices. For moves count the top sounding pitch
    of each lane, break continuity at silence, include stationary partners.
    Percussion participates in attack overlap only. A double rest is not a
    perfect match, and a tied chord member does not initiate another attack.
    """
    from itertools import combinations
    from .role_motion import streams
    voices = {v['voice_id']: v['role'] for v in source['voices']}
    rows = streams(source)
    attack = {v: set() for v in voices}
    slices = defaultdict(list)
    lanes = defaultdict(list)
    for v, events in rows.items():
        for m, t, length, _, fresh, pitches in events:
            if fresh:
                attack[v].add((m, t))
                lanes[m, v].append(fresh)
            if pitches:
                slices[m].append((t, t + length, v, min(pitches), max(pitches)))
    for e in source['events']:
        if any(n.get('sound_kind') == 'unpitched' for n in e['notes']):
            attack[e['voice_id']].add((e['measure_index'], _time(e['onset'])))
    pairs = {}
    for a, b in combinations(voices, 2):
        x, y = attack[a], attack[b]
        pairs[a, b] = dict(voices=[a, b], common=len(x & y), union=len(x | y),
                            sounding=Fraction(), contrary=0, similar=0, oblique=0)
    previous = {}
    bars = []
    wide = Fraction()
    longest = Fraction()
    for bar in source['measures']:
        m = bar['number']
        events = slices[m]
        times = sorted({Fraction(), _time(bar['duration'])} |
                       {t for a, b, *_ in events for t in (a, b)})
        gaps = Counter()
        peak = None
        for t, end in zip(times, times[1:]):
            span = end - t
            active = {v: (lo, hi) for a, b, v, lo, hi in events if a <= t < b}
            current = {v: limits[1] for v, limits in active.items()}
            for (a, b), pair in pairs.items():
                if a not in current or b not in current:
                    continue
                pair['sounding'] += span
                if a in previous and b in previous:
                    dx, dy = current[a] - previous[a], current[b] - previous[b]
                    if dx or dy:
                        pair['oblique' if not dx * dy else
                             'contrary' if dx * dy < 0 else 'similar'] += 1
            previous = current
            lo = min((x for v, (x, _) in active.items() if voices[v] == 'melody'), default=None)
            hi = max((y for v, (_, y) in active.items() if voices[v] == 'broken_chord'), default=None)
            if lo is None or hi is None or not any(voices[v] == 'bass' for v in active):
                wide = Fraction()
                continue
            gap = lo - hi
            peak = gap if peak is None else max(peak, gap)
            wide = wide + span if gap >= 19 else Fraction()
            longest = max(longest, wide)
            for cutoff in (12, 19, 24):
                if gap >= cutoff:
                    gaps[cutoff] += span
            gaps[0] += span
        bars.append(dict(measure=m, maximum=peak, overlap=_duration(Fraction(gaps[0])),
                         wide=[_duration(Fraction(gaps[k])) for k in (12, 19, 24)]))
    for pair in pairs.values():
        pair['sounding'] = _duration(pair['sounding'])
    inner = []
    for b in (source.get('score_variation') or {}).get('bars', ()):
        if b.get('phrase_role') in ('held_inner', 'sparse_line', 'resting'):
            m, v = b['measure_index'], b['voice_id']
            pitches = lanes[m, v]
            inner.append(dict(measure=m, voice=v, role=b['phrase_role'],
                              attacks=len(pitches), pitch_sets=len(set(pitches))))
    return dict(pairs=list(pairs.values()), by_measure=bars, inner=inner,
                longest_19=_duration(longest),
                attack_sizes=dict(Counter(Counter(t for ts in attack.values() for t in ts).values())))


def observe(source):
    """Count attack *times*, not chord leaves, layout tokens or grace notes.

    Only identical, complete metrical grids across staves enter the common
    denominator. Never interpret a free or partial measure as a regular bar.
    Sounding intervals include incoming ties. Attacks omit their held leaves.
    """
    voices = {v['voice_id']: v['role'] for v in source['voices']}
    bars = {bar['number']: _time(bar['duration']) for bar in source['measures']}
    tied = {n for r in source.get('relations', ()) if r['kind'] == 'tie'
            for n in r.get('note_ids', ())[1:]}
    attacks = defaultdict(set)
    sounding = defaultdict(list)
    staff_states = defaultdict(list)
    for state in source.get('state_timeline', ()):
        staff_states[state['measure_index']].append(state)
    activity = {(r['measure_index'], r['voice_id']): r
                for r in (source.get('score_variation') or {}).get('bars', ())}
    articulation = Counter()
    for e in source['events']:
        voice = e['voice_id']
        m = e['measure_index']
        at = _time(e['onset'])
        if any(n['note_id'] not in tied for n in e['notes']):
            attacks[m, at].add(voice)
        notes = [n['sounding_midi'] for n in e['notes'] if 'sounding_midi' in n]
        if notes:
            sounding[m].append((at, at + _time(e['duration']), voices[voice], min(notes), max(notes)))
    starts = Counter()
    occupied = defaultdict(Fraction)
    by_voice = defaultdict(set)
    for (m, at), vs in attacks.items():
        for v in vs:
            by_voice[m, v].add(at)
    for key, row in activity.items():
        if row.get('phrase_role') == 'held_inner':
            count = len(by_voice[key])
            articulation['silent_or_tied' if count == 0 else 'single' if count == 1 else 'rearticulated'] += 1
    current = {}
    for m, length in sorted(bars.items()):
        changed_inside = False
        for s in sorted(staff_states[m], key=lambda r: _time(r['onset'])):
            metric = tuple(Fraction(n, s['meter_unit']) for n in s.get('beat_groups', ()))
            prior = current.get(s['staff_id'])
            if _time(s['onset']) and metric != prior:
                changed_inside = True
            current[s['staff_id']] = metric
        grids = set(current.values())
        if changed_inside or len(grids) != 1 or sum(next(iter(grids))) != length:
            starts['excluded_bars'] += 1
        else:
            at = Fraction()
            for group in next(iter(grids)):
                n = len(attacks.get((m, at), ()))
                starts['groups'] += 1
                starts['together'] += int(n == len(voices))
                starts['alone'] += int(n == 1)
                starts['no_attack'] += int(n == 0)
                at += group
        if 'broken_chord' not in voices.values():
            continue
        points = sorted({t for a,b,*_ in sounding[m] for t in (a,b)})
        for t, end in zip(points, points[1:]):
            active = [(role, lo, hi) for a,b,role,lo,hi in sounding[m] if a <= t < b]
            if not any(role == 'bass' for role,_,_ in active):
                continue
            low = min((lo for role,lo,_ in active if role == 'melody'), default=None)
            if low is None:
                continue
            occupied['outer'] += end-t
            high = max((hi for role,_,hi in active if role == 'broken_chord'), default=None)
            if high is None:
                occupied['missing_accompaniment'] += end-t
            else:
                occupied['three'] += end-t
                if low-high >= 12:
                    occupied['octave'] += end-t
    return dict(voice_count=len(voices), entries=entry_audit(source),
                common_starts=_ratio(starts['together'], starts['groups']),
                solo_starts=starts['alone'], silent_starts=starts['no_attack'],
                excluded_bars=starts['excluded_bars'], held_inner=dict(articulation),
                attack_instants=len(attacks), attack_events=sum(map(len, attacks.values())),
                piano_whole_notes={k:_duration(occupied[k]) for k in
                    ('outer','missing_accompaniment','three','octave')} if 'broken_chord' in voices.values() else None)
