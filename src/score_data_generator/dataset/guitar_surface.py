"""Actual structural charts and explicitly reserved chord surface witnesses."""
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio


def check_bass_lead(source, section, intent, voices):
    """Prove a two-voice guitar transfer against the actual section."""
    from score_data_generator.notation.guitar_realization import selected_goal
    from score_data_generator.notation.music_development import evolving
    variation = source['score_variation']
    chart = (source.get('tablature') or {}).get('harmony_chart') or {}
    lead = intent['lead_voice']
    require(evolving(variation)
        and variation['policy']['sampling']['logical_family'] == 'fretted_guitar'
        and selected_goal(chart.get('policy')) and intent['purpose'] != 'closure'
        and len(voices) == 2 and {v['role'] for v in voices.values()} == {'melody','bass'}
        and voices[lead]['role'] == 'bass', 'DEVELOPMENT_BASS_FOREGROUND_AUTHORITY')
    sid = section['section_id']
    start = section['start_measure']
    end = start + section['measure_count'] - 1
    rows = [b for b in variation['bars'] if b['section_id']==sid and b['phrase_role']=='lead']
    require(sorted(b['measure_index'] for b in rows) == list(range(start, end+1))
        and all(b['voice_id']==lead and b['development']['rhythm_relation']=='material'
                for b in rows), 'DEVELOPMENT_BASS_FOREGROUND_BINDING')
    for call in variation['development'].get('interactions', ()):
        if call['section_id'] != sid or call['measure_index'] == 1:
            continue
        bar = next((b for b in rows if b['measure_index'] == call['measure_index']), None)
        require(bar is not None, 'GUITAR_FOREGROUND_CALL_BAR')
        if bar['bass_pattern'] in ('chord_member', 'pulse'):
            require(call['donor'] == lead, 'GUITAR_FOREGROUND_CALL')
    expected = source['grammar_plan']['policy']['section_form']['motives'].get('develop_' + sid)
    goals = [g for g in chart['phrase_goals'] if g['voice_id']==lead
             and g['phrase_start']==start and g['phrase_end']==end]
    require(expected and len(goals)==1 and goals[0]['motive_source']=='developed_section'
            and goals[0]['motive_degrees']==expected, 'GUITAR_FOREGROUND_MOTIVE')
    # An unrelated voice or an unperformed planning record cannot establish
    # a transfer. The ordinary development check also excludes incoming ties.
    actual = {e['event_id'] for e in source['events'] if e['voice_id']==lead
              and start <= e['measure_index'] <= end and e['notes']}
    realized = [r for r in chart['event_realizations'] if r.get('goal_id')==goals[0]['goal_id']]
    require(actual and len(realized)==len(actual) and {r['event_id'] for r in realized}==actual
            and all(r['voice_id']==lead and len(r['sounding_midi'])==1 for r in realized),
            'GUITAR_FOREGROUND_ATTACK_OWNER')


