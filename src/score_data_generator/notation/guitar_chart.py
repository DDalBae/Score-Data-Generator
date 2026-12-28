"""Harmony-owned chart annotations on the shared six-string guitar model."""
from dataclasses import dataclass, field
from copy import deepcopy
from fractions import Fraction
from .guitar_realization import ChartAttack, GuitarPhraseGoal, GuitarGoalAllocation

POLICY='guitar-harmony-chart-v1'
EXTENDED_POLICY='guitar-harmony-chart-v2'
PROCEDURAL_POLICY='guitar-harmony-chart-v3'
REALIZATION_POLICY='guitar-harmony-chart-v4'
REGISTER_POLICY='harmony-feasible-register-v1'


@dataclass(frozen=True,slots=True)
class ChartPresentation:
    label_mode:str
    diagram_measures:tuple[int,...]


@dataclass(frozen=True,slots=True)
class ChartPolicy:
    policy_id:str
    kind:str
    part_id:str
    diagram_measures:tuple[int,...]
    label_mode:str
    optional_fifth:bool
    register_selection:str|None=field(default=None,metadata={'omit_none':True})
    surface_realization:str|None=field(default=None,metadata={'omit_none':True})
    event_realization:str|None=field(default=None,metadata={'omit_none':True})
    joint_selection:str|None=field(default=None,metadata={'omit_none':True})


@dataclass(frozen=True,slots=True)
class JointComponent:
    harmony_ids:tuple[str,...]
    candidate_bindings:int
    legal_bindings:int
    work_units:int
    objective_cost:int


@dataclass(frozen=True,slots=True)
class JointComputationCounts:
    prepared_triplet_enumerations:int=0
    domain_computes:int=0
    domain_cache_hits:int=0
    finger_computes:int=0
    finger_cache_hits:int=0
    harmony_computes:int=0
    harmony_cache_hits:int=0
    phrase_computes:int=0
    phrase_cache_hits:int=0
    harmonic_context_computes:int=0
    harmonic_context_cache_hits:int=0


@dataclass(frozen=True,slots=True)
class JointAllocation:
    algorithm:str
    objective:str
    base_structural_cost:int
    structural_cost:int
    candidate_bindings:int
    work_units:int
    components:tuple[JointComponent,...]
    work_measure:str
    logical_work_units:int
    computation_counts:JointComputationCounts


@dataclass(frozen=True,slots=True)
class ChartVoicing:
    harmony_id:str
    string_frets:tuple[int|None,...]
    sounding_midi:tuple[int|None,...]
    finger_numbers:tuple[int|None,...]
    barres:tuple[tuple[int,int,int],...]
    first_fret:int
    prototype:str
    shift:int


@dataclass(frozen=True,slots=True)
class ChartDiagram:
    diagram_id:str
    harmony_id:str
    part_id:str
    measure_index:int
    string_frets:tuple[int|None,...]
    first_fret:int
    barres:tuple[tuple[int,int,int],...]
    shape_label:str
    concert_label:str
    printed_label:str


@dataclass(frozen=True,slots=True)
class ChartSurface:
    event_id:str
    voice_id:str
    role:str
    from_harmony_id:str
    to_harmony_id:str
    held_pitch:tuple[int,int,int]
    resolution_pitch:tuple[int,int,int]
    string_number:int
    voicing:ChartVoicing


@dataclass(frozen=True,slots=True)
class GuitarChart:
    policy:ChartPolicy
    voicings:tuple[ChartVoicing,...]
    no_chord_harmony_ids:tuple[str,...]
    diagrams:tuple[ChartDiagram,...]
    finite_path_cost:int
    performance:str='CHORD_VOICINGS_NOT_UNIQUE_RHYTHMIC_PERFORMANCE'
    surface_realizations:tuple[ChartSurface,...]|None=field(default=None,metadata={'omit_none':True})
    event_realizations:tuple[ChartAttack,...]|None=field(default=None,metadata={'omit_none':True})
    joint_allocation:JointAllocation|None=field(default=None,metadata={'omit_none':True})
    phrase_goals:tuple[GuitarPhraseGoal,...]|None=field(default=None,metadata={'omit_none':True})
    goal_allocation:GuitarGoalAllocation|None=field(default=None,metadata={'omit_none':True})


def rhythm_selected(value):
    return (value or {}).get('kind') == 'guitar_rhythm_chart'


def realization_selected(value):
    from .guitar_realization import selected
    return rhythm_selected(value) or selected(value)


def register_selected(value):
    return ((value or {}).get('policy_id') in (PROCEDURAL_POLICY, 'guitar-harmony-chart-v4')
        and (value or {}).get('register_selection') == REGISTER_POLICY)


def register_context(selection, setup, harmonies):
    if not register_selected(selection) or not realization_selected(selection):
        return None
    return dict(selection=selection, setup=setup, harmonies=harmonies)


