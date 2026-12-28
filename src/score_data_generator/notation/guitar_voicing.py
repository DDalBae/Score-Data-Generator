"""Finite guitar chord shapes realized against one declared string setup.

Voicings describe possible chord realizations, not a unique rhythmic performance.
No engine, renderer, filesystem, or test helper is imported by this owner.
"""
from dataclasses import dataclass
from functools import lru_cache

POLICY = 'guitar-harmony-voicing-v1'
EXTENDED_POLICY = 'guitar-harmony-voicing-v2'
PROCEDURAL_POLICY = 'guitar-harmony-voicing-v3'
PROCEDURAL_TUPLE_LIMIT = 100_000
PROCEDURAL_DOMAIN_LIMIT = 4096
PROCEDURAL_GRAPH_STATES = 32_768
PROCEDURAL_GRAPH_EDGES = 8_000_000
_EXTENDED_PROTOTYPES = (
    ('Cdim', 0, (None, 3, 4, 5, 4, None)),
    ('Cdim7', 0, (None, 3, 4, 2, 4, None)),
    ('Cm7b5', 0, (None, 3, 4, 3, 4, None)),
    ('Caug', 0, (None, 3, 2, 1, 1, 0)),
)
# Every prototype is low string -> high string. The public TAB convention is
# high string 1; that conversion is explicit at the candidate boundary.
_PROTOTYPES = (
    ('C',0,(None,3,2,0,1,0)), ('G',7,(3,2,0,0,0,3)),
    ('D',2,(None,None,0,2,3,2)), ('A',9,(None,0,2,2,2,0)),
    ('E',4,(0,2,2,1,0,0)), ('F',5,(1,3,3,2,1,1)),
    ('Am',9,(None,0,2,2,1,0)), ('Em',4,(0,2,2,0,0,0)),
    ('Dm',2,(None,None,0,2,3,1)), ('Cm',0,(None,3,5,5,4,3)),
    ('E7',4,(0,2,0,1,0,0)), ('A7',9,(None,0,2,0,2,0)),
    ('C7',0,(None,3,2,3,1,0)), ('D7',2,(None,None,0,2,1,2)),
    ('Emaj7',4,(0,2,1,1,0,0)), ('Amaj7',9,(None,0,2,1,2,0)),
    ('Cmaj7',0,(None,3,2,0,0,0)), ('Dmaj7',2,(None,None,0,2,2,2)),
    ('Em7',4,(0,2,0,0,0,0)), ('Am7',9,(None,0,2,0,1,0)),
    ('Dm7',2,(None,None,0,2,1,1)),
    ('Esus4',4,(0,2,2,2,0,0)), ('Asus4',9,(None,0,2,2,3,0)),
    ('Dsus4',2,(None,None,0,2,3,3)), ('Asus2',9,(None,0,2,2,0,0)),
    ('Dsus2',2,(None,None,0,2,3,0)),
    ('Cadd9',0,(None,3,2,0,3,0)), ('Gadd9',7,(3,0,0,0,0,3)),
    ('A7b5',9,(None,0,1,0,2,None)),
    ('C/E',0,(0,3,2,0,1,0)), ('A/E',9,(0,0,2,2,2,0)),
)
_PITCH = dict(zip('cdefgab',(0,2,4,5,7,9,11)))
_QUALITY = {'major','minor','dominant7','major7','minor7','sus2','sus4'}


@dataclass(frozen=True, slots=True)
class Voicing:
    string_frets: tuple[int | None, ...]
    sounding_midi: tuple[int | None, ...]
    finger_numbers: tuple[int | None, ...]
    barres: tuple[tuple[int,int,int], ...]
    first_fret: int
    prototype: str
    shift: int


def _pc(step, alter=0):
    if type(step) is not str or step.lower() not in _PITCH or type(alter) is not int or abs(alter)>2:
        raise ValueError('GUITAR_HARMONY_SPELLING')
    return (_PITCH[step.lower()]+alter)%12


