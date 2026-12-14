"""Verify a surface tone from three actual, contiguous, pitched attacks."""
from .authority_boundaries import tonal_context_at
from .composition_strategy import q, require
from score_data_generator.notation.tonal_grammar import scale_spell


def validate_surface_tones(source, plan, metric):
    rows = [(e, i, member) for e in plan.get('episodes', ())
            for i, member in enumerate(e['members'])
            if 'surface_kind' in member or 'surface_pitch' in member]
    if not rows:
        return set()
    require(plan['selection'].get('surface_policy') == 'tonal_steps'
            and plan['selection'].get('tonal_context'), 'PHRASE_SURFACE_AUTHORITY')
    voices = {v['voice_id']: v for v in source['voices']}
    parts = {p['part_id']: p for p in source['parts']}
    events = {(e['voice_id'], e['measure_index'], q(e['onset'])): e for e in source['events']}
    arrivals = {r['note_ids'][-1] for r in source['relations'] if r['kind'] == 'tie'}
    surface_ids = set()
    for episode, i, member in rows:
        kind, pitch = member.get('surface_kind'), member.get('surface_pitch')
        members, voice = episode['members'], episode['voice_id']
        require(episode['relation'] == 'independent' and 0 < i < len(members)-1
                and kind in ('passing', 'neighbor') and type(pitch) is int,
                'PHRASE_SURFACE_MEMBER')
        left, middle, right = members[i-1:i+2]
        bar = middle['measure_index']
        require(left['measure_index'] == bar == right['measure_index']
                and all('surface_kind' not in m for m in (left, right))
                and all(q(middle['onset']) != start for start, _ in metric[bar-1].group_intervals),
                'PHRASE_SURFACE_WEAK_BETWEEN_ANCHORS')
        if voice not in voices:
            require((source.get('view_projection') or {}).get('kind') == 'part_view',
                    'PHRASE_SURFACE_VOICE')
            continue
        played = [events.get((voice, bar, q(m['onset']))) for m in (left, middle, right)]
        require(all(e and len(e['notes']) == 1 and e['notes'][0]['note_id'] not in arrivals
                    for e in played), 'PHRASE_SURFACE_FRESH_ATTACKS')
        require(all(q(a['onset'])+q(a['duration']) == q(b['onset']) for a,b in zip(played, played[1:])),
                'PHRASE_SURFACE_CONTIGUOUS_TIME')
        notes = [e['notes'][0] for e in played]
        before, actual, after = [n['sounding_midi'] for n in notes]
        require(actual == pitch and ((before == after and kind == 'neighbor')
            or (before < actual < after or after < actual < before) and kind == 'passing'),
            'PHRASE_SURFACE_PERFORMED_FUNCTION')
        key = tonal_context_at(plan, bar)
        part = parts[voices[voice]['part_id']]
        degrees = [7*n['written_pitch']['octave']+'cdefgab'.index(n['written_pitch']['step'])
                   + part['transposition_diatonic'] for n in notes]
        for j in (0, 1):
            up = notes[j+1]['sounding_midi'] > notes[j]['sounding_midi']
            require(degrees[j+1]-degrees[j] == (1 if up else -1)
                and all(scale_spell(degrees[k], *key, up)[0] == notes[k]['sounding_midi']
                        for k in (j, j+1)), 'PHRASE_SURFACE_DIATONIC_RESOLUTION')
        active = [f['pitch_classes'] for f in plan['fields'] if f['start_measure'] <= bar <= f['end_measure']]
        active.extend(h['pitch_classes'] for h in plan.get('harmonic_intervals', ())
                      if h['measure_index'] == bar and q(h['onset']) <= q(middle['onset']) <
                      q(h['onset'])+q(h['duration']))
        require(all(before % 12 in pcs and after % 12 in pcs and actual % 12 not in pcs for pcs in active),
                'PHRASE_SURFACE_STRUCTURAL_HARMONY')
        require(notes[1]['note_id'] not in surface_ids, 'PHRASE_SURFACE_ONE_OWNER')
        surface_ids.add(notes[1]['note_id'])
    return surface_ids