def realization_cells(cells,harmonies,start):
    """Keep the rhythmic partition; reserve N.C. rests before any events."""
    from dataclasses import replace
    from .harmony_response import no_chord
    result=[];cursor=start
    for cell in cells:
        rests=set(cell.rest_indices);silent=False
        for i,d in enumerate(cell.durations):
            h=next(h for h in harmonies if h.anchor.onset<=cursor<h.anchor.onset+h.duration)
            if cursor+d.effective>h.anchor.onset+h.duration:
                raise ValueError('GUITAR_CHART_REALIZATION_CROSSES_HARMONY')
            if no_chord(h):rests.add(i);silent=True
            cursor+=d.effective
        result.append(replace(cell,rest_indices=tuple(sorted(rests)),beam=False if silent else cell.beam))
    return tuple(result)


def realization_path(harmonies, setup, part, selection, register_plan=None, voice_id=None):
    """Choose the finite sounding allocation before any note event exists."""
    from .guitar_voicing import choose_path
    ranges=realization_ranges(harmonies,part,selection,register_plan,voice_id)
    return choose_path(harmonies,setup,optional_fifth=selection['optional_fifth'],sounding_ranges=ranges,
        full_attack=rhythm_selected(selection),
        algorithm='guitar-harmony-voicing-v3' if selection['policy_id'] in (PROCEDURAL_POLICY, 'guitar-harmony-chart-v4') else
        'guitar-harmony-voicing-v2' if selection['policy_id'] == EXTENDED_POLICY else 'guitar-harmony-voicing-v1')


def realization_ranges(harmonies, part, selection, register_plan=None, voice_id=None):
    """The same declared/register intersection for base and joint shapes."""
    declared=part['declared_range']
    limits=(max(declared['sounding_min'],declared['written_min']+part['transposition_semitones']),
        min(declared['sounding_max'],declared['written_max']+part['transposition_semitones'])) if realization_selected(selection) else None
    ranges=[]
    from .register_plan import window_for
    for h in harmonies:
        w=window_for(register_plan,voice_id,h['anchor']['measure_index']) if limits is not None else None
        chosen=(max(limits[0],w['written_min']+part['transposition_semitones']),
            min(limits[1],w['written_max']+part['transposition_semitones'])) if w else limits
        if selection['policy_id']==REALIZATION_POLICY and register_plan is not None:
            local=[r for r in register_plan['windows'] if r['part_id']==part['part_id']
                and r['start_measure']<=h['anchor']['measure_index']<=r['end_measure']]
            if local:
                chosen=(max(chosen[0],*(r['sounding_min'] for r in local)),
                    min(chosen[1],*(r['sounding_max'] for r in local)))
            if chosen[0]>chosen[1]:raise ValueError('GUITAR_REALIZATION_JOINT_REGISTER_EMPTY')
        ranges.append(chosen)
    return ranges


def source_realization_path(source, selection):
    """Reconstruct a selected joint path from timed authority, never receipts."""
    path,cost=realization_path(source['harmonies'],source['tablature']['setups'][0],
        source['parts'][0],selection,source.get('register_plan'),source['voices'][0]['voice_id'])
    from .guitar_surface import joint_selected, joint_structural_path
    if joint_selected(selection):
        return joint_structural_path(source,selection,path,cost)
    return path,cost,None


def normalize(value,*,parts=None,measure_count=None):
    required={'policy_id','kind','part_id','diagram_measures','label_mode','optional_fifth'}
    optional={'register_selection','surface_realization','event_realization','joint_selection'}
    if type(value) is not dict or not required<=set(value)<=required|optional:
        raise ValueError('GUITAR_CHART_FIELDS')
    from .guitar_realization import selected as event_selected
    if ('event_realization' in value or value.get('policy_id') == 'guitar-harmony-chart-v4'
            or value.get('kind') == 'guitar_phrase_realization') and not event_selected(value):
        raise ValueError('GUITAR_CHART_EVENT_SELECTION')
    if 'register_selection' in value and not register_selected(value):
        raise ValueError('GUITAR_CHART_REGISTER_SELECTION')
    if 'surface_realization' in value:
        from .guitar_surface import selected
        if not selected(value) or value['policy_id'] not in (PROCEDURAL_POLICY, 'guitar-harmony-chart-v4') or not realization_selected(value):
            raise ValueError('GUITAR_CHART_SURFACE_SELECTION')
    if 'joint_selection' in value:
        from .guitar_surface import joint_selected, selected as surface_selected
        if not joint_selected(value) or not event_selected(value) or not surface_selected(value):
            raise ValueError('GUITAR_CHART_JOINT_SELECTION')
    if (value['policy_id'] not in (POLICY, EXTENDED_POLICY, PROCEDURAL_POLICY, 'guitar-harmony-chart-v4') or value['kind'] not in ('guitar_lead_sheet','guitar_rhythm_chart','guitar_standard_tab','guitar_phrase_realization')
            or type(value['part_id']) is not str or value['label_mode'] not in ('concert','shape','shape_and_concert')
            or type(value['optional_fifth']) is not bool
            or type(value['diagram_measures']) is not list or len(value['diagram_measures'])>16
            or any(type(m) is not int or not 1<=m<=(measure_count or 128) for m in value['diagram_measures'])
            or value['diagram_measures']!=sorted(set(value['diagram_measures']))):
        raise ValueError('GUITAR_CHART_SELECTION')
    if parts is not None and (len(parts)!=1 or parts[0]['part_id']!=value['part_id'] or parts[0]['instrument_id']!='guitar'):
        raise ValueError('GUITAR_CHART_SINGLE_GUITAR_CONTEXT')
    return deepcopy(value)


