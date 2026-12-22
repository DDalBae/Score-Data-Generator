"""Measure realised phrase motion from current score bytes, including silent time."""
from collections import Counter, defaultdict
from fractions import Fraction


def _time(value):
    return Fraction(value['numerator'], value['denominator'])


def _ratio(part, total):
    return dict(numerator=part, denominator=total)


def _duration(value):
    return [value.numerator, value.denominator]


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
    connected = {(s['voice_id'], s['measure_index']) for s in slurs}
    length = Fraction(*plan['meter'])
    pulse = Fraction(3, 8) if plan['meter'] == [6, 8] else Fraction(1, 4)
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
        for g, mode in enumerate(entries):
            if mode == 'material':
                continue
            at = g*pulse
            local = [e for e in rows if at <= e[0] < at+pulse]
            if mode == 'cover':
                if len(local)<2 or not all(e[2] for e in local):
                    raise ValueError('PHRASE_ENTRY_COVER')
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
