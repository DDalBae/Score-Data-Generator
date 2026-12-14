"""Explicit full-bar silence inside the existing automatic part rhythm owner."""
from copy import deepcopy

POLICY = 'part-silence-windows-v1'

def normalize(value, *, part_ids=None, measure_count=8):
    if (type(value) is not dict or set(value) != {'policy_id','windows'}
            or value['policy_id'] != POLICY or type(value['windows']) is not list
            or not 1 <= len(value['windows']) <= 8 or measure_count != 8):
        raise ValueError('PART_SILENCE_FIELDS')
    seen=set()
    for row in value['windows']:
        if (type(row) is not dict or set(row) != {'part_id','start_measure','end_measure'}
                or type(row['part_id']) is not str or not row['part_id']
                or part_ids is not None and row['part_id'] not in part_ids
                or any(type(row[k]) is not int for k in ('start_measure','end_measure'))
                or not 1 <= row['start_measure'] <= row['end_measure'] <= measure_count):
            raise ValueError('PART_SILENCE_WINDOW')
        members={(row['part_id'],n) for n in range(row['start_measure'],row['end_measure']+1)}
        if seen & members:raise ValueError('PART_SILENCE_OVERLAP')
        seen.update(members)
    return {'policy_id':POLICY,'windows':sorted(deepcopy(value['windows']),key=lambda r:(r['part_id'],r['start_measure']))}

def selection(value):
    grammar=value.get('grammar',value.get('grammar_plan',{}).get('policy',{}))
    plan=grammar.get('part_rhythm_plan',{})
    return plan.get('silence_windows') if plan.get('policy_id')=='part-rhythm-cells-v2' else None

def bars(value, part_id):
    if value is None:return ()
    value=normalize(value)
    return tuple(n for row in value['windows'] if row['part_id']==part_id
        for n in range(row['start_measure'],row['end_measure']+1))

def tempo_controls(source):
    """Existing global time controls on the explicitly selected silence source."""
    if selection(source) is None:raise ValueError('PART_SILENCE_TEMPO_SELECTION')
    from .tempo_timeline import curve_selected, tempo_controls as timeline_controls
    if curve_selected(source.get('tempo_timeline')):
        return timeline_controls(source)
    controls=[c for c in source['time_controls'] if c['kind']=='tempo']
    from .part_rhythm import initial_control
    rows=[]
    for control in controls:
        anchor=control['anchor'];upper=source['staves'][0]
        if (anchor.get('kind')!='musical_time' or anchor.get('staff_id')!=upper['staff_id']
                or anchor.get('part_id')!=upper['part_id']):raise ValueError('PART_SILENCE_TEMPO_OWNER')
        rows.append({'kind':control['kind'],'scope':control['scope'],'part_id':None,
            'placement':control['placement'],'text':control['text'],
            'measure_index':anchor['measure_index'],'onset':[anchor['onset']['numerator'],anchor['onset']['denominator']],
            'bpm':control['metronome_bpm'],'beat_unit':control['beat_unit'],'beat_dots':control['beat_dots']})
    if initial_control(rows,silence=True)!=rows:raise ValueError('PART_SILENCE_TEMPO_VALUES')
    return controls

def require_control_view(source, part_index, *, compressed=False):
    choice=selection(source)
    if (choice is None or source.get('family')!='ensemble_score_bounded' or compressed
            or [p['instrument_id'] for p in source['instrumentation']['parts']]!=['flute','clarinet_bb','cello']
            or type(part_index) is not int or part_index!=2):
        raise ValueError('PART_SILENCE_UNCOMPRESSED_CONTROL_SCOPE')
    normalize(choice,part_ids=[p['part_id'] for p in source['instrumentation']['parts']])
    return f'part_{part_index:03d}_uncompressed'