def validate_tonal(source, voice):
    from score_data_generator.notation.guitar_chart import validate_source
    from score_data_generator.notation.guitar_surface import selected, key, _spelling
    from score_data_generator.notation.tonal_grammar import harmonic_context, tone_map, melody_edge
    from .sectional_form import validate_v2_voice_roles
    chart=source['tablature']['harmony_chart']; policy=chart['policy']
    from score_data_generator.notation.guitar_realization import selected as event_selected
    event_context=event_selected(policy)
    require(selected(policy) and (1<=len(source['voices'])<=2 if event_context else len(source['voices'])==1)
        and source['voices'][0]==voice, 'GUITAR_SURFACE_TONAL_OWNER')
    validate_v2_voice_roles(source,source['grammar_plan']['policy']['section_form'])
    if source.get('instrument_techniques',{}).get('harmonics'):
        from .harmonics import validate_harmonics
        validate_harmonics(source)
    validate_source(source)
    variation=source['score_variation']; theory=variation['theory']
    contexts=harmonic_context(theory,source['harmonies'],source['structured_harmony']['policy'],selection=variation)
    events={e['event_id']:e for e in source['events']}
    rows={r['event_id']:r for r in chart['surface_realizations']}
    part=source['parts'][0]
    for event in source['events']:
        if not event['notes']:continue
        harmony=next(h for h in source['harmonies'] if h['anchor']['measure_index']==event['measure_index']
            and _ratio(h['anchor']['onset'])<=_ratio(event['onset'])<_ratio(h['anchor']['onset'])+_ratio(h['duration']))
        surface=rows.get(event['event_id'])
        for note in event['notes']:
            p=note['written_pitch']; base=_base_midi(source,note)
            written=(base,
                7*p['octave']+'cdefgab'.index(p['step'])+part['transposition_diatonic'],p['alter'])
            expected=(tuple(surface['held_pitch']) if surface and surface['role']=='suspension'
                and base==surface['held_pitch'][0]
                else _spelling(base,contexts[harmony['harmony_id']]))
            require(written==expected,'GUITAR_SURFACE_EXACT_SPELLING')
    witnesses=[]
    for declaration in theory['suspensions']:
        local=[r for r in chart['surface_realizations'] if r['voice_id']==declaration['voice_id']
            and contexts[r['from_harmony_id']]['harmony_ref']==declaration['from_harmony']
            and contexts[r['to_harmony_id']]['harmony_ref']==declaration['to_harmony']]
        require(len(local)==3 and {r['role'] for r in local}=={'preparation','suspension','resolution'},
            'GUITAR_SURFACE_THREE_ATTACKS')
        local=sorted(local,key=lambda r:{'preparation':0,'suspension':1,'resolution':2}[r['role']])
        a,b,c=(events[r['event_id']] for r in local)
        held=local[0]['held_pitch']; arrival=local[0]['resolution_pitch']; string=local[0]['string_number']
        require(all(r['held_pitch']==held and r['resolution_pitch']==arrival and r['string_number']==string for r in local),
            'GUITAR_SURFACE_WINDOW_BINDING')
        leaves=[]
        for event,pitch in zip((a,b,c),(held,held,arrival),strict=True):
            notes=[n for n in event['notes'] if n['sounding_midi']==pitch[0]]
            require(len(notes)==1,'GUITAR_SURFACE_UNIQUE_LEAF');leaves.append(notes[0])
        ties=[r for r in source['relations'] if r['kind']=='tie' and r['voice_id']==voice['voice_id']
            and r['event_ids']==[a['event_id'],b['event_id']]
            and r['note_ids']==[leaves[0]['note_id'],leaves[1]['note_id']]]
        require(len(ties)==1,'GUITAR_SURFACE_EXACT_PREPARATION_TIE')
        assignments={r['note_id']:r for r in source['tablature']['assignments']}
        pa,pb,pc=(assignments[n['note_id']] for n in leaves)
        require(pa['string_number']==pb['string_number']==pc['string_number']==string
            and pa['fret']==pb['fret'] and 1<=pb['fret']-pc['fret']<=2,
            'GUITAR_SURFACE_HELD_STRING_FRET_AND_RESOLUTION')
        witnesses.append(dict(kind='suspension',event_ids=[e['event_id'] for e in (a,b,c)],
            note_ids=[n['note_id'] for n in leaves],preparation_tie_id=ties[0]['relation_id'],
            sounding_midi=[held[0],held[0],arrival[0]],string_number=string))
    cadences=[]
    for goal in theory['cadences']:
        h=next(c for c in contexts.values() if c['harmony_ref']==goal['to_harmony'])
        attacks=[e for e in source['events'] if e['notes'] and (not event_context or e['voice_id']==voice['voice_id']) and e['measure_index']==h['measure_index']
            and Fraction(*h['onset'])<=_ratio(e['onset'])<Fraction(*h['onset'])+_ratio(h['duration'])]
        require(attacks and _ratio(attacks[0]['onset'])==Fraction(*h['onset']), 'GUITAR_SURFACE_CADENCE_ATTACK')
        degrees=(3,5) if goal['kind'] in ('IAC','modal_IAC') else (3,) if goal['kind'] in ('deceptive','modal_deceptive') else (1,)
        for event in (attacks[0],attacks[-1]):
            require(any(tone_map(h).get((_spelling(n['sounding_midi'],h)[1]%7,_spelling(n['sounding_midi'],h)[2]))
                in degrees for n in _cadence_leaves(source,event,event_context)), 'GUITAR_SURFACE_CADENCE_RECIPE_LEAF')
        cadences.append(dict(rule_id=goal['kind'],event_ids=[attacks[0]['event_id'],attacks[-1]['event_id']]))
    return dict(status='ACTUAL_CHART_PREPARED_SURFACE_VERIFIED',nonchords=witnesses,cadences=cadences,
        structural_diagram='UNCHANGED_HARMONY_RECIPE',monophonic_tonal_optimum='NOT_APPLICABLE_CHORD_SURFACE')