def recipe(harmony, *, algorithm=POLICY):
    from .structured_harmony import normalize_recipe, recipe_tones
    kind=harmony.get('harmony_kind','chord')
    value={'kind':kind,'quality':harmony['quality'],'degrees':harmony.get('degrees',[])}
    value=normalize_recipe(value,policy_id='structured-harmony-timeline-v1')
    if kind=='no_chord': return value,()
    if algorithm not in (POLICY, EXTENDED_POLICY, PROCEDURAL_POLICY):
        raise ValueError('GUITAR_CHART_ALGORITHM')
    qualities = _QUALITY | ({'diminished', 'diminished7', 'half_diminished7', 'augmented'}
        if algorithm in (EXTENDED_POLICY, PROCEDURAL_POLICY) else set())
    if value['quality'] not in qualities or any(
        not (o['operation']=='add' and o['degree']==9 and o['alteration']==0
             or o['operation']=='alter' and o['degree']==5 and o['alteration']==-1
                and value['quality']=='dominant7'
             or o['operation']=='omit' and o['degree']==5)
        for o in value['degrees']):
        raise ValueError('GUITAR_CHART_UNSUPPORTED_RECIPE')
    return value,recipe_tones(value,policy_id='structured-harmony-timeline-v1')


def _fingerings(frets):
    pressed=[(i+1,f) for i,f in enumerate(frets) if f]
    if not pressed:return (tuple(None for _ in frets),()),
    # A barre may cover a higher fretted leaf, but never an open/muted string.
    bars=[None]
    for fret in sorted({f for _,f in pressed}):
        same=[n for n,f in pressed if f==fret]
        for a in same:
            for b in same:
                if a<b and all(frets[n-1] is not None and frets[n-1]>=fret for n in range(a,b+1)):
                    bars.append((a,b,fret))
    result=[]
    for bar in bars:
        units=[]
        remaining=pressed
        if bar is not None:
            members=tuple(n for n,f in pressed if bar[0]<=n<=bar[1] and f==bar[2])
            units.append((bar[2],members))
            remaining=[(n,f) for n,f in pressed if n not in members]
        units.extend((f,(n,)) for n,f in remaining)
        units.sort(key=lambda x:(x[0],x[1]))
        if len(units)>4:continue
        mapping={n:i+1 for i,(_,members) in enumerate(units) for n in members}
        result.append((tuple(mapping.get(n) for n in range(1,7)),(() if bar is None else (bar,))))
    return tuple(sorted(set(result),key=repr))


def validate_voicing(harmony, setup, row, *, optional_fifth=False, algorithm=POLICY):
    validate_setup(setup)
    _,tones=recipe(harmony, algorithm=algorithm)
    if not tones:
        if row is not None:raise ValueError('GUITAR_NC_HAS_NO_VOICING')
        return
    if row is None:raise ValueError('GUITAR_CHART_REQUIRED_VOICING')
    frets=tuple(row['string_frets'])
    if len(frets)!=6 or any(f is not None and (type(f) is not int or not 0<=f<=setup['max_fret']) for f in frets):
        raise ValueError('GUITAR_CHART_FRET_DOMAIN')
    pitches=tuple(None if f is None else setup['open_midi'][i]+setup['capo_fret']+f for i,f in enumerate(frets))
    root=_pc(harmony['root_step'],harmony['root_alter'])
    required={(root+interval)%12 for degree,interval in tones if degree!=5 or not optional_fifth}
    allowed={(root+interval)%12 for _,interval in tones}
    actual={p%12 for p in pitches if p is not None}
    bass=_pc(harmony.get('bass_step') or harmony['root_step'],
        harmony.get('bass_alter',0) if harmony.get('bass_step') else harmony['root_alter'])
    sounding=[p for p in pitches if p is not None]
    positive=[f for f in frets if f]
    if algorithm == PROCEDURAL_POLICY:
        active=[i for i,f in enumerate(frets) if f is not None]
        if (not 2<=len(active)<=6 or active!=list(range(active[0],active[-1]+1))
                or row['prototype']!=f'finite-string-block:{active[0]+1}-{active[-1]+1}'
                or row['shift']!=0):
            raise ValueError('GUITAR_CHART_PROCEDURAL_BLOCK_AUTHORITY')
    if (not required<=actual<=allowed or not sounding or min(sounding)%12!=bass
            or positive and max(positive)-min(positive)>4
            or tuple(row['sounding_midi'])!=pitches
            or (tuple(row['finger_numbers']),tuple(map(tuple,row['barres']))) not in _fingerings(frets)
            or row['first_fret']!=max(1,min(positive,default=1))):
        raise ValueError('GUITAR_CHART_VOICING_PITCH_BASS_FINGER_OR_DIAGRAM')