def labels(harmony,capo,mode):
    from .structured_harmony import text_for
    h={**harmony,'harmony_kind':harmony.get('harmony_kind','chord'),
        'degrees':harmony.get('degrees',[]),'suffix_convention':harmony.get('suffix_convention','letters')}
    concert=text_for(h,policy_id='structured-harmony-timeline-v1')
    from .guitar_voicing import _pc
    names=(('c',0),('d',-1),('d',0),('e',-1),('e',0),('f',0),
        ('g',-1),('g',0),('a',-1),('a',0),('b',-1),('b',0))
    shape=deepcopy(h)
    if capo:
        shape['root_step'],shape['root_alter']=names[(_pc(h['root_step'],h['root_alter'])-capo)%12]
        if h.get('bass_step'):
            shape['bass_step'],shape['bass_alter']=names[(_pc(h['bass_step'],h.get('bass_alter',0))-capo)%12]
    shape=text_for(shape,policy_id='structured-harmony-timeline-v1')
    if mode=='concert':printed=concert
    elif mode=='shape':printed=shape+(f' (capo {capo})' if capo else '')
    else:printed=f'{shape} shape / {concert} concert'+(f' (capo {capo})' if capo else '')
    return shape,concert,printed


def resolve(source,selection):
    from .guitar_voicing import choose_path
    from dataclasses import asdict
    s=normalize(selection,parts=source['parts'],measure_count=len(source['measures']))
    tab=source.get('tablature') or {}
    if tab.get('policy_id')!='modern-string-tab-v2' or len(tab.get('setups',[]))!=1 or tab.get('diagrams'):
        raise ValueError('GUITAR_CHART_STRING_SETUP_OR_DUPLICATE_DIAGRAM_AUTHORITY')
    setup=tab['setups'][0]
    if setup['part_id']!=s['part_id'] or setup['instrument_id']!='guitar' or len(setup['open_midi'])!=6:
        raise ValueError('GUITAR_CHART_SETUP_OWNER')
    harmonies=source['harmonies']
    if not 1<=len(harmonies)<=128:raise ValueError('GUITAR_CHART_HARMONY_BOUND')
    part=source['parts'][0]
    path,cost,joint=source_realization_path(source,s)
    voicings=[];nc=[];diagrams=[];observed=set()
    for h,v in zip(harmonies,path,strict=True):
        if v is None:
            nc.append(h['harmony_id'])
            continue
        voicings.append(dict(harmony_id=h['harmony_id'],**asdict(v)))
        bar=h['anchor']['measure_index']
        # One first chord per declared measure; the full harmonic schedule and
        # every voicing still retain their exact source onset/duration authority.
        if bar not in s['diagram_measures'] or bar in observed:continue
        observed.add(bar)
        shape,concert,printed=labels(h,setup['capo_fret'],s['label_mode'])
        diagrams.append(dict(diagram_id='gchart_'+h['harmony_id'],harmony_id=h['harmony_id'],
            part_id=s['part_id'],measure_index=bar,string_frets=v.string_frets,first_fret=v.first_fret,
            barres=v.barres,shape_label=shape,concert_label=concert,printed_label=printed))
    if observed!=set(s['diagram_measures']):
        raise ValueError('GUITAR_CHART_DECLARED_DIAGRAM_WITHOUT_CHORD')
    import json
    row=dict(policy=s,voicings=voicings,no_chord_harmony_ids=nc,diagrams=diagrams,finite_path_cost=cost,
        performance='EXPLICIT_EVENT_RHYTHM_REALIZATION' if rhythm_selected(s) else 'CHORD_VOICINGS_NOT_UNIQUE_RHYTHMIC_PERFORMANCE')
    if joint is not None:row['joint_allocation']=joint
    from .guitar_surface import selected as surface_selected, rows_for_chart, allocate
    from .guitar_realization import selected as event_selected, rows_for_chart as event_rows
    structural={h['harmony_id']:v for h,v in zip(harmonies,path,strict=True)}
    surface=None
    if surface_selected(s):
        surface,_=allocate(source,s,structural)
        row['surface_realizations']=rows_for_chart(source,surface)
        row['performance']='PREPARED_SURFACE_EVENT_RHYTHM_REALIZATION'
    if event_selected(s):
        row['event_realizations'],row['phrase_goals'],row['goal_allocation']=event_rows(
            source,s,structural,surface=surface,include_goals=True)
        row['performance']='PHRASE_GOAL_EVENT_REALIZATION_FIXED_STRUCTURAL_PATH'
    return json.loads(json.dumps(row))