def validate_realization_tonal(source, voice):
    """Validate actual subset leaves, spelling, shape and timed string ownership."""
    from score_data_generator.notation.guitar_chart import validate_source
    from score_data_generator.notation.guitar_realization import selected as event_selected
    from score_data_generator.notation.guitar_surface import selected as surface_selected, _spelling
    from score_data_generator.notation.tonal_grammar import harmonic_context, tone_map
    from score_data_generator.notation.string_positions import validate as validate_strings
    from .sectional_form import validate_v2_voice_roles
    chart=source['tablature']['harmony_chart']
    require(event_selected(chart['policy']) and voice in source['voices'], 'GUITAR_EVENT_TONAL_OWNER')
    validate_v2_voice_roles(source,source['grammar_plan']['policy']['section_form'])
    if source.get('instrument_techniques',{}).get('harmonics'):
        from .harmonics import validate_harmonics
        validate_harmonics(source)
    validate_source(source)
    validate_strings(source)
    if surface_selected(chart['policy']):
        result=validate_tonal(source,voice)
    else:
        variation=source['score_variation'];theory=variation['theory']
        require(not theory.get('suspensions') and not theory.get('pedals'),
            'GUITAR_EVENT_NONCHORD_EXPLICIT_OWNER_REQUIRED')
        contexts=harmonic_context(theory,source['harmonies'],source['structured_harmony']['policy'],selection=variation)
        part=source['parts'][0]
        for event in source['events']:
            if not event['notes']:continue
            harmony=next(h for h in source['harmonies'] if h['anchor']['measure_index']==event['measure_index']
                and _ratio(h['anchor']['onset'])<=_ratio(event['onset'])<_ratio(h['anchor']['onset'])+_ratio(h['duration']))
            for note in event['notes']:
                p=note['written_pitch'];base=_base_midi(source,note)
                actual=(base,7*p['octave']+'cdefgab'.index(p['step'])+part['transposition_diatonic'],p['alter'])
                require(actual==_spelling(base,contexts[harmony['harmony_id']]),'GUITAR_EVENT_EXACT_SPELLING')
        cadences=[]
        for goal in theory['cadences']:
            h=next(c for c in contexts.values() if c['harmony_ref']==goal['to_harmony'])
            local=sorted((e for e in source['events'] if e['voice_id']==voice['voice_id'] and e['notes']
                and e['measure_index']==h['measure_index'] and Fraction(*h['onset'])<=_ratio(e['onset'])
                    <Fraction(*h['onset'])+_ratio(h['duration'])),key=lambda e:_ratio(e['onset']))
            require(local and _ratio(local[0]['onset'])==Fraction(*h['onset']),'GUITAR_EVENT_CADENCE_ATTACK')
            degrees=(3,5) if goal['kind'] in ('IAC','modal_IAC') else (3,) if goal['kind'] in ('deceptive','modal_deceptive') else (1,)
            for event in (local[0],local[-1]):
                require(any(tone_map(h).get((_spelling(n['sounding_midi'],h)[1]%7,_spelling(n['sounding_midi'],h)[2]))
                    in degrees for n in _cadence_leaves(source,event,True)),'GUITAR_EVENT_CADENCE_RECIPE_LEAF')
            cadences.append(dict(rule_id=goal['kind'],event_ids=[local[0]['event_id'],local[-1]['event_id']]))
        result=dict(status='ACTUAL_GUITAR_EVENT_SUBSETS_VERIFIED',nonchords=[],cadences=cadences,
            monophonic_tonal_optimum='NOT_APPLICABLE_CHORD_SURFACE')
    # Actual overlap is a separate observation, never inferred from two labels.
    starts={};cursor=Fraction(0)
    for m in source['measures']:starts[m['number']]=cursor;cursor+=_ratio(m['duration'])
    bass={v['voice_id'] for v in source['voices'] if v['role']=='bass'}
    held=[e for e in source['events'] if e['voice_id'] in bass and e['notes']]
    new_attacks=[e for e in source['events'] if e['voice_id'] not in bass and e['notes']]
    overlap=[dict(bass_event_id=b['event_id'],upper_event_id=e['event_id']) for b in held for e in new_attacks
        if starts[b['measure_index']]+_ratio(b['onset']) < starts[e['measure_index']]+_ratio(e['onset'])
            < starts[b['measure_index']]+_ratio(b['onset'])+_ratio(b['duration'])]
    from score_data_generator.notation.guitar_realization import selected_goal
    if selected_goal(chart['policy']):
        result = {**result, 'goal_observations': _goal_observations(source, chart)}
    return {**result,'event_realization':chart['policy']['event_realization'],
        'independent_bass_voices':sorted(bass),'held_bass_new_upper_attacks':overlap,
        'actual_attack_leaf_counts':sorted({len(e['notes']) for e in source['events'] if e['notes']}),
        'physical_playability':'NOT_COMPUTED'}


