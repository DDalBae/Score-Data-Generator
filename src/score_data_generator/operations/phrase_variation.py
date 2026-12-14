"""Small observations of actual phrase rhythm, contour and voice activity."""
from fractions import Fraction
from score_data_generator.contracts import canonical_sha256


def _ratio(value):
    return Fraction(value['numerator'], value['denominator'])


def source_variation(source):
    from score_data_generator.notation.phrase_variation import resolve
    from .music_complexity import source_complexity
    policy = source['grammar_plan']['policy']
    plan = resolve(source['seed'], policy['phrase_variation'], controlled=source.get('score_variation', {}).get('policy'))
    voices = []
    for voice in source['voices']:
        bars = []
        for number in range(1, 9):
            events = sorted((e for e in source['events'] if e['voice_id'] == voice['voice_id'] and e['measure_index'] == number), key=lambda e: _ratio(e['onset']))
            beam_ids = list(dict.fromkeys(e['beam_group_id'] for e in events if e['beam_group_id']))
            tuplet_ids = list(dict.fromkeys(e['tuplet_group_id'] for e in events if e['tuplet_group_id']))
            rhythm = [[e['onset'], e['duration'], e['notated_duration'], bool(e['notes']),
                beam_ids.index(e['beam_group_id']) if e['beam_group_id'] else None,
                tuplet_ids.index(e['tuplet_group_id']) if e['tuplet_group_id'] else None] for e in events]
            pitches = [e['notes'][-1]['sounding_midi'] for e in events if e['notes']]
            duration = _ratio(source['measures'][number - 1]['duration'])
            fast = sum((_ratio(e['duration']) for e in events if e['notes'] and e['notated_duration']['base'] >= 32), Fraction())
            bars.append({'measure_index': number, 'rhythm_signature': canonical_sha256(rhythm),
                'absolute_pitch_signature':canonical_sha256([[n['sounding_midi'] for n in e['notes']] for e in events]),
                'contour': [b-a for a,b in zip(pitches,pitches[1:])],
                'pitched_event_count': len(pitches), 'rest_event_count': sum(not e['notes'] for e in events),
                'fast_time_fraction': [int((fast/duration).numerator), int((fast/duration).denominator)]})
        ev = sorted((e for e in source['events'] if e['voice_id'] == voice['voice_id']), key=lambda e:(e['measure_index'],_ratio(e['onset'])))
        voices.append({'voice_id':voice['voice_id'],'part_id':voice['part_id'],'role':voice['role'], 'bars':bars,
            'rhythm_signature_count':len({b['rhythm_signature'] for b in bars}),
            'contour_signature_count':len({tuple(b['contour']) for b in bars}),
            'absolute_pitch_signature_count':len({b['absolute_pitch_signature'] for b in bars}),
            'rest_reentry':any(not a['notes'] and bool(b['notes']) for a,b in zip(ev,ev[1:]))})
    sections=[]
    for section in plan['sections']:
        activity=[[v['voice_id'],[(b['pitched_event_count'],b['rest_event_count']) for b in v['bars']
            if section['start_measure']<=b['measure_index']<=section['end_measure']]] for v in voices]
        sections.append({**section,'activity_signature':canonical_sha256(activity)})
    return {'plan':plan,'voices':voices,'sections':sections,
        'distinct_activity_sections':len({s['activity_signature'] for s in sections}),
        'complexity':source_complexity(source),'independent_compositions':'NOT_COMPUTED',
        'exact_ink_overlap':'NOT_COMPUTED','playability':'NOT_COMPUTED'}


def require_cohort_witness(source):
    """The approved finite cohort witness is separate from universal validity."""
    result=source_variation(source)
    def require(ok,code):
        if not ok:raise ValueError('PHRASE_COHORT_'+code)
    require(result['distinct_activity_sections']>=2,'ACTIVITY_SECTIONS')
    require(any(s['reference_section'] is not None for s in result['sections']),'FORMAL_REUSE')
    piano=source['family']=='piano_grand_staff'
    if piano:
        melody=next(v for v in result['voices'] if v['role']=='melody')
        motion=next(v for v in result['voices'] if v['role']=='broken_chord')
        require(melody['rhythm_signature_count']>=3 and motion['rhythm_signature_count']>=3,'PIANO_RHYTHMS')
        inner=next((v for v in result['voices'] if v['role']=='support'),None)
        if inner:
            bass=next(v for v in result['voices'] if v['role']=='bass')
            require(any(a['rhythm_signature']!=b['rhythm_signature'] for a,b in zip(bass['bars'],inner['bars'])),'BASS_INNER_DIFFERENCE')
        poly=source['polyphony']['policy'];complexity=result['complexity']
        if poly['partial_ties']:
            require(bool(complexity['partial_tied_chord_events']) and any(len(e['notes'])==4 for e in source['events']),'PARTIAL_TIE_FRESH_LEAVES')
        if poly['texture']=='cross_staff_run':
            require(bool(complexity['cross_staff_events']) and bool(complexity['cross_staff_same_voice_beams'])
                and complexity['density']['complete_tuplet_ratio_counts'].get('3:2',0)>0,'CROSS_STAFF_TUPLET')
        if poly['climax_64']:
            burst=[e for e in source['events'] if e['notated_duration']['base']==64]
            require(len({e['measure_index'] for e in burst})==1 and 0<sum((_ratio(e['duration']) for e in burst),Fraction())<=Fraction(1,4)
                and any(c['kind']=='pedal' for c in source['notation_controls']),'BURST_PEDAL')
        if result['plan']['form']=='build_release':
            build=sum((Fraction(*b['fast_time_fraction']) for b in motion['bars'][3:5]),Fraction())/2
            release=sum((Fraction(*b['fast_time_fraction']) for b in motion['bars'][5:8]),Fraction())/3
            require(release<build,'RELEASE_FAST_FRACTION')
    else:
        require(all(v['rhythm_signature_count']>=3 and v['rest_reentry'] for v in result['voices']),'PART_RHYTHMS_REENTRY')
        require(any(len({v['bars'][n]['rhythm_signature'] for v in result['voices']})==len(result['voices']) for n in range(8)),'PART_ACTIVITY_DIFFERENCE')
    return result