def validate_source(source):
    chart=(source.get('tablature') or {}).get('harmony_chart')
    if chart is None:return
    # Chart, voices, exact timing, setup, assignments and projected view all
    # belong to the proof. Never key on the chart label or a claimed score ID.
    from score_data_generator.dataset.validation_session import source_validation_result
    return source_validation_result('notation.guitar_chart', 'resolved_string_assignments',
                                    source, _validate_chart)


def _validate_chart(source):
    chart=source['tablature']['harmony_chart']
    if chart!=resolve(source,chart['policy']):
        raise ValueError('GUITAR_CHART_HARMONY_VOICING_DIAGRAM_BINDING')
    if realization_selected(chart['policy']):
        expected=realization_assignments(source,chart)
        if expected!=source['tablature']['assignments']:
            raise ValueError('GUITAR_CHART_REALIZATION_STRING_BINDING')


def realization_assignments(source,chart):
    """Independent event/voicing matching, also used to request exact strings.

    Existing cells own onset/rest/duration. A chord at every pitched attack is
    the declared realization; rest is never filled, N.C. cannot sound a chord.
    The ordinary string occupancy and tie validators remain applicable.
    """
    from .guitar_realization import selected as event_selected, assignments
    if event_selected(chart['policy']):
        return assignments(source,chart)
    from .string_positions import q
    by_id={v['harmony_id']:v for v in chart['voicings']}
    part=source['parts'][0];rows=[]
    surface={r['event_id']:r for r in chart.get('surface_realizations',())}
    for e in source['events']:
        hs=[h for h in source['harmonies'] if h['anchor']['measure_index']==e['measure_index']
            and q(h['anchor']['onset'])<=q(e['onset'])<q(h['anchor']['onset'])+q(h['duration'])]
        if len(hs)!=1:raise ValueError('GUITAR_CHART_REALIZATION_HARMONY_OWNER')
        h=hs[0];v=by_id.get(h['harmony_id'])
        if e['event_id'] in surface:
            v=surface[e['event_id']]['voicing']
            if v['harmony_id']!=h['harmony_id']:
                raise ValueError('GUITAR_SURFACE_EVENT_HARMONY_BINDING')
        if not e['notes']:continue
        if v is None:raise ValueError('GUITAR_CHART_NC_SOUNDING')
        if q(e['onset'])+q(e['duration'])>q(h['anchor']['onset'])+q(h['duration']):
            raise ValueError('GUITAR_CHART_REALIZATION_CROSSES_HARMONY')
        choices=sorted((pitch,i+1,v['string_frets'][i]) for i,pitch in enumerate(v['sounding_midi']) if pitch is not None)
        # A natural harmonic sounds above the stopped/open string. Its
        # structural position remains the fundamental, including in chords.
        from .harmonics import mapping_offset
        def fundamental(note):
            return note['sounding_midi'] - mapping_offset(source, note['note_id'])
        notes=sorted(e['notes'],key=lambda n:(fundamental(n),n['note_id']))
        if [fundamental(n) for n in notes]!=[p for p,_,_ in choices]:
            error = ValueError('GUITAR_CHART_REALIZATION_PITCHES')
            error.add_note(f"bar={e['measure_index']} at={q(e['onset'])} "
                           f"fundamentals={[fundamental(n) for n in notes]} expected={choices}")
            raise error
        positions={n['note_id']:(number,fret) for n,(_,number,fret) in zip(notes,choices,strict=True)}
        for n in e['notes']:
            number,fret=positions[n['note_id']]
            rows.append(dict(note_id=n['note_id'],event_id=e['event_id'],part_id=part['part_id'],string_number=number,fret=fret))
    return rows


def validate_requested(source, selected, request):
    for graph in ((source,) if selected is source else (source, selected)):
        chart=(graph.get('tablature') or {}).get('harmony_chart')
        if request is None:
            if chart is not None:raise ValueError('GUITAR_CHART_UNREQUESTED')
        elif chart is None or chart['policy']!=normalize(request):
            raise ValueError('GUITAR_CHART_REQUEST_BINDING')
        validate_source(graph)
