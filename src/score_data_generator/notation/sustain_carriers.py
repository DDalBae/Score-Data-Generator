"""Pure sequential print allocation over unchanged event/tie authority.

Carriers join *existing* leaf intervals, never invent attacks or retime music.
Bars, tuplets, partial-chord attacks and exact annotation endpoints remain
boundaries. A fully absorbed beam is a represented source relation, not ink.
"""
from dataclasses import dataclass, asdict
from fractions import Fraction

POLICY = 'sequential-sustain-notation-v1'
MEASURE_RESTS = 'whole-measure-rests'


@dataclass(frozen=True, slots=True)
class SustainNotation:
    policy_id: str = POLICY

    def validate(self):
        if self.policy_id not in (POLICY, MEASURE_RESTS):
            raise ValueError('SUSTAIN_NOTATION_POLICY')

    def as_mapping(self):
        self.validate()
        return asdict(self)

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {'policy_id'}:
            raise ValueError('SUSTAIN_NOTATION_FIELDS')
        result = cls(value['policy_id']); result.validate()
        return result


@dataclass(frozen=True, slots=True)
class SustainCarrier:
    carrier_id: str
    measure_index: int
    event_ids: tuple[str, ...]
    note_members: tuple[tuple[str, ...], ...]
    duration: Fraction
    base: int
    dots: int

    def as_mapping(self):
        return dict(carrier_id=self.carrier_id, mode='sequential_sustain',
            measure_index=self.measure_index, event_ids=list(self.event_ids),
            notes=[dict(carrier_id=ids[0], note_ids=list(ids)) for ids in self.note_members],
            duration=ratio(self.duration),
            notated_duration=dict(base=self.base, dots=self.dots, tuplet_ratio=None))


def ratio(value):
    return dict(numerator=value.numerator, denominator=value.denominator)


def policy_for(engraving):
    value = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    policy = (value or {}).get('page_layout', {}).get('sustain_notation')
    return SustainNotation.from_mapping(policy).policy_id if policy is not None else None


def selected(engraving):
    return policy_for(engraving) is not None


def _spelling(duration):
    for base in (1, 2, 4, 8, 16, 32, 64):
        for dots in range(4):
            if Fraction(1, base) * sum((Fraction(1, 2**d) for d in range(dots+1)), Fraction()) == duration:
                return base, dots
    return None


def rest_carriers(graph, *, subdivided=False):
    """Only an explicitly silent, complete instrumental voice can share one mRest.

    Subdivisions are still meaningful in the source's latent rhythm. Do not
    change phrases, score IDs, performance or the owners of any anchor.
    """
    from collections import defaultdict

    variation = graph.get('score_variation') or {}
    if (graph.get('family') != 'ensemble_score_bounded' or variation.get('kind') != 'wind'
            or any(graph.get(k) for k in ('tablature', 'ensemble_context', 'measure_repeats',
                                          'beat_repeats', 'rhythm_slash', 'cue_overlay', 'ossia'))):
        return []
    silences = {(b['voice_id'], b['measure_index']) for b in variation['bars']
                if b['activity'] == 'silence'}
    if not silences:
        return []
    voices = defaultdict(set)
    for v in graph['voices']:
        voices[v['semantic_staff_id']].add(v['voice_id'])
    bars = {b['number']: b for b in graph['measures'] if b['kind'] == 'complete'}
    by_staff = defaultdict(list)
    for e in graph['events']:
        by_staff[e['display_staff_id'], e['measure_index']].append(e)
    blocked = {e for r in (*graph['relations'], *graph.get('notation_controls', ()))
               for e in r['event_ids']}
    blocked.update(g['anchor_event_id'] for g in graph.get('grace_groups', ()))
    timed = {a['measure_index'] for c in graph.get('time_controls', ())
             if (a := c['anchor']) and Fraction(**a['onset'])}
    states = defaultdict(list)
    for state in graph['state_timeline']:
        states[state['staff_id']].append(state)
    carriers = []
    for (staff, n), events in sorted(by_staff.items()):
        if n not in bars or n in timed or len(events) < 2 or len(voices[staff]) != 1:
            continue
        voice, = voices[staff]
        if (voice, n) not in silences:
            continue
        active = [row for row in states[staff] if row['measure_index'] <= n]
        if not active or any(row['measure_index'] == n and Fraction(**row['onset']) for row in active):
            continue
        state = max(active, key=lambda b: (b['measure_index'], Fraction(**b['onset'])))
        if subdivided and len(events) <= len(state['beat_groups']):
            continue
        members = sorted(events, key=lambda e: Fraction(**e['onset']))
        cursor = Fraction()
        for event in members:
            duration = Fraction(**event['duration'])
            if (event['semantic_staff_id'] != staff or event['voice_id'] != voice
                    or event['event_id'] in blocked or event['kind'] != 'rest'
                    or event['sound_kind'] != 'pitched' or event['notes'] or event['articulations']
                    or event['beam_group_id'] or event['tuplet_group_id']
                    or duration <= 0 or Fraction(**event['onset']) != cursor):
                break
            cursor += duration
        else:
            if cursor == Fraction(**bars[n]['duration']) == Fraction(**bars[n]['nominal_duration']):
                ids = [e['event_id'] for e in members]
                carriers.append(dict(carrier_id=ids[0], mode='whole_measure_rest',
                    measure_index=n, event_ids=ids, notes=[], duration=ratio(cursor),
                    notated_duration=None))
    return carriers