def _selected_activity_counts(source, chart):
    """Reconstruct selected bar counts from actual unlocked event leaves."""
    events = {event['event_id']: event for event in source['events']}
    goals = {goal['goal_id']: goal for goal in chart['phrase_goals']}
    locks = {(row['voice_id'], row['measure_index'], _ratio(row['onset']))
        for row in chart['goal_allocation']['locks']}
    actual = {}
    for row in chart['event_realizations']:
        event = events[row['event_id']]; goal = goals[row['goal_id']]
        require(goal['voice_id'] == event['voice_id'], 'GUITAR_GOAL_EVENT_OWNER')
        if (event['voice_id'], event['measure_index'], _ratio(event['onset'])) in locks:
            continue
        bar = next(bar for bar in goal['bars'] if bar['measure_index'] == event['measure_index'])
        # Reconstruct the declared automatic activity palette independently
        # of the producer graph and of its original soft count preference.
        palette = ((1,) if goal['role'] == 'bass' else (2, 3) if bar['activity'] == 'dense'
            else (1, 2) if bar['activity'] == 'response' else (1,))
        selected = bar.get('selected_leaf_count')
        require(type(selected) is int and selected in palette, 'GUITAR_SAMPLING_ACTIVITY_PALETTE')
        count = len(event['notes']); group = event['voice_id'], event['measure_index']
        require(count == selected and actual.get(group, count) == count, 'GUITAR_SAMPLING_ACTIVITY_LEAF_COUNT')
        actual[group] = count
    for goal in chart['phrase_goals']:
        for bar in goal['bars']:
            require(('selected_leaf_count' in bar) == ((goal['voice_id'], bar['measure_index']) in actual),
                'GUITAR_SAMPLING_ACTIVITY_ASSIGNMENT_MEMBERSHIP')
    return actual


def _check_cadence_edges(source, locks):
    """Reconstruct the exact reservation from sounded source events and time."""
    theory = (source.get('score_variation') or {}).get('theory') or {}
    destinations = {c['to_harmony'] for c in theory.get('cadences', ())}
    intervals = {h['harmony_ref']: h for h in theory.get('intervals', ())
                 if h['harmony_ref'] in destinations}
    require(set(intervals) == destinations, 'GUITAR_GOAL_CADENCE_DESTINATION')
    by_bar = {}
    for e in source['events']:
        if e['notes']:
            by_bar.setdefault(e['measure_index'], []).append((e['voice_id'], _ratio(e['onset'])))
    expected = set()
    for interval in intervals.values():
        bar = interval['measure_index']
        start = Fraction(*interval['onset'])
        stop = start + Fraction(*interval['duration'])
        active = {}
        for voice, at in by_bar.get(bar, ()):
            if start <= at < stop:
                active.setdefault(voice, []).append(at)
        for voice, times in active.items():
            expected.update(((voice, bar, min(times)), (voice, bar, max(times))))
    actual = [(r['voice_id'], r['measure_index'], _ratio(r['onset']))
              for r in locks if 'cadence' in r['reasons']]
    require(len(actual) == len(expected) and set(actual) == expected, 'GUITAR_GOAL_CADENCE_EDGES')


