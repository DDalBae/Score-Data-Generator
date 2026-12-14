"""Explicit two-leaf string attacks, planned before event materialization."""
from fractions import Fraction
from .instrument_techniques import BOWED_STRINGS


def normalize(rows, parts, measure_count, meter):
    def check(ok, code):
        if not ok:raise ValueError('DOUBLE_STOP_'+code)
    check(type(rows) is list and 1<=len(rows)<=24,'REQUEST_BUDGET')
    result=[];seen=set()
    for raw in rows:
        check(type(raw) is dict and set(raw)<={'part_id','voice_index','measure_index','onset','pitches'},'FIELDS')
        row={'voice_index':1,**raw}
        check(set(row)=={'part_id','voice_index','measure_index','onset','pitches'}
            and parts.get(row['part_id']) in BOWED_STRINGS and type(row['voice_index']) is int
            and 1<=row['voice_index']<=4 and type(row['measure_index']) is int
            and 1<=row['measure_index']<=measure_count,'INSTRUMENT_OR_VOICE')
        onset=row['onset']
        check(type(onset) is list and len(onset)==2 and all(type(n) is int for n in onset) and onset[1]>0,'TIME')
        time=Fraction(*onset);check(0<=time<Fraction(*meter),'TIME')
        check(type(row['pitches']) is list and len(row['pitches'])==2,'TWO_LEAVES')
        for pitch in row['pitches']:
            check(type(pitch) is dict and set(pitch)=={'step','octave','alter'}
                and type(pitch['step']) is str and pitch['step'] in tuple('cdefgab')
                and type(pitch['octave']) is int and 0<=pitch['octave']<=9
                and type(pitch['alter']) is int and -2<=pitch['alter']<=2,'SPELLING')
        check(len({(p['step'],p['octave']) for p in row['pitches']})==2,'DISTINCT_LEAVES')
        key=row['part_id'],row['voice_index'],row['measure_index'],time
        check(key not in seen,'DUPLICATE_TARGET');seen.add(key)
        result.append({**row,'onset':[time.numerator,time.denominator]})
    return sorted(result,key=lambda r:(r['part_id'],r['voice_index'],r['measure_index'],Fraction(*r['onset'])))


def selected_pitches(intent, part, voice, measure, onset):
    rows=intent.get('techniques',{}).get('double_stops',())
    found=[r for r in rows if r['part_id']==part.part_id and r['voice_index']==voice.number
        and r['measure_index']==measure and Fraction(*r['onset'])==onset]
    if not found:return None
    from score_data_generator.core.music_types import WrittenPitch
    from score_data_generator.core.topology import validate_declared_pitch
    pitches=tuple(WrittenPitch(**p) for p in found[0]['pitches'])
    for p in pitches:validate_declared_pitch(part,p.midi,p.midi+part.transposition_semitones)
    return tuple(sorted(pitches,key=lambda p:p.midi))