@lru_cache(maxsize=256)
def _domain_cached(key):
    import json
    from dataclasses import asdict
    version,harmony,setup,optional,limits=json.loads(key)
    if version not in (POLICY, EXTENDED_POLICY):raise ValueError('GUITAR_CHART_ALGORITHM')
    _,tones=recipe(harmony, algorithm=version)
    if not tones:return (None,)
    root=_pc(harmony['root_step'],harmony['root_alter'])
    result={}
    # A bounded upper-string subset may remove low strings, but recipe/bass
    # checks still require every mandatory tone and the actual lowest pitch.
    # This enumerates four masks per known shape, never arbitrary fret tuples.
    prototypes=[(name+('' if cut==0 else ':upper'+str(6-cut)),root,
        tuple(None if i<cut else f for i,f in enumerate(low)))
        for name,root,low in (_PROTOTYPES + (_EXTENDED_PROTOTYPES if version == EXTENDED_POLICY else ())) for cut in range(4)]
    for name,prototype_root,low in prototypes:
        for shift in range(13):
            if (prototype_root+shift+setup['capo_fret'])%12!=root:continue
            frets=tuple(None if f is None else f+shift for f in reversed(low))
            if max((f for f in frets if f is not None),default=0)>setup['max_fret']:continue
            pitches=tuple(None if f is None else setup['open_midi'][i]+setup['capo_fret']+f for i,f in enumerate(frets))
            for fingers,barres in _fingerings(frets):
                row=Voicing(frets,pitches,fingers,barres,max(1,min((f for f in frets if f),default=1)),name,shift)
                try:validate_voicing(harmony,setup,asdict(row),optional_fifth=optional,algorithm=version)
                except ValueError:continue
                if limits is not None and any(p is not None and not limits[0]<=p<=limits[1] for p in pitches):continue
                identity=(frets,fingers,barres)
                result.setdefault(identity,row)
    if not result:
        # Keep the stable exception type/code. A note preserves the exact finite
        # domain input for diagnostics; it is not permission to substitute music.
        error=ValueError('GUITAR_CHART_NO_LEGAL_FINITE_SHAPE')
        error.add_note('GUITAR_FINITE_DOMAIN_CONTEXT '+json.dumps(dict(
            algorithm=version,harmony=harmony,setup=setup,optional_fifth=optional,
            sounding_range=limits,base_prototype_count=len(_PROTOTYPES)+(
                len(_EXTENDED_PROTOTYPES) if version==EXTENDED_POLICY else 0),
            lower_string_cuts=4,transpose_semitones=list(range(13)),
            legal_candidate_count=0),sort_keys=True,separators=(',',':')))
        raise error
    return tuple(sorted(result.values(),key=lambda r:(r.string_frets.__repr__(),r.finger_numbers.__repr__(),r.prototype)))


def _procedural_failure(code, harmony, setup, optional, limits, **counts):
    import json
    error=ValueError(code)
    error.add_note('GUITAR_FINITE_DOMAIN_CONTEXT '+json.dumps(dict(
        algorithm=PROCEDURAL_POLICY,harmony=harmony,setup=setup,
        optional_fifth=optional,sounding_range=limits,
        declared_domain='contiguous_played_string_blocks_2_to_6',
        tuple_limit=PROCEDURAL_TUPLE_LIMIT,domain_limit=PROCEDURAL_DOMAIN_LIMIT,
        **counts),sort_keys=True,separators=(',',':')))
    return error