def _goal_observations(source, chart):
    """Actual pitch/count/role evidence; soft targets are not success claims."""
    from score_data_generator.notation.guitar_goals import (
        phrase_goals, OBJECTIVE, STRUCTURAL_AUTHORITY, GRAPH_SCOPE)
    from score_data_generator.notation.guitar_realization import GOAL_ALGORITHM
    from .grammar_plan import _active
    receipt = chart['goal_allocation']
    _check_cadence_edges(source, receipt['locks'])
    from score_data_generator.notation.selection_law import mode_for
    sampled = mode_for(source.get('score_variation')) is not None
    expected_goals = phrase_goals(source)
    if sampled:
        actual_counts = _selected_activity_counts(source, chart)
        for goal in expected_goals:
            for bar in goal['bars']:
                count = actual_counts.get((goal['voice_id'], bar['measure_index']))
                if count is not None: bar['selected_leaf_count'] = count
    require(chart['phrase_goals'] == expected_goals, 'GUITAR_GOAL_ACTUAL_AUTHORITY')
    require(receipt['algorithm'] == GOAL_ALGORITHM
        and receipt['structural_authority'] == STRUCTURAL_AUTHORITY, 'GUITAR_GOAL_OBJECTIVE_SCOPE')
    if sampled:
        require(receipt['objective'] == 'conditional-whole-chord-history-preference'
            and receipt['graph_scope'] == 'semantic-pitch-path-with-existential-string-resources'
            and receipt.get('sampling') is not None, 'GUITAR_GOAL_SAMPLING_SCOPE')
    else:
        require(receipt['objective'] == OBJECTIVE and receipt['graph_scope'] == GRAPH_SCOPE
            and receipt.get('sampling') is None
            and receipt['objective_cost'] <= receipt['baseline_objective_cost'], 'GUITAR_GOAL_OBJECTIVE_SCOPE')
    events = {e['event_id']: e for e in source['events']}
    goals = {g['goal_id']: g for g in chart['phrase_goals']}
    shapes = {v['harmony_id']: {p for p in v['sounding_midi'] if p is not None} for v in chart['voicings']}
    locks = {(r['voice_id'], r['measure_index'], _ratio(r['onset'])) for r in receipt['locks']}
    leaves = []; outside = []; moving = []; previous = {}; ordinals = {}; targets = []; locked_density_exceptions = []
    voices = {v['voice_id']: v for v in source['voices']}
    ordered = sorted(chart['event_realizations'], key=lambda r: (r['voice_id'],
        events[r['event_id']]['measure_index'], _ratio(events[r['event_id']]['onset'])))
    starts = {}; cursor = Fraction(0)
    for measure in source['measures']:
        starts[measure['number']] = cursor; cursor += _ratio(measure['duration'])
    for row in ordered:
        event = events[row['event_id']]; goal = goals.get(row.get('goal_id'))
        require(goal is not None and goal['voice_id'] == event['voice_id']
            and goal['phrase_start'] <= event['measure_index'] <= goal['phrase_end'], 'GUITAR_GOAL_EVENT_OWNER')
        state = _active(source['state_timeline'], voices[event['voice_id']]['semantic_staff_id'],
            event['measure_index'], _ratio(event['onset']))
        tonic = (4 * state['concert_key_fifths'] + (5 if state['key_mode'] == 'minor' else 0)) % 7
        ordinal = ordinals.get(goal['goal_id'], 0)
        target = tonic + goal['motive_degrees'][ordinal % len(goal['motive_degrees'])]
        require(type(row.get('tonal_target')) is int and row['tonal_target'] == target,
            'GUITAR_GOAL_TONAL_TARGET')
        ordinals[goal['goal_id']] = ordinal + 1
        targets.append(dict(event_id=event['event_id'], goal_id=goal['goal_id'],
            concert_fifths=state['concert_key_fifths'], mode=state['key_mode'],
            tonic_diatonic=tonic, relative_motive=goal['motive_degrees'][ordinal % len(goal['motive_degrees'])],
            tonal_target=target))
        bar = next(b for b in goal['bars'] if b['measure_index'] == event['measure_index'])
        actual = sorted(_base_midi(source, n) for n in event['notes'])
        require(actual == row['sounding_midi'] and all(bar['sounding_min'] <= p <= bar['sounding_max']
            for p in actual), 'GUITAR_GOAL_ACTUAL_REGISTER')
        leaves.append(dict(event_id=event['event_id'], goal_id=goal['goal_id'],
            target_leaf_count=bar['target_leaf_count'], actual_leaf_count=len(actual)))
        if sampled:
            locked=(event['voice_id'],event['measure_index'],_ratio(event['onset'])) in locks
            require(locked or len(actual)==bar.get('selected_leaf_count'),'GUITAR_SAMPLING_ACTIVITY_LEAF_COUNT')
            if 'selected_leaf_count' in bar:
                leaves[-1]['selected_leaf_count'] = bar['selected_leaf_count']
            if locked and len(actual)!=bar.get('selected_leaf_count',bar['target_leaf_count']):
                locked_density_exceptions.append(dict(event_id=event['event_id'],
                    target_leaf_count=bar['target_leaf_count'],actual_leaf_count=len(actual),
                    **({'selected_leaf_count':bar['selected_leaf_count']} if 'selected_leaf_count' in bar else {})))
        if goal['role'] == 'melody' and any(p not in shapes[row['harmony_id']] for p in actual):
            outside.append(event['event_id'])
        at = starts[event['measure_index']] + _ratio(event['onset'])
        prior = previous.get(event['voice_id'])
        if (goal['role'] == 'bass' and prior and prior[0] == at and prior[1] == row['harmony_id']
                and prior[2] != actual and (event['voice_id'], event['measure_index'], _ratio(event['onset'])) not in locks):
            moving.append([prior[3], event['event_id']])
        previous[event['voice_id']] = (at + _ratio(event['duration']), row['harmony_id'], actual, event['event_id'])
    result=dict(status='ACTUAL_GOAL_EVENT_BINDINGS_VERIFIED_SCOPED',
        leaf_density_observations=leaves, upper_outside_selected_shape_event_ids=outside,
        moving_unfixed_interior_bass_pairs=moving, structural_authority=STRUCTURAL_AUTHORITY,
        event_objective=receipt['objective'], tonal_targets=targets, soft_target_universal_attainment='NOT_CLAIMED',
        general_passing_neighbor_realization='NOT_CLAIMED')
    if sampled:
        result['sampling_observation']=_sampled_goal_trace(source,chart)
        result['activity_count_condition']='JOINT_ACTIVITY_PALETTE_PER_BAR'
        result['locked_activity_count_exceptions']=locked_density_exceptions
    return result


