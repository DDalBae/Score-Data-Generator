"""Independent groove, hit, initial-time and public-selection validation."""
from score_data_generator.contracts.score_schema import score_profile
from fractions import Fraction
from .contract import require
from score_data_generator.notation.percussion_groove import POLICY, plan


def validate_source(source, pattern=None, time_controls=None):
    value = source.get('percussion_groove')
    if value is None:
        require(pattern is None or pattern.get('policy_id') != POLICY, 'GROOVE_SELECTION_MISSING')
        require(not source.get('time_controls') or score_profile(source) != 'unpitched',
            'GROOVE_UNSELECTED_TIME')
        return
    require(score_profile(source) == 'unpitched' and source['family'] == 'drumset'
        and len(source['parts']) == len(source['staves']) == 1
        and source['parts'][0]['part_id'] == 'part_1' and source['staves'][0]['staff_id'] == 'staff_1'
        and source['staves'][0]['line_count'] == 5
        and [(v['voice_id'],v['number'],v['role'],v['semantic_staff_id']) for v in source['voices']]
            == [('voice_1_1',1,'cymbal_snare','staff_1'),('voice_1_2',2,'kick_rhythm','staff_1')], 'GROOVE_TOPOLOGY')
    require([m['number'] for m in source['measures']] == list(range(1,9)), 'GROOVE_MEASURES')
    spec = {'policy_id': POLICY, 'phrase_distribution': value['phrase_distribution'], 'toms': value['toms'],
        'sticking': False, 'measured_roll': False}
    if 'percussion_grace_plan' in source:spec['grace_plan'] = source['percussion_grace_plan']
    if 'percussion_technique_plan' in source:spec['technique_plan'] = source['percussion_technique_plan']
    if 'exchange' in value:
        spec['phrase_response'] = value['exchange']['policy_id']
    require(pattern is None or spec == pattern, 'GROOVE_REQUEST_SELECTION')
    require(len(source['state_timeline']) == 1, 'GROOVE_STATE_SCOPE')
    state = source['state_timeline'][0]
    meter = (state['meter_count'],state['meter_unit'])
    repeats = source.get('measure_repeats',{}).get('policy')
    expected = plan(source['seed'],spec,meter,repeats,controlled=source.get('score_variation',{}).get('policy'))
    require(value == expected, 'GROOVE_PLAN_REPLAY')
    events = source['events'];seen=[]
    for bar in expected['bars']:
        actual = [e for e in events if e['measure_index'] == bar['measure_index'] and e['voice_id'] == bar['voice_id']]
        require(len(actual)==len(bar['cells']), 'GROOVE_CELL_MEMBERSHIP')
        cursor = Fraction()
        for event, cell in zip(actual,bar['cells'],strict=True):
            require(event['semantic_staff_id']==event['display_staff_id']=='staff_1'
                and Fraction(**event['onset'])==cursor and Fraction(**event['duration'])==Fraction(1,cell['base'])
                and event['notated_duration']['base']==cell['base'] and event['notated_duration']['dots']==0
                and [n['instrument_id'] for n in event['notes']]==cell['instruments']
                and event['kind']==('rest' if not cell['instruments'] else 'chord' if len(cell['instruments'])>1 else 'note'),
                'GROOVE_ACTUAL_CELL_REPLAY')
            names=cell['instruments']
            require(len(names)==len(set(names)) and not {'open_hi_hat','closed_hi_hat'}<=set(names)
                and (names in ([],['kick']) if bar['voice_id']=='voice_1_2' else len(names)<=2 and 'kick' not in names),
                'GROOVE_SIMULTANEOUS_SURFACE')
            cursor+=Fraction(**event['duration']);seen.append(event['event_id'])
        require(cursor==Fraction(*meter), 'GROOVE_EXACT_VOICE_PARTITION')
    require(seen==[e['event_id'] for e in events] and len(seen)==len(set(seen)), 'GROOVE_COMPLETE_EVENTS')
    if 'exchange' in value:
        _validate_exchange(source, value['exchange'])
    _tempo(source,time_controls)
    return {'status':'PASSED','policy_id':POLICY,'voices':2,'events':len(events)}