@lru_cache(maxsize=16)
def _procedural_domain_cached(key):
    """Complete finite fret domains; never truncate a valid candidate set.

    The v3 model permits a contiguous block of 2..6 sounding strings with the
    other strings muted. It is not an exhaustive model of physical guitar
    playing. Existing full-recipe, actual bass and fingering rules still own
    legality. Exceeding a storage/work bound rejects without a partial result.
    """
    import json
    from itertools import product
    from math import prod
    from dataclasses import asdict
    version,harmony,setup,optional,limits=json.loads(key)
    if version!=PROCEDURAL_POLICY:raise ValueError('GUITAR_CHART_ALGORITHM')
    _,tones=recipe(harmony,algorithm=version)
    if not tones:return (None,)
    root=_pc(harmony['root_step'],harmony['root_alter'])
    allowed={(root+interval)%12 for _,interval in tones}
    required={(root+interval)%12 for degree,interval in tones if degree!=5 or not optional}
    bass=_pc(harmony.get('bass_step') or harmony['root_step'],
        harmony.get('bass_alter',0) if harmony.get('bass_step') else harmony['root_alter'])
    options=tuple(tuple(f for f in range(setup['max_fret']+1)
        if (base+setup['capo_fret']+f)%12 in allowed and
        (limits is None or limits[0]<=base+setup['capo_fret']+f<=limits[1]))
        for base in setup['open_midi'])
    blocks=tuple((lo,hi) for lo in range(5) for hi in range(lo+2,7))
    tuple_count=sum(prod(len(options[i]) for i in range(lo,hi)) for lo,hi in blocks)
    if tuple_count>PROCEDURAL_TUPLE_LIMIT:
        raise _procedural_failure('GUITAR_CHART_PROCEDURAL_WORK_BUDGET_EXHAUSTED',
            harmony,setup,optional,limits,declared_tuple_count=tuple_count)
    result={}
    for lo,hi in blocks:
        for played in product(*options[lo:hi]):
            frets=(None,)*lo+played+(None,)*(6-hi)
            pitches=tuple(None if f is None else setup['open_midi'][i]+setup['capo_fret']+f
                for i,f in enumerate(frets))
            sounding=[p for p in pitches if p is not None]
            positive=[f for f in played if f]
            if (not required<={p%12 for p in sounding} or min(sounding)%12!=bass
                    or positive and max(positive)-min(positive)>4):
                continue
            for fingers,barres in _fingerings(frets):
                row=Voicing(frets,pitches,fingers,barres,max(1,min(positive,default=1)),
                    f'finite-string-block:{lo+1}-{hi}',0)
                validate_voicing(harmony,setup,asdict(row),optional_fifth=optional,algorithm=version)
                result.setdefault((frets,fingers,barres),row)
                if len(result)>PROCEDURAL_DOMAIN_LIMIT:
                    raise _procedural_failure('GUITAR_CHART_PROCEDURAL_DOMAIN_BUDGET_EXHAUSTED',
                        harmony,setup,optional,limits,declared_tuple_count=tuple_count,
                        legal_candidate_count_at_stop=len(result))
    if not result:
        raise _procedural_failure('GUITAR_CHART_NO_LEGAL_FINITE_SHAPE',harmony,setup,optional,limits,
            declared_tuple_count=tuple_count,legal_candidate_count=0)
    return tuple(sorted(result.values(),key=lambda r:(r.string_frets.__repr__(),r.finger_numbers.__repr__(),r.prototype)))

def candidates(harmony, setup, *, optional_fifth=False, sounding_range=None, algorithm=POLICY):
    import json
    if type(optional_fifth) is not bool:raise ValueError('GUITAR_CHART_OPTIONAL_FIFTH')
    # Full meaning/setup/constraints/version bind the cache; no source ID/title
    # participates in the deterministic legal domain.
    validate_setup(setup)
    key=json.dumps([algorithm,harmony,setup,optional_fifth,sounding_range],sort_keys=True,separators=(',',':'))
    if algorithm==PROCEDURAL_POLICY:
        if sounding_range is not None and (type(sounding_range) not in (list,tuple)
                or len(sounding_range)!=2 or any(type(v) is not int for v in sounding_range)
                or sounding_range[0]>sounding_range[1]):
            raise ValueError('GUITAR_CHART_PROCEDURAL_REGISTER_DOMAIN')
        return _procedural_domain_cached(key)
    return _domain_cached(key)