def _sampled_goal_trace(source,chart):
    """Bind sampled weights/history to actual leaves independently of the plan.

    The chart boundary separately replays the complete finite resource domain
    through its shared pure owner. This check does not claim a second complete
    resource-domain implementation or trust a producer success flag.
    """
    from dataclasses import fields
    from score_data_generator.notation.path_sampling import PathSamplingResult,SamplingStep,ALGORITHM
    from score_data_generator.notation.selection_law import mode_for,laws_for
    from score_data_generator.notation.music_development import motive_cost
    from score_data_generator.notation.voicing import pitch
    allocation=chart['goal_allocation'];sampling=allocation['sampling']
    from score_data_generator.notation.guitar_goals import guitar_proposal_scale
    correction = allocation.get('correction')
    scale = guitar_proposal_scale(len(chart['event_realizations'])) if correction else 0
    if correction is not None:
        require(type(correction) is dict and set(correction) == {
            'attempts','draws','delayed','target_path_mass'} and all(
                type(correction[k]) is list and len(correction[k]) == len(chart['event_realizations'])
                for k in ('attempts','draws','delayed')), 'GUITAR_HISTORY_CORRECTION_SHAPE')
    _selected_activity_counts(source,chart)
    require(type(sampling) is dict and set(sampling)=={
            f.name for f in fields(PathSamplingResult) if not f.metadata.get('omit_none')}
        and sampling['algorithm']==(ALGORITHM if correction is None else 'complete-proposal-with-shape-rejection')
        and sampling['sampling_unit']=='semantic-sounding-pitch-tuple-path','GUITAR_SAMPLING_RECEIPT_SCOPE')
    events={event['event_id']:event for event in source['events']}
    goals={goal['goal_id']:goal for goal in chart['phrase_goals']}
    starts={};cursor=Fraction(0)
    for measure in source['measures']:
        starts[measure['number']]=cursor;cursor+=_ratio(measure['duration'])
    bass={voice['voice_id'] for voice in source['voices'] if voice['role']=='bass'}
    rows=sorted(chart['event_realizations'],key=lambda row:(
        starts[events[row['event_id']]['measure_index']]+_ratio(events[row['event_id']]['onset']),
        row['voice_id'] not in bass,row['voice_id']))
    episodes=[(row['voice_id'],goals[row['goal_id']]['phrase_start'],goals[row['goal_id']]['phrase_end']) for row in rows]
    laws=laws_for(mode_for(source['score_variation']),source['score_variation']['policy']['root_seed'],
        'guitar_event_music',episodes)
    require(type(sampling['path']) is list and type(sampling['trace']) is list
        and len(sampling['path'])==len(sampling['trace'])==len(rows)
        and sampling['layer_laws']==list(laws),'GUITAR_SAMPLING_PATH_SCOPE')
    histories={};ends={};ordinals={};cost=0;path_mass=probability=target_mass=Fraction(1)
    total_mass=_ratio(sampling['total_mass']);previous_completion=total_mass
    require(total_mass>0,'GUITAR_SAMPLING_TOTAL_MASS')
    incoming={note for relation in source['relations'] if relation['kind']=='tie'
        for note in relation['note_ids'][1:]}
    part=source['parts'][0]
    locks={(row['voice_id'],row['measure_index'],_ratio(row['onset'])) for row in allocation['locks']}
    from .grammar_plan import _active
    voices={voice['voice_id']:voice for voice in source['voices']}
    for index,(row,law,step) in enumerate(zip(rows,laws,sampling['trace'],strict=True)):
        require(type(step) is dict and set(step)=={field.name for field in fields(SamplingStep)},
            'GUITAR_SAMPLING_TRACE_SHAPE')
        event=events[row['event_id']];voice=row['voice_id'];goal=goals[row['goal_id']]
        at=starts[event['measure_index']]+_ratio(event['onset'])
        history=() if ends.get(voice,at)<at else histories.get(voice,())
        current_notes=[(_base_midi(source,note),7*note['written_pitch']['octave']
            +'cdefgab'.index(note['written_pitch']['step'])+part['transposition_diatonic']) for note in event['notes']]
        pitches=tuple(sorted(p for p,_ in current_notes))
        bar=next(bar for bar in goal['bars'] if bar['measure_index']==event['measure_index'])
        require((voice,event['measure_index'],_ratio(event['onset'])) in locks
            or len(pitches)==bar.get('selected_leaf_count'),'GUITAR_SAMPLING_ACTIVITY_LEAF_COUNT')
        p,dia=(min(current_notes) if goal['role']=='bass' else max(current_notes))
        natural=pitch('cdefgab'[dia%7],dia//7,0)[0];current=(p,dia,p-natural)
        ordinal=ordinals.get(goal['goal_id'],0);ordinals[goal['goal_id']]=ordinal+1
        continuation=bool(event['notes']) and all(note['note_id'] in incoming for note in event['notes'])
        local=0
        if not continuation:
            previous=history[-1][1] if history else None
            state=_active(source['state_timeline'],voices[voice]['semantic_staff_id'],event['measure_index'],_ratio(event['onset']))
            tonic=(4*state['concert_key_fifths']+(5 if state['key_mode']=='minor' else 0))%7
            motive=goal['motive_degrees'];target=tonic+motive[ordinal%len(motive)]
            delta=motive[ordinal%len(motive)]-motive[(ordinal-1)%len(motive)] if ordinal else 0
            local=motive_cost(current,target,previous,delta)+abs(p-bar['center_midi'])
            local+=20*abs(len(pitches)-bar['target_leaf_count'])
            if previous is not None:local+=abs(p-previous[0])
            shapes=tuple(item[0] for item in history)
            local+=12*sum(shape==pitches for shape in shapes)
            local+=sum(6 for period in (2,3,4) if len(shapes)>=period and shapes[-period]==pitches)
            prior = history
            history=(*history,(pitches,current,index))[-4:]
        histories[voice]=history;ends[voice]=at+_ratio(event['duration']);cost+=local
        if correction is not None:
            from score_data_generator.notation.path_sampling import _mass_integer
            target_mass *= Fraction(1) if law=='free' else Fraction(12,12+local)**2
            delayed = correction['delayed'][index]
            eligible = {} if continuation or law=='free' else {row[2]:row[0] for row in prior[:-1]}
            attempt = correction['attempts'][index]
            draw = correction['draws'][index]
            require(type(attempt) is int and attempt >= 0 and type(draw) is int
                    and type(delayed) is list and all(type(i) is int and i in eligible for i in delayed)
                    and delayed == sorted(set(delayed)), 'GUITAR_HISTORY_CORRECTION_OWNER')
            extra = 18 * sum(eligible[i] == pitches for i in delayed)
            if scale and law != 'free':
                seed = source['score_variation']['policy']['root_seed']
                base = (12 + local - extra)**2
                proposal = Fraction(-(-(144*scale)//base), scale)
                ratio = Fraction(144, (12 + local)**2) / proposal
                expected = -1 if ratio == 1 else _mass_integer(['guitar_shape_accept', seed,
                    index, attempt, sampling['path'][:index+1]], ratio.denominator)
                require(draw == expected and draw < ratio.numerator, 'GUITAR_HISTORY_REJECTION_DRAW')
            elif extra:
                seed = source['score_variation']['policy']['root_seed']
                require(draw == _mass_integer(['guitar_shape_accept', seed, index, attempt,
                        sampling['path'][:index+1]], (12 + local)**2)
                        and draw < (12 + local - extra)**2, 'GUITAR_HISTORY_REJECTION_DRAW')
            else:
                require(draw == -1, 'GUITAR_HISTORY_UNUSED_DRAW')
            local -= extra
        edge_mass=Fraction(1) if law=='free' else (proposal if scale else Fraction(12,12+local)**2)
        completion=_ratio(step['completion_mass']);state_mass=_ratio(step['state_mass'])
        require(type(sampling['path'][index]) is int and sampling['path'][index]>=0
            and step['candidate_index']==sampling['path'][index]
            and completion>0 and state_mass==previous_completion
            and _ratio(step['edge_mass'])==edge_mass
            and _ratio(step['probability'])==edge_mass*completion/state_mass,
            'GUITAR_SAMPLING_ACTUAL_HISTORY_WEIGHT')
        require(type(step['draw']) is int and type(step['integer_mass']) is int
            and 0<=step['draw']<step['integer_mass'],'GUITAR_SAMPLING_DRAW_BOUND')
        path_mass*=edge_mass;probability*=_ratio(step['probability']);previous_completion=completion
    require(previous_completion==1 and sampling['total_cost']==allocation['objective_cost']==cost
        and _ratio(sampling['path_mass'])==path_mass and _ratio(sampling['probability'])==probability==path_mass/total_mass,
        'GUITAR_SAMPLING_ACTUAL_COST_AND_PROBABILITY')
    if correction is not None:
        require(_ratio(correction['target_path_mass']) == target_mass, 'GUITAR_HISTORY_TARGET_WEIGHT')
    return dict(status='ACTUAL_SAMPLED_PITCH_HISTORY_AND_TRACE_VERIFIED',sampling_unit=sampling['sampling_unit'],
        **({'trace_masses':'PROPOSAL_ONLY','target_normalization':'NOT_COMPUTED'} if correction else {}),
        objective_cost=cost,complete_domain_reconstruction='SHARED_PURE_OWNER_REPLAY',
        global_optimum='NOT_CLAIMED',resource_multiplicity='EXISTENTIAL_NOT_MASS')


def _cadence_leaves(source, event, joint):
    if not joint:return event['notes']
    bass={v['voice_id'] for v in source['voices'] if v['role']=='bass'}
    at=_ratio(event['onset'])
    return event['notes']+[n for row in source['events'] if row['voice_id'] in bass
        and row['measure_index']==event['measure_index']
        and _ratio(row['onset'])<=at<_ratio(row['onset'])+_ratio(row['duration']) for n in row['notes']]


def _base_midi(source, note):
    from score_data_generator.notation.harmonics import mapping_offset
    return note['sounding_midi'] - mapping_offset(source,note['note_id'])