def allocate(source, engraving):
    """Deterministic shortest legal cover of existing continuous held leaves.

    No source/renderer imports. Consumers reconstruct this from package bytes.
    Cost is printed carriers, then earliest longest span, not altered music.
    """
    policy = policy_for(engraving)
    if policy is None:
        return {'carriers': [], 'represented_relation_ids': []}
    graph = source.as_mapping() if hasattr(source, 'as_mapping') else source
    if policy == MEASURE_RESTS:
        return {'carriers': rest_carriers(graph), 'represented_relation_ids': []}
    events = graph['events']
    by_id = {e['event_id']: e for e in events}
    relations = graph['relations']
    ties = {tuple(r['note_ids']) for r in relations if r['kind'] == 'tie'}
    beams = {r['relation_id']: set(r['event_ids']) for r in relations if r['kind'] == 'beam'}
    blocked = {i for r in (*relations, *graph.get('notation_controls', ())) if r['kind'] not in {'tie', 'beam', 'tuplet'} for i in r['event_ids']}
    blocked.update((g['anchor_event_id'] for g in graph.get('grace_groups', ())))
    boundaries = {(s['staff_id'], s['measure_index'], Fraction(**s.get('onset', ratio(Fraction())))) for s in graph.get('state_timeline', ())}
    for c in graph.get('time_controls', ()):
        a = c['anchor']
        for s in graph['staves']:
            boundaries.add((s['staff_id'], a['measure_index'], Fraction(**a['onset'])))
    strings = {n['note_id']: (n['string_number'], n['fret']) for n in (graph.get('tablature') or {}).get('assignments', ())}
    streams = {}
    for e in events:
        streams.setdefault((e['voice_id'], e['measure_index']), []).append(e)

    def compatible(a, b):
        if a['kind'] not in {'note', 'chord'} or b['kind'] != a['kind'] or a['event_id'] in blocked or (b['event_id'] in blocked) or a.get('tuplet_group_id') or b.get('tuplet_group_id') or any((a[k] != b[k] for k in ('semantic_staff_id', 'display_staff_id', 'sound_kind'))) or (Fraction(**a['onset']) + Fraction(**a['duration']) != Fraction(**b['onset'])) or ((b['semantic_staff_id'], b['measure_index'], Fraction(**b['onset'])) in boundaries) or (len(a['notes']) != len(b['notes'])) or (not a['notes']):
            return False
        return all((x.get('written_pitch') == y.get('written_pitch') and x.get('sounding_midi') == y.get('sounding_midi') and (x.get('accidental_display', 'auto') == y.get('accidental_display', 'auto') == 'auto') and ((x['note_id'], y['note_id']) in ties) and (strings.get(x['note_id']) == strings.get(y['note_id'])) for x, y in zip(a['notes'], b['notes'], strict=True)))
    carriers = []
    for key in sorted(streams):
        rows = sorted(streams[key], key=lambda e: Fraction(**e['onset']))
        begin = 0
        while begin < len(rows):
            end = begin + 1
            while end < len(rows) and compatible(rows[end - 1], rows[end]):
                end += 1
            chain = rows[begin:end]
            n = len(chain)
            best = {n: (0, ())}
            for start in range(n - 1, -1, -1):
                candidates = []
                duration = Fraction()
                for stop in range(start + 1, n + 1):
                    duration += Fraction(**chain[stop - 1]['duration'])
                    spell = _spelling(duration)
                    ids = {e['event_id'] for e in chain[start:stop]}
                    involved = {e['beam_group_id'] for e in chain[start:stop] if e.get('beam_group_id')}
                    if stop > start + 1 and (spell is None or any((not beams[g] <= ids for g in involved))):
                        continue
                    suffix = best[stop]
                    candidates.append((1 + suffix[0], -(stop - start), stop, spell, suffix[1]))
                cost, _, stop, spell, suffix = min(candidates, key=lambda r: r[:2])
                best[start] = (cost, ((start, stop, spell), *suffix))
            for start, stop, spell in best[0][1]:
                if stop - start <= 1:
                    continue
                members = chain[start:stop]
                first = members[0]
                carriers.append(SustainCarrier(first['event_id'], first['measure_index'], tuple((e['event_id'] for e in members)), tuple((tuple((e['notes'][i]['note_id'] for e in members)) for i in range(len(first['notes'])))), sum((Fraction(**e['duration']) for e in members), Fraction()), *spell).as_mapping())
            begin = end
    emap = {i: r for r in carriers for i in r['event_ids']}
    nmap = {i: r for c in carriers for r in c['notes'] for i in r['note_ids']}
    represented = []
    for r in relations:
        if r['kind'] == 'tie' and len(r['note_ids']) == 2:
            a, b = (nmap.get(i) for i in r['note_ids'])
            if a is not None and a is b:
                represented.append(r['relation_id'])
        elif r['kind'] == 'beam' and r['event_ids']:
            owners = [emap.get(i) for i in r['event_ids']]
            if owners[0] is not None and all((o is owners[0] for o in owners)):
                represented.append(r['relation_id'])
    return {'carriers': carriers, 'represented_relation_ids': represented}


def carrier_maps(plan):
    return ({i:r for r in plan['carriers'] for i in r['event_ids']},
            {i:r for c in plan['carriers'] for r in c['notes'] for i in r['note_ids']})


def printed_event(event, carrier):
    if carrier is None:
        return event
    if carrier['mode'] == 'whole_measure_rest':
        return {**event, 'kind': 'mrest', 'event_id': carrier['carrier_id'], 'onset': ratio(Fraction()),
                'duration': carrier['duration'], 'notated_duration': None}
    return {**event, 'event_id':carrier['carrier_id'], 'duration':carrier['duration'],
        'notated_duration':carrier['notated_duration'], 'beam_group_id':None, 'tuplet_group_id':None}