def movement(a,b):
    if a is None or b is None:return 0
    return sum(abs(x-y) if x is not None and y is not None else 2 if (x is None)!=(y is None) else 0
        for x,y in zip(a.string_frets,b.string_frets))


def printed_chord_domain(domain):
    """One printed leaf per fretted string needs unique sounding keys.

    A shape may double a pitch on two courses for a diagram or a partly
    arpeggiated attack. Only the complete simultaneous chart projects every
    string to a separate head. Filter its transitions before path selection.
    """
    def distinct(v):
        pitches = [n for n in v.sounding_midi if n is not None]
        return len(pitches) == len(set(pitches))
    rows = tuple(v for v in domain if v is None or distinct(v))
    if not rows:
        raise ValueError('GUITAR_CHART_NO_DISTINCT_FULL_ATTACK')
    return rows


def choose_path(harmonies,setup,*,optional_fifth=False,sounding_range=None,sounding_ranges=None,algorithm=POLICY,
                full_attack=False):
    """Exact DP over finite declared shapes. This is not the MC1 music optimizer."""
    ranges=[sounding_range]*len(harmonies) if sounding_ranges is None else sounding_ranges
    if len(ranges)!=len(harmonies):raise ValueError('GUITAR_CHART_REGISTER_WINDOW_COUNT')
    if algorithm==PROCEDURAL_POLICY:
        domains=[];states=0;edges=0
        for h,limits in zip(harmonies,ranges,strict=True):
            domain=candidates(h,setup,optional_fifth=optional_fifth,sounding_range=limits,algorithm=algorithm)
            if full_attack:
                domain=printed_chord_domain(domain)
            states+=len(domain)
            edges+=len(domains[-1])*len(domain) if domains else 0
            if states>PROCEDURAL_GRAPH_STATES or edges>PROCEDURAL_GRAPH_EDGES:
                raise _procedural_failure('GUITAR_CHART_PROCEDURAL_GRAPH_BUDGET_EXHAUSTED',
                    h,setup,optional_fifth,limits,states=states,edges=edges,
                    state_limit=PROCEDURAL_GRAPH_STATES,edge_limit=PROCEDURAL_GRAPH_EDGES)
            domains.append(domain)
    else:
        domains=[candidates(h,setup,optional_fifth=optional_fifth,sounding_range=limits,algorithm=algorithm) for h,limits in zip(harmonies,ranges,strict=True)]
        if full_attack:
            domains=[printed_chord_domain(domain) for domain in domains]
    if not domains:return (),0
    costs=[(sum(f or 0 for f in v.string_frets) if v else 0,(i,)) for i,v in enumerate(domains[0])]
    for previous,current in zip(domains,domains[1:]):
        following=[]
        for i,v in enumerate(current):
            following.append(min((cost+movement(previous[j],v),path+(i,)) for j,(cost,path) in enumerate(costs)))
        costs=following
    total,path=min(costs)
    return tuple(domain[i] for domain,i in zip(domains,path)),total


def validate_setup(setup):
    required={'part_id','instrument_id','open_midi','capo_fret','max_fret',
        'string_numbering','course_numbering','line_numbering','rhythm_policy'}
    tuning=setup.get('open_midi')
    if (set(setup)!=required or setup['instrument_id']!='guitar'
        or type(tuning) not in (list,tuple) or len(tuning)!=6
        or any(type(n) is not int or abs(n-b)>2 for n,b in zip(tuning,(64,59,55,50,45,40)))
        or any(a<=b for a,b in zip(tuning,tuning[1:]))
        or type(setup['capo_fret']) is not int or not 0<=setup['capo_fret']<=5
        or type(setup['max_fret']) is not int or not 5<=setup['max_fret']<=12
        or setup['string_numbering']!='highest_string_is_1'
        or setup['course_numbering']!='same_as_string' or setup['line_numbering']!='top_line_is_1'
        or setup['rhythm_policy']!='native_tab_group_duration_stems_rests_v1'):
        raise ValueError('GUITAR_CHART_SETUP')
