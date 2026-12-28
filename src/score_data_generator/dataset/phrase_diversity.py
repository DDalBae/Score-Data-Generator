"""Comparable observations on the actual pitches, clocks and written controls.

Pass a validated current score mapping. A chord is one attack, an incoming
tie alone is none. Unpitched lanes have their own attack clock. There is no
generator state, musicality rating or implicit joint-entry quota here.
"""
from collections import Counter, defaultdict
from .role_motion import streams


def written_pulses(source):
    """Observe actual beam membership, not grouping predicted by a policy."""
    by_id = {e['event_id']:e for e in source['events']}
    shapes = Counter()
    solos = breaks = 0
    for row in source.get('relations', ()):
        if row['kind'] != 'beam':
            continue
        levels = tuple(row['beam_levels'])
        splits = tuple((row['event_ids'].index(b['after_event_id']),b['remaining_levels'])
                       for b in row['breaks'])
        breaks += len(splits)
        dots = tuple(by_id[e]['notated_duration']['dots'] for e in row['event_ids'])
        shapes[levels,dots,splits] += 1
    for e in by_id.values():
        if e['notes'] and (e.get('notated_duration') or {}).get('base',0)>=8 and not e.get('beam_group_id'):
            solos += 1
    return dict(groups=sum(shapes.values()),distinct_group_shapes=len(shapes),
                most_frequent=max(shapes.values(),default=0), secondary_cuts=breaks,
                ungrouped_short_events=solos)


def observe(source):
    lanes = streams(source)
    ends = defaultdict(Counter)
    detail = {}
    for name, events in lanes.items():
        phrases = defaultdict(list)
        sequence = []
        for bar, at, _, _, fresh, sounding in events:
            phrases[bar]
            if fresh:
                phrases[bar].append(at)
                sequence.append(tuple(sorted(fresh)))
        if not sequence:
            continue
        for bar, attacks in phrases.items():
            if attacks:
                ends[bar][attacks[-1]] += 1
        detail[name] = dict(bars=len(phrases), attack_patterns=len({tuple(a) for a in phrases.values()}),
                            fresh_downbeats=sum(bool(a and not a[0]) for a in phrases.values()),
                            active_bars=sum(bool(a) for a in phrases.values()),
                            tied_only_events=sum(bool(sounding and not fresh) for _,_,_,_,fresh,sounding in events),
                            rests=sum(kind in ('rest','mrest') for _,_,_,kind,_,_ in events),
                            durations=len({span for _,_,span,_,fresh,_ in events if fresh}),
                            pitched_attacks=len(sequence), adjacent_pairs=max(0,len(sequence)-1),
                            repeated=sum(a == b for a,b in zip(sequence,sequence[1:])))
    plan = source.get('composition_strategy') or {}
    variation = source.get('score_variation') or {}
    theory = variation.get('theory') or {}
    boundaries = [s['end_measure'] if 'end_measure' in s else s['start_measure']+s['measure_count']-1
                  for s in plan.get('sections', ()) or variation.get('sections', ())]
    intervals = theory.get('intervals', ())
    last = intervals[-1]['harmony_ref'] if intervals else None
    goals = [c['kind'] for c in theory.get('cadences', ()) if c['to_harmony'] == last]
    controls = source.get('notation_controls', ())
    return dict(voices=detail, terminal_cadences=goals, written=written_pulses(source),
                section_last_attacks=[dict(bar=m, simultaneous=max(ends[m].values(),default=0),
                    participating=sum(ends[m].values()), final=m == len(source['measures']))
                    for m in boundaries],
                symbols=dict(Counter(c['kind']+'/' + str(c.get('value')) for c in controls)),
                symbol_staves=dict(Counter(c['staff_id'] for c in controls if c.get('staff_id'))),
                relations=dict(Counter(r['kind'] for r in source.get('relations', ()))),
                grace_groups=len(source.get('grace_groups', ())),
                time_controls=dict(Counter(c['kind'] for c in source.get('time_controls', ()))),
                drum_attacks=sum(any(n.get('sound_kind') == 'unpitched' for n in e['notes'])
                                 for e in source['events']))


def attack_windows(bars):
    """Pitch-set alternation in fixed measures, with separate singleton counts.

    Each row contains the fresh notes of an onset. A tied-only event or
    silence does not constitute another attack. Do not cross a barline or
    restart at a phrase boundary. A partial tie contributes its new leaves.
    """
    total = Counter(dict(windows=0, alternating=0, singles=0, alternating_singles=0,
                         adjacent=0, repeated=0, bars=0, downbeats=0, active=0))
    for rows in bars:
        rows = [(t, tuple(sorted(notes))) for t, notes in rows if notes]
        word = [p for _, p in rows]
        total['bars'] += 1
        total['downbeats'] += int(bool(rows and not rows[0][0]))
        total['active'] += int(bool(rows))
        total['adjacent'] += max(0, len(word)-1)
        total['repeated'] += sum(a == b for a, b in zip(word, word[1:]))
        for a, b, c, d in zip(word, word[1:], word[2:], word[3:]):
            cycle = a == c and b == d and a != b
            singles = len(a) == len(b) == len(c) == len(d) == 1
            total['windows'] += 1
            total['alternating'] += int(cycle)
            total['singles'] += int(singles)
            total['alternating_singles'] += int(singles and cycle)
    return dict(total)


def event_profile(source):
    """Separate support of rhythm, contour, arity, staff activity and notation."""
    from fractions import Fraction
    bars = tuple(m['number'] for m in source['measures'])
    tracks = streams(source)
    hits = defaultdict(set)
    for e in source['events']:
        if any(n.get('sound_kind') == 'unpitched' for n in e['notes']):
            at = e['onset']
            hits[e['voice_id']].add((e['measure_index'], Fraction(at['numerator'], at['denominator'])))
    entries = Counter()
    voices = {}
    for name, events in tracks.items():
        words = defaultdict(list)
        attacks = defaultdict(list)
        rhythm = Counter()
        for m, t, span, kind, fresh, sounding in events:
            hit = (m, t) in hits[name]
            if fresh or hit:
                attacks[m].append((t, fresh))
                rhythm[str(span)] += 1
                entries[m, t] += 1
            words[m].append((t, span, bool(fresh or hit), bool(sounding or hit)))
        patterns = Counter(tuple(words[m]) for m in bars)
        firsts = Counter(str(attacks[m][0][0]) if attacks[m] else 'silent' for m in bars)
        voices[name] = dict(pitched=attack_windows(attacks[m] for m in bars),
            rhythmic_shapes=len(patterns), dominant_shape=max(patterns.values(), default=0),
            durations=dict(rhythm), firsts=dict(firsts), hits=len(hits[name]))
    return dict(voices=voices, bars=len(bars),
                all_downbeats=sum(entries[m, 0] == len(voices) for m in bars),
                onset_count=len(entries), joint_onsets=sum(n > 1 for n in entries.values()),
                attacks=sum(entries.values()))