def _validate_exchange(source, exchange):
    """Reconstruct both actual call/answer phrases and their silent interval."""
    donor, receiver = exchange['donor_voice_id'], exchange['response_voice_id']
    require({donor,receiver} == {'voice_1_1','voice_1_2'} and exchange['transformation'] == 'retrograde',
        'GROOVE_EXCHANGE_OWNERS')
    entry = Fraction(**exchange['response_onset'])
    actual = {voice: [e for e in source['events'] if e['measure_index'] == exchange['measure_index']
        and e['voice_id'] == voice and e['notes']] for voice in (donor,receiver)}
    call, answer = actual[donor], actual[receiver]
    bases = list(exchange['atom_bases'])
    require(len(call) == len(answer) == len(bases) and 2 <= len(call) <= 4
        and [e['notated_duration']['base'] for e in call] == bases
        and [e['notated_duration']['base'] for e in answer] == bases[::-1]
        and bases != bases[::-1], 'GROOVE_EXCHANGE_ACTUAL_MOTIVE')
    release = Fraction(**call[-1]['onset']) + Fraction(**call[-1]['duration'])
    require(Fraction(**call[0]['onset']) == 0 and release < entry == Fraction(**answer[0]['onset']),
        'GROOVE_EXCHANGE_RELEASE_ENTRY')
    k = exchange['accented_atom']
    require(type(k) is int and 0 <= k < len(call), 'GROOVE_EXCHANGE_ACCENT_INDEX')
    expected = {call[k]['event_id']:donor, answer[-1-k]['event_id']:receiver}
    bar_ids = {e['event_id'] for e in source['events'] if e['measure_index'] == exchange['measure_index']}
    accents = [c for c in source['notation_controls'] if c['kind'] == 'articulation'
        and c['value'] == 'accent' and any(t in bar_ids for t in c['event_ids'])]
    require(len(accents) == 2 and all(c['staff_id']=='staff_1' and not c['note_ids']
        and len(c['event_ids'])==1 for c in accents)
        and {c['event_ids'][0]:c['voice_id'] for c in accents} == expected, 'GROOVE_EXCHANGE_ACCENT_OWNERS')


def _tempo(source, request=None):
    controls=source.get('time_controls')
    require(type(controls) is list and len(controls)==1, 'GROOVE_INITIAL_TEMPO')
    row=controls[0]
    from .metronome import validate_source as validate_control
    validate_control(row,True)
    require(row['control_id']==f"time_{source['score_id']}_001" and row['kind']=='tempo'
        and row['anchor']=={'kind':'musical_time','staff_id':'staff_1','part_id':'part_1',
            'measure_index':1,'onset':{'numerator':0,'denominator':1}}
        and row['scope']=='global' and row['placement']=='above' and row['display_policy']=='native_metrend_beat_glyph_v2'
        and type(row['metronome_bpm']) is int and 40<=row['metronome_bpm']<=200
        and (row['beat_unit'],row['beat_dots']) in {(4,0),(8,0),(4,1)}
        and row['metronome_quarter_bpm']==(row['metronome_bpm'] if (row['beat_unit'],row['beat_dots'])==(4,0) else None),
        'GROOVE_TEMPO_SOURCE')
    if request is not None:
        require(request==[{'kind':'tempo','text':row['text'],'measure_index':1,'onset':[0,1],
            'scope':'global','part_id':None,'placement':'above','bpm':row['metronome_bpm'],
            'beat_unit':row['beat_unit'],'beat_dots':row['beat_dots']}], 'GROOVE_REQUEST_TEMPO')


def validate_time_links(source, visual, alignment, *, page_policy=None):
    """Use shared time fragment/frame checks without inventing grouped topology."""
    from .grouped_graph import _paired_rows,_fragments
    page=set(alignment['event_ids']);events={e['event_id']:e for e in source['events']}
    measures={events[e]['measure_index'] for e in page}
    controls={c['control_id']:c for c in source['time_controls'] if c['anchor']['measure_index'] in measures}
    rows=_paired_rows(visual,alignment,'time_controls','control_id',controls)
    fragments=set()
    for identity,row in rows.items():
        control=controls[identity]
        require(all(row.get(k)==v for k,v in control.items()) and row.get('source_alignment')=='PASSED', 'GROOVE_TIME_BINDING')
        for fragment in _fragments(row,visual,fragments):
            require(fragment['source_svg_id']==identity and fragment['measure_id']==source['measures'][0]['measure_id']
                and fragment['geometry']['kind']!='NOT_COMPUTED', 'GROOVE_TIME_FRAGMENT')
    from .metronome import validate_metronomes
    validate_metronomes(source, visual, page_policy=page_policy)
