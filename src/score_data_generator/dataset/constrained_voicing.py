"""Independent reconstruction of lane domains, complete DP and timed bridges."""
from score_data_generator.notation.variation_context import form_graph
from fractions import Fraction
from itertools import product
from dataclasses import dataclass
from .contract import require
from .grouped_graph import _ratio
from .grammar_plan import _active
from score_data_generator.notation.constrained_voicing import (POLICY,ALGORITHM,TONAL_ALGORITHM,DEVELOPMENT_ALGORITHM,CONTEXTUAL_ALGORITHMS,normalize,
    slot_for,candidates,bridge,transition_cost,monophonic_suffix_masks,Candidate)
from score_data_generator.notation.voicing import pitch


class _ReaderEdges:
    """One sampled graph's pure costs, one layer's leaves, one state's lane maps."""

    def __init__(self, roles):
        from score_data_generator.notation.constrained_voicing import BoundedTransitionCost
        self.kernel = BoundedTransitionCost(roles)
        self.layer = None

    def prepare(self, layer, group, state, time, future):
        if layer != self.layer:
            from score_data_generator.notation.role_motion import layer_history_canonicalizer
            self.layer = layer
            self.state = None
            self.current_keys = {}
            self.canonicalize = layer_history_canonicalizer(future)
            self.leaves = {}
            # Cache individual domain rows, never the Cartesian product.
            remaining = 4096
            for key, _, _, voice, _, domain in group:
                count = sum(len(candidate.leaves) for candidate in domain)
                if count <= remaining:
                    self.leaves[key] = tuple(tuple((voice['voice_id'] + ':' + lane, pitch)
                        for lane, _, pitch in candidate.leaves) for candidate in domain)
                    remaining -= count
        if self.state is not state:
            self.state = state
            self.previous = {row[0]: row[1:4] for row in state}
            self.rows = {row[0]: row for row in state}
            self.active = frozenset(row[0] for row in state if row[4] > time)
            self.previous_key = self.kernel.previous(self.previous)

    def transition(self, option, attack):
        current = self.current_keys.get(option)
        if current is None:
            current = self.kernel.current(attack)
            if len(self.current_keys) < self.kernel.max_entries:
                self.current_keys[option] = current
        return self.kernel(self.previous_key, current)


@dataclass(frozen=True, slots=True, eq=False)
class _ReaderPath:
    """Independent path prefix; ranks compare equal-length index sequences."""
    cost: int
    previous: "_ReaderPath | None"
    candidate_index: int
    rank: int


def _rank_reader_paths(retained):
    """Assign lexical ranks without changing the DP's insertion/visit order.

    Retained proposals contain ((cost, prefix rank, candidate index), prefix).
    Ranking excludes cost: only actual complete candidate-index paths define
    the lexical tie-break. No opaque state is sorted or compared here.
    """
    ranks = {pair: rank for rank, pair in enumerate(sorted({
        (priority[1], priority[2]) for priority, _previous in retained.values()}))}
    return {state: _ReaderPath(priority[0], previous, priority[2],
        ranks[priority[1], priority[2]])
        for state, (priority, previous) in retained.items()}


def _reader_path_indices(path):
    """Reconstruct only the final selected path, never each legal proposal."""
    indices = []
    while path.previous is not None:
        indices.append(path.candidate_index)
        path = path.previous
    return list(reversed(indices))


def _profile_row_data(group):
    """Reconstruct active-layer constants from independently checked domains."""
    if sum(len(row[-1]) for row in group) > 4096:
        return {}  # No domain truncation: uncached edges retain all candidates.
    return {key: (end-start, tuple(
        (tuple((voice['voice_id']+':'+lane, p) for lane, _, p in c.leaves),
            tuple(c.pitches)) for c in domain))
        for key, start, end, voice, part, domain in group}

def selected(source):return source.get('voicing',{}).get('policy',{}).get('policy_id')==POLICY


def expected_passings(source):
    if not selected(source):return {},[]
    value=source['voicing']['policy'];hp=source['structured_harmony']['policy']
    from .accompaniment_patterns import ordinary_beam_ids
    display_beams = ordinary_beam_ids(source) if value['passing']['windows'] else frozenset()
    harmonies={r['event_id']:h for r,h in zip(hp['events'],source['harmonies'],strict=True)}
    declarations={r['event_id']:r for r in hp['events']};voices={v['voice_id']:v for v in source['voices']}
    events={(e['voice_id'],e['measure_index'],_ratio(e['onset'])):e for e in source['events']}
    result={};receipts=[]
    for window in value['passing']['windows']:
        if window['voice_id'] not in voices:
            require(source.get('view_projection') is not None,'PASSING_VOICE_OWNER');continue
        a,b=harmonies[window['from_harmony']],harmonies[window['to_harmony']]
        voice=voices[window['voice_id']];number=a['anchor']['measure_index']
        require(voice['role']=='bass' and b['anchor']['measure_index']==number+1
            and _ratio(a['anchor']['onset'])==_ratio(b['anchor']['onset'])==0
            and a['harmony_kind']==b['harmony_kind']=='chord','PASSING_STRUCTURAL_WINDOW')
        state=_active(source['state_timeline'],voice['semantic_staff_id'],number,Fraction(0))
        destination=_active(source['state_timeline'],voice['semantic_staff_id'],number+1,Fraction(0))
        require(all(state[k]==destination[k] for k in ('concert_key_fifths','key_mode','minor_policy','meter_count','meter_unit','beat_groups')),
            'PASSING_STATE_BOUNDARY')
        def structural(ref,h):
            spec=declarations[ref]['bass'];require(spec is not None,'PASSING_NC_FORBIDDEN')
            return pitch(h['bass_step'] or h['root_step'],spec['octave'],h['bass_alter'] if h['bass_step'] else h['root_alter'])
        start=structural(window['from_harmony'],a);target=structural(window['to_harmony'],b)
        values=bridge(start,target,window['kind'],len(window['interior_onsets']),state)
        times=[Fraction(0),*(Fraction(*x) for x in window['interior_onsets']),_ratio(a['duration'])]
        require(times==sorted(set(times)) and times[-1]==_ratio(source['measures'][number-1]['duration']),
            'PASSING_INTERVAL_CLOSURE')
        bar=[e for e in source['events'] if e['voice_id']==voice['voice_id'] and e['measure_index']==number]
        require([(_ratio(e['onset']),_ratio(e['duration'])) for e in bar]==list(zip(times[:-1],
            (b-a for a,b in zip(times,times[1:])))),'PASSING_ACTUAL_ATTACK_TIME')
        for event,value_ in zip(bar,(start,*values),strict=True):
            require(event['kind']=='note' and len(event['notes'])==1
                and (event['beam_group_id'] is None or event['beam_group_id'] in display_beams)
                and event['tuplet_group_id'] is None and event['notes'][0]['sounding_midi']==value_[0],
                'PASSING_ACTUAL_NOTE')
        endpoints=[events[voice['voice_id'],number,Fraction(0)],events[voice['voice_id'],number+1,Fraction(0)]]
        require(endpoints[-1]['notes'][0]['sounding_midi']==target[0],'PASSING_ACTUAL_TARGET')
        affected={e['event_id'] for e in bar}|{e['event_id'] for e in endpoints}
        require(not any(r['kind']=='tie' and set(r['event_ids'])&affected for r in source['relations']),
            'PASSING_HELD_TIE_CUT')
        for t,p in zip(times[1:-1],values,strict=True):result[voice['voice_id'],number,t]=p
        receipts.append({'window_id':window['window_id'],'function':'passing','from_harmony':a['harmony_id'],'to_harmony':b['harmony_id'],
            'anchor_event_ids':[e['event_id'] for e in endpoints],'interior_event_ids':[e['event_id'] for e in bar[1:]],
            'interior_note_ids':[e['notes'][0]['note_id'] for e in bar[1:]]})
    return result,receipts


def _leaf(lane,degree,value,part):
    dia=value[1]-part['transposition_diatonic']; natural=pitch('cdefgab'[dia%7],dia//7,0)
    alter=value[0]-part['transposition_semitones']-natural[0]
    return {'lane_id':lane,'degree':degree,'written_pitch':{'step':'cdefgab'[dia%7],'octave':dia//7,'alter':alter},'sounding_midi':value[0]}


def _observed_transfer(source, transfer):
    """Read both real owners, attacks and metric proportions from the package."""
    from itertools import pairwise
    parts = {p['part_id']:p for p in source['parts']}
    voices = {v['voice_id']:v for v in source['voices']}
    events = {(e['voice_id'],e['measure_index'],_ratio(e['onset'])):e
              for e in source['events'] if e['notes']}
    tied = {n for r in source['relations'] if r['kind']=='tie' for n in r['note_ids'][1:]}
    starts = {}
    time = Fraction(0)
    for bar in source['measures']:
        starts[bar['number']] = time
        time += _ratio(bar['duration'])
    result = {}
    for name, role in (('statement','melody'),('answer','support')):
        keys = transfer[name]
        voice = voices[keys[0][0]]
        require(3 <= len(keys) <= 5 and voice['role']==role and
                all(k in events and k[0]==voice['voice_id'] for k in keys), 'TRANSFER_OWNERS')
        part = parts[voice['part_id']]
        times, pitches, ids = [], [], []
        for key in keys:
            event = events[key]
            require(len(event['notes'])==1 and event['notes'][0]['note_id'] not in tied,
                    'TRANSFER_FRESH_ATTACKS')
            note = event['notes'][0]
            wp = note['written_pitch']
            degree = 7*wp['octave'] + 'cdefgab'.index(wp['step']) + part['transposition_diatonic']
            pitches.append((note['sounding_midi'],degree)[transfer['axis']])
            ids.append(event['event_id'])
            times.append(starts[event['measure_index']]+_ratio(event['onset']))
        gaps = [b-a for a,b in pairwise(times)]
        steps = [b-a for a,b in pairwise(pitches)]
        require(min(gaps)>0 and all(steps), 'TRANSFER_ATTACK_SEQUENCE')
        if name == 'statement':
            call_gaps, call_steps = gaps, steps
            if transfer.get('backward'):
                call_gaps = call_gaps[::-1]
                call_steps = [-s for s in reversed(call_steps)]
            last_call = times[-1]
        else:
            require(times[0]>last_call and len(gaps)==len(call_gaps),'TRANSFER_SEQUENCE')
            require(steps == [s*transfer['direction'] for s in call_steps], 'TRANSFER_INTERVALS')
            scale = gaps[0]/call_gaps[0]
            require(gaps==[g*scale for g in call_gaps], 'TRANSFER_TIMING')
        result[name+'_events'] = ids
    return dict(result, direction=transfer['direction'], steps=call_steps,
                backward=transfer.get('backward',False),
                interval_unit=('semitone','diatonic')[transfer['axis']],
                time_scale=[scale.numerator,scale.denominator])


def validate(source):
    from .validation_session import source_validation_result
    return source_validation_result("constrained_voicing", "exact_source_selection_v2",
        source, _validate_uncached)


def _validate_uncached(source):
    if 'fingering_plan' in source:
        from score_data_generator.notation.fingering_plan import origin_source
        source = origin_source(source)
    if 'piano_hand_plan' in source:
        # A declared hand annotation owns a new document identity; existing
        # voicing leaves keep the independently bound music-origin namespace.
        from score_data_generator.notation.piano_hand_plan import origin_source
        source = origin_source(source)
    from score_data_generator.notation.planned_ottava import undisplaced_source
    source = undisplaced_source(source)
    occupancy = {}
    if 'texture_groups' in source['voicing']:
        source = _texture_graph_source(source, occupancy)
    plan=source['voicing'];hp=source['structured_harmony']['policy'];spec=plan['policy']
    from score_data_generator.notation.constrained_voicing import check_arrangement_binding, requires_melody_ceiling
    check_arrangement_binding(spec, source['family'], source.get('instrumentation'), source.get('score_variation'))
    from score_data_generator.notation.selection_law import mode_for,laws_for
    selection_mode=mode_for(source.get('score_variation'))
    tonal=spec['algorithm'] in CONTEXTUAL_ALGORITHMS
    from score_data_generator.notation.constrained_voicing import STRICT_ALGORITHM
    strict=spec['algorithm']==STRICT_ALGORITHM
    development=spec['algorithm']==DEVELOPMENT_ALGORITHM or (tonal and 'development' in source.get('score_variation',{}))
    from score_data_generator.notation.role_motion import selected as role_selected, ALGORITHM as ROLE_ALGORITHM, history_edge
    role_motion=role_selected(source.get('score_variation'))
    require((spec['algorithm']==ROLE_ALGORITHM)==role_motion,'ROLE_MOTION_ALGORITHM_BINDING')
    from score_data_generator.notation.musical_variety import GRAPH_LIMITS
    from score_data_generator.notation.graph_profiles import (
        CandidateProduct, profile_limits, selected_profile, current_observer,
        layer_candidates, cached_state, raw_state,
    )
    search_profile = spec.get('search_profile')
    require(search_profile == selected_profile(source.get('score_variation')),
        'CONSTRAINED_SEARCH_PROFILE_SELECTION_BINDING')
    graph_limits=(profile_limits(search_profile) if search_profile is not None else
        GRAPH_LIMITS if role_motion else (1024,64,65536,8388608))
    observer = current_observer()
    if development:require('development' in source.get('score_variation',{}),'CONSTRAINED_DEVELOPMENT_CONTEXT')
    if tonal:
        from score_data_generator.notation.tonal_grammar import harmonic_context,resolution_valid,selected as tonal_selected
        require(tonal_selected(source.get('score_variation')),'CONSTRAINED_TONAL_CONTEXT')
        contexts=harmonic_context(source['score_variation']['theory'],source['harmonies'],hp,selection=source['score_variation'])
    receipt_key='sampling' if selection_mode is not None else 'optimization'
    require(set(plan)=={'policy','realizations','passings',receipt_key} and normalize(spec,hp)==spec,
        'CONSTRAINED_TYPED_PLAN')
    from score_data_generator.notation.music_features import presentation_for
    presentation_for(source)
    stages=source['composition']['resolved_music']['stages'];rows=[r for r in stages if r['stage_id']=='voicing']
    require(len(rows)==1 and rows[0]['algorithm']==POLICY and rows[0]['owner']=='composition.voicing',
        'CONSTRAINED_STAGE_BINDING')
    principal=source['composition']['principal_source_id'];identity=source['score_id']
    require(principal!=identity and source.get('family') in {'piano_grand_staff','ensemble_score_bounded'},
        'CONSTRAINED_DERIVED_IDENTITY')
    passing,expected_bridge=expected_passings(source)
    projected=source.get('view_projection') is not None
    if not projected:require(plan['passings']==expected_bridge,'PASSING_REALIZATION_RECONSTRUCTED')
    parts={p['part_id']:p for p in source['parts']};voices={v['voice_id']:v for v in source['voices']}
    harmonies={h['harmony_id']:(r,h) for r,h in zip(hp['events'],source['harmonies'],strict=True)}
    starts={};cursor=Fraction(0)
    for m in source['measures']:starts[m['number']]=cursor;cursor+=_ratio(m['duration'])
    from score_data_generator.notation.developed_bass import joint_members_selected
    joint_bass_voices = frozenset()
    if joint_members_selected(source.get('score_variation')):
        grammar = source['grammar_plan']['policy']
        excluded = {w['voice_id'] for w in spec['passing']['windows']}
        excluded.update(t['voice_id'] for t in grammar.get('state_context', {}).get('ties', ()))
        if 'relation:tie' in grammar.get('rhythm_targets', ()):
            excluded.update(v['voice_id'] for v in voices.values() if v['role'] == 'bass')
        joint_bass_voices = frozenset(v['voice_id'] for v in voices.values()
            if v['role'] == 'bass' and v['voice_id'] not in excluded)
    from score_data_generator.notation.constrained_voicing import attack_slot, displaced_inner_turns
    cells = ((e['voice_id'], e['measure_index'], _ratio(e['onset']), _ratio(e['duration']),
              e['kind'] == 'rest') for e in source['events'] if voices[e['voice_id']]['role'] == 'support')
    displaced = displaced_inner_turns(spec, hp, cells)
    decisions=[];melody=[];expected=[];actual={};roles={};used=set();bass_attacks={}
    for event in source['events']:
        voice=voices[event['voice_id']];part=parts[voice['part_id']]
        if development and part.get('sound_kind')=='unpitched':continue
        key=event['voice_id'],event['measure_index'],_ratio(event['onset'])
        start=starts[key[1]]+key[2];end=start+_ratio(event['duration'])
        if not event['notes']:continue
        if voice['role']=='melody' and not strict:
            melody.append((start,end,tuple(n['sounding_midi'] for n in event['notes'])))
            require(principal in event['event_id'],'CONSTRAINED_FROZEN_MELODY_ID');continue
        matches=[(r,h) for r,h in harmonies.values() if r['measure_index']==key[1]
            and Fraction(*r['onset'])<=key[2] and key[2]+_ratio(event['duration'])<=Fraction(*r['onset'])+Fraction(*r['duration'])]
        require(len(matches)==1,'CONSTRAINED_HARMONIC_INTERVAL');declaration,h=matches[0]
        if voice['role']=='bass':
            bass=declaration['bass'];require(bass is not None,'CONSTRAINED_NC_BASS_SOUND')
            from score_data_generator.notation.developed_bass import selected as developed, joint_member_domain
            if developed(source.get('score_variation')) and key not in passing:
                from score_data_generator.notation.register_plan import window_for
                phrase=next(p for p in source['grammar_plan']['phrases'] if p['voice_id']==voice['voice_id']
                    and p['start_measure']<=key[1]<=p['end_measure'])
                count_key=voice['voice_id'],h['harmony_id']
                values=joint_member_domain(source['score_variation'],voice['voice_id'],key[1],
                    bass_attacks.get(count_key,0),h,declaration,window_for(source['register_plan'],voice['voice_id'],key[1]),
                    cadence=phrase['cadence']!='continuation' and key[1]==phrase['end_measure']
                        and key[2]+_ratio(event['duration'])==_ratio(source['measures'][key[1]-1]['duration']),
                    joint=voice['voice_id'] in joint_bass_voices)
                domain=tuple(Candidate((('bass',degree,p),),(('bass',degree,p),),None) for degree,p in values)
                bass_attacks[count_key]=bass_attacks.get(count_key,0)+1
            else:
                value=passing.get(key) or pitch(h['bass_step'] or h['root_step'],bass['octave'],h['bass_alter'] if h['bass_step'] else h['root_alter'])
                domain=(Candidate((('bass',1,value),),(('bass',1,value),),None),)
            role='bass'
        else:
            slot=slot_for(spec,voice['voice_id'],declaration['event_id']);used.add((voice['voice_id'],declaration['event_id']))
            require((voice['role']=='broken_chord')==(slot['placement']!='single'),'CONSTRAINED_ROLE_OCCURRENCE')
            low,high=slot['register']
            require('register_plan' in source or part['instrument_id']!='piano' or 48<=low<=high<=79,'CONSTRAINED_REGISTER')
            actual_slot = attack_slot(slot, declaration, key[2], _ratio(event['duration']), displaced=displaced)
            domain=candidates(h['root_step'],h['root_alter'],hp['symbols'][declaration['recipe_ref']],hp['policy_id'],actual_slot)
            bounds=part['declared_range']
            domain=tuple(c for c in domain if all(bounds['sounding_min']<=p[0]<=bounds['sounding_max']
                and bounds['written_min']<=p[0]-part['transposition_semitones']<=bounds['written_max'] for p in c.pitches))
            role='melody' if voice['role']=='melody' else 'accompaniment'
            require(identity in event['event_id'],'CONSTRAINED_TARGET_IDENTITY')
        if 'register_plan' in source:
            from score_data_generator.notation.register_plan import window_for
            window = window_for(source['register_plan'], voice['voice_id'], event['measure_index'])
            domain = tuple(c for c in domain if all(window['sounding_min'] <= p[0] <= window['sounding_max']
                and window['written_min'] <= p[0] - part['transposition_semitones'] <= window['written_max'] for p in c.pitches))
        require(domain,'CONSTRAINED_DOMAIN_EMPTY')
        matches=[]
        for index,c in enumerate(domain):
            leaves=[_leaf(l,d,p,part) for l,d,p in c.leaves]
            if [(r['written_pitch'],r['sounding_midi']) for r in leaves]==[(n['written_pitch'],n['sounding_midi']) for n in event['notes']]:
                matches.append(index)
        require(len(matches)==1,'CONSTRAINED_ACTUAL_CANDIDATE')
        chosen=domain[matches[0]]
        if role!='bass':
            expected.append({'voice_id':voice['voice_id'],'harmony_id':h['harmony_id'],'measure_index':key[1],
                'onset':event['onset'],'end':{'numerator':(key[2]+end-start).numerator,'denominator':(key[2]+end-start).denominator},
                'event_id':event['event_id'],'note_ids':[n['note_id'] for n in event['notes']],
                'precursor':[_leaf(l,d,p,part) for l,d,p in chosen.precursor],
                'final_leaves':[_leaf(l,d,p,part) for l,d,p in chosen.leaves],
                'moved_lane':chosen.moved_lane,'candidate_count':len(domain)})
        for c in domain:
            for lane,_,p in c.leaves:roles[voice['voice_id']+':'+lane]=role
        decisions.append((key,start,end,voice,part,domain));actual[key]=matches[0]
    # Producer binds realizations in rhythmic voice order; source events use
    # the same original order. Never sort lanes by pitch to change identity.
    actual_rows=[r for r in plan['realizations'] if r['voice_id'] in voices]
    require(actual_rows==expected,'CONSTRAINED_REALIZATIONS_RECONSTRUCTED')
    if projected:
        return {'status':'PROJECTED_LEAVES_VALIDATED','whole_graph':'VALIDATED_ON_ORIGINAL_SOURCE_AUTHORITY'}
    expected_slots={(s['voice_id'],s['harmony_ref']) for s in spec['slots']}
    require(used<=expected_slots if tonal else used==expected_slots,'CONSTRAINED_UNUSED_SLOT')
    times=sorted({r[1] for r in decisions});groups=[tuple(r for r in decisions if r[1]==t) for t in times]
    require(1<=len(groups)<=1024 and sum(len(e['notes']) for e in source['events'])<=8192,'CONSTRAINED_WORK_BOUND')
    layers=[]
    for group in groups:
        size=1
        for row in group:size*=len(row[-1])
        require(size<=8388608,'CONSTRAINED_TRANSITION_BOUND')
        layers.append(CandidateProduct(tuple(len(r[-1]) for r in group)) if search_profile is not None
            else tuple(product(*(range(len(r[-1])) for r in group))))
    # Independent Bellman table: ranked path prefixes and the complete last/held
    # state, without importing the producer's solver or prepared cells.
    response_targets={};role_context={};structural={}
    if role_motion:
        from score_data_generator.notation.tonal_grammar import metric_groups
        from score_data_generator.notation.advanced_tonality import held_measure
        metric=metric_groups(source['score_variation']['meter'])
        strong={sum(metric[:i],Fraction(0)) for i in range(len(metric))}
        bar_roles={(b['voice_id'],b['measure_index']):b['phrase_role'] for b in source['score_variation']['bars']}
        for key,start,end,voice,part,domain in decisions:
            role_context[key]=(bar_roles[key[:2]],held_measure(source['score_variation']['theory'],voice['voice_id'],key[1]))
            structural[key]=key[2] in strong or any(h['anchor']['measure_index']==key[1]
                and _ratio(h['anchor']['onset'])==key[2] for h in source['harmonies'])
    if development:
        form=source['grammar_plan']['policy']['section_form'];ordinals={}
        from .grammar_plan import _active
        from score_data_generator.notation.phrase_texture import support_motives
        support = support_motives(source['score_variation']['development'],form)
        for key,start,end,voice,part,domain in decisions:
            if voice['role']!='support':continue
            sec=next(s for s in source['score_variation']['sections'] if s['start_measure']<=key[1]<s['start_measure']+s['measure_count'])
            identifier,material = support.get(key[:2],
                (sec['section_id'],form['motives']['develop_'+sec['section_id']]))
            marker=voice['voice_id'],identifier;ordinal=ordinals.get(marker,0)
            ordinals[marker]=ordinal+int(not role_motion or structural[key])
            state=_active(source['state_timeline'],voice['semantic_staff_id'],key[1],key[2])
            response_targets[key]=((4*state['concert_key_fifths']+(5 if state['key_mode']=='minor' else 0))%7+material[ordinal%len(material)],
                material[ordinal%len(material)]-material[(ordinal-1)%len(material)] if ordinal else None)
    # Reconstruct static sustain ceilings from the actual source, without the
    # producer's schedule/solver or any persisted validation authority.
    row_harmonies={};melody_allowed={}
    from score_data_generator.notation.phrase_texture import mobile_register
    from score_data_generator.notation.accompaniment_patterns import piano_spacing, occupancy_key
    use_spacing = source['family'] == 'piano_grand_staff' and mobile_register(source.get('score_variation'))
    piano_costs = {}
    if tonal:
        for key,start,end,voice,part,domain in decisions:
            row_harmonies[key]=next(h for h in source['harmonies'] if h['anchor']['measure_index']==key[1]
                and _ratio(h['anchor']['onset'])<=key[2]<_ratio(h['anchor']['onset'])+_ratio(h['duration']))
    from score_data_generator.notation.role_motion import future_history_domains,canonical_history
    if role_motion:
        history_layers=[{
            voice['voice_id']+':'+lane:(frozenset(p[0] for c in domain
                for name,_,p in c.leaves if name==lane),role_context[key][1])
            for key,start,end,voice,part,domain in group
            for lane in {name for c in domain for name,_,_ in c.leaves}}
            for group in groups]
        future_history=future_history_domains(history_layers)
        from functools import lru_cache
        history_edge=lru_cache(maxsize=8192)(history_edge)
        raw_resolution=resolution_valid
        @lru_cache(maxsize=4096)
        def role_resolution(a,b,before,after):
            return raw_resolution(a,b,contexts[before],contexts[after])
        for key,start,end,voice,part,domain in decisions:
            row_harmonies[key]=next(h for h in source['harmonies'] if h['anchor']['measure_index']==key[1]
                and _ratio(h['anchor']['onset'])<=key[2]<_ratio(h['anchor']['onset'])+_ratio(h['duration']))
            if (len(parts)>1 or form_graph(source.get('score_variation'))) and requires_melody_ceiling(
                    spec, voice['role'], part['instrument_id']):
                if use_spacing and voice['role'] == 'broken_chord':
                    melody_allowed[key], piano_costs[key] = piano_spacing(
                        tuple(tuple(p[0] for p in c.pitches) for c in domain),
                        start, end, melody, occupancy.get(key, ()))
                    continue
                ceiling=min((min(v) for a,b,v in melody if a<end and start<b),default=None)
                melody_allowed[key]=tuple(ceiling is None or max(c.pitches)[0]<ceiling for c in domain)
    suffix_masks={}
    if selection_mode is not None and role_motion and joint_members_selected(source.get('score_variation')):
        masks=monophonic_suffix_masks(tuple((voice['voice_id'],start,
            ('bass' if voice['role']=='bass' else 'melody' if voice['role']=='melody' else 'accompaniment'),row_harmonies[key]['harmony_id'],
            tuple(c.leaves for c in domain),melody_allowed.get(key,(True,)*len(domain)))
            for key,start,end,voice,part,domain in decisions),contexts)
        suffix_masks={row[0]:mask for row,mask in zip(decisions,masks,strict=True)}
        if spec.get('arrangement_order')=='instrumental_roles':
            future_history=future_history_domains(history_layers,policy=spec,candidate_layers=[{
                voice['voice_id']+':'+lane:(frozenset(p[0] for i,c in enumerate(domain)
                    if i in suffix_masks[key] for name,_,p in c.leaves if name==lane),
                    role_context[key][1])+((end-start,) if all(
                        any(name==lane for name,_,_ in c.leaves) for c in domain) else ())
                for key,start,end,voice,part,domain in group
                for lane in {name for c in domain for name,_,_ in c.leaves}}
                for group in groups])
    coverage_enabled=tonal and (selection_mode is not None or (
        source.get('score_variation',{}).get('policy',{}).get('policy_id')=='rule-sampled-varied-tonal-music-v4' and any(
            h.get('advanced') or h.get('tendency_arrival') for h in contexts.values())))
    initial=()
    transfer = None
    if coverage_enabled:
        from score_data_generator.notation.tonal_coverage import prepare, bind_attack_coverage
        heard={}
        statement={}
        for event in source['events']:
            voice=voices[event['voice_id']]
            if voice['role']!='melody':continue
            part=parts[voice['part_id']]
            h=next(h for h in source['harmonies'] if h['anchor']['measure_index']==event['measure_index']
                and _ratio(h['anchor']['onset'])<=_ratio(event['onset'])<_ratio(h['anchor']['onset'])+_ratio(h['duration']))
            for note in event['notes']:
                w=note['written_pitch'];dia=7*w['octave']+'cdefgab'.index(w['step'])+part['transposition_diatonic']
                natural=pitch('cdefgab'[dia%7],dia//7,0)[0]
                heard.setdefault(h['harmony_id'],[]).append((note['sounding_midi'],dia,note['sounding_midi']-natural))
                if len(event['notes'])==1:
                    statement[event['voice_id'],event['measure_index'],_ratio(event['onset'])] = heard[h['harmony_id']][-1]
        if suffix_masks and spec.get('arrangement_order') == 'instrumental_roles':
            from score_data_generator.notation.phrase_transfer import reserve_transfer
            transfer = reserve_transfer(source['score_variation'], contexts, heard, statement,
                ((key,start,end,voice['role'],row_harmonies[key]['harmony_id'],domain)
                 for key,start,end,voice,part,domain in decisions), suffix_masks)
            if transfer is not None:
                observations = []
                used = set()
                for link in (transfer, *transfer.get('echoes', ())):
                    require(used.isdisjoint(link['answer']) and
                            all(actual[k] in suffix_masks[k] for k in link['answer']), 'TRANSFER_TARGET')
                    used.update(link['answer'])
                    observations.append(_observed_transfer(source, link))
                transfer = dict(observations[0],echoes=observations[1:])
        coverage,cover=prepare(contexts,heard,[{row_harmonies[r[0]]['harmony_id'] for r in g} for g in groups])
        initial=((),coverage)
    def compute_sampled_graph(graph_source):
        # Rebuild every edge from independently checked source domains. The
        # shared pure sampler owns probability arithmetic, never musical truth.
        # Only the independently reconstructed next-domain suffix equivalence
        # may normalize history. No optimizer dominance or cheapest prefix.
        from score_data_generator.notation.path_sampling import sample_paths,result_mapping,role_edge_storage
        from .functional_dialogue import reply_endings
        answer_endings = reply_endings(graph_source)
        seed=graph_source['score_variation']['policy']['root_seed']
        episodes=tuple(tuple(sorted({harmonies[row_harmonies[row[0]]['harmony_id']][0]['event_id']
            if tonal else next(r['event_id'] for r,h in harmonies.values()
                if h['anchor']['measure_index']==row[0][1]
                and _ratio(h['anchor']['onset'])<=row[0][2]<_ratio(h['anchor']['onset'])+_ratio(h['duration']))
            for row in group})) for group in groups)
        laws=laws_for(selection_mode,seed,'constrained_voicing',episodes)
        address=[seed,'constrained_voicing',[(v['voice_id'],v['role']) for v in graph_source['voices']]]
        edge_storage = role_edge_storage(spec)
        # Exact lane arithmetic is reusable for the piano graph as well. The
        # storage format only governs persistence of the graph's path masses.
        cached = _ReaderEdges(roles) if role_motion and search_profile is not None else None
        if cached is not None:
            # One attack row participates in many simultaneous selections.
            # This cache is local to the reader's own reconstructed domains.
            # A lane's previous release, spelling, harmony and motion memory
            # are part of the key. Chord coverage and ordering stay per edge.
            facts = {key: (end-start, end, voice['role'], row_harmonies[key]['harmony_id'])
                     for key,start,end,voice,_,_ in decisions}

            @lru_cache(maxsize=8192)
            def lane_update(key, identifier, pitch, old):
                duration, end, role, harmony = facts[key]
                if old is not None and (role != 'bass' or contexts[old[5]].get('advanced')):
                    if not role_resolution(old[1:4], pitch, old[5], harmony):
                        return None
                row = (identifier, *pitch, end, harmony)
                if role not in ('support','bass'):
                    return row, 0
                phrase_role, held = role_context[key]
                history, penalty = history_edge(old, pitch, duration, phrase_role, held=held)
                return (*row, history), penalty
        if coverage_enabled:
            def attack_map(layer, option):
                attacks={}
                for row,choice in zip(groups[layer],option,strict=True):
                    attacks.setdefault(row_harmonies[row[0]]['harmony_id'],[]).extend(row[-1][choice].pitches)
                return attacks
            cover_attack = bind_attack_coverage(cover, attack_map, enabled=cached is not None)
        def advance(graph_state,option,layer):
            group=groups[layer];time=times[layer]
            if suffix_masks and any(choice not in suffix_masks[row[0]]
                    for row,choice in zip(group,option,strict=True)):
                return None
            state,coverage=graph_state if coverage_enabled else (graph_state,None)
            if coverage_enabled:
                covered=cover_attack(layer,option,coverage)
                if covered is None:return None
            if cached is not None:
                cached.prepare(layer, group, state, time, future_history[layer])
                previous = cached.previous
                updated = cached.rows.copy()
            else:
                previous={row[0]:row[1:4] for row in state}
                updated={row[0]:row for row in state}
            attack={};valid=True;role_cost=0
            for row,choice in zip(group,option,strict=True):
                key,start,end,voice,part,domain=row;candidate=domain[choice]
                if key in answer_endings:
                    old_top = max(previous[voice['voice_id'] + ':' + lane][0]
                        for lane, _, _ in candidate.leaves)
                    goal = answer_endings[key]
                    delta = max(p[0] for p in candidate.pitches) - old_top
                    if (goal == 'bass_anchor' and candidate.leaves[0][1] != 1
                            or goal == 'common_tone' and delta != 0
                            or type(goal) is int and delta * goal <= 0):
                        return None
                leaves = cached.leaves[key][choice] if cached is not None and key in cached.leaves else (
                    (voice['voice_id']+':'+lane,p) for lane,_,p in candidate.leaves)
                for identifier,p in leaves:
                    if cached is None or identifier in attack:
                        available = identifier not in updated or updated[identifier][4] <= time
                    else:
                        available = identifier not in cached.active
                    require(available,'CONSTRAINED_OVERLAPPING_ATTACK')
                    if cached is not None:
                        update = lane_update(key, identifier, p, updated.get(identifier))
                        if update is None:
                            return None
                        updated[identifier], penalty = update
                        attack[identifier] = p
                        role_cost += penalty
                        continue
                    if not tonal:
                        updated[identifier]=(identifier,*p,end);attack[identifier]=p
                        continue
                    h=row_harmonies[key]
                    if identifier in updated and (voice['role']!='bass' or contexts[updated[identifier][5]].get('advanced')) and not (
                            role_resolution(previous[identifier],p,updated[identifier][5],h['harmony_id']) if role_motion else
                            resolution_valid(previous[identifier],p,contexts[updated[identifier][5]],contexts[h['harmony_id']])):
                        valid=False
                    memory=()
                    if role_motion and voice['role'] in ('support','bass'):
                        phrase_role,held=role_context[key]
                        remembered,penalty=history_edge(updated.get(identifier),p,end-start,phrase_role,held=held)
                        memory=(remembered,);role_cost+=penalty
                    updated[identifier]=(identifier,*p,end,h['harmony_id'],*memory);attack[identifier]=p
                if role_motion:
                    if key in melody_allowed and not melody_allowed[key][choice]:valid=False
                    if key in piano_costs:
                        role_cost += piano_costs[key][choice]
                elif (len(parts)>1 or form_graph(graph_source.get('score_variation'))) and requires_melody_ceiling(
                        spec, voice['role'], part['instrument_id']) and any(
                        a<end and start<b and max(candidate.pitches)[0]>=min(values) for a,b,values in melody):valid=False
            # Every new attack has positive duration by construction. Keep
            # half-open lifetime tests for carried rows in prepare(), once
            # for the same incoming state and onset.
            sounding=([row for lane,row in updated.items() if lane in attack or lane in cached.active]
                if cached is not None else [row for row in updated.values() if row[4]>time])
            low=[row[1] for row in sounding if roles[row[0]]=='bass']
            upper=[row[1] for row in sounding if roles[row[0]]=='accompaniment']
            if low and upper and max(low)>=min(upper):valid=False
            if strict:
                from score_data_generator.notation.strict_voices import valid as strict_valid,goal
                harmony=next(context for context in contexts.values() if context['measure_index']==group[0][0][1]
                    and Fraction(*context['onset'])<=group[0][0][2]<Fraction(*context['onset'])+_ratio(context['duration']))
                before=contexts[state[0][5]] if state else None
                if not strict_valid(previous,{row[0]:row[1:4] for row in sounding},harmony,before=before,
                        soprano_goal=goal(graph_source['score_variation']['theory'],harmony['harmony_ref'])):valid=False
            if not valid:return None
            cost=cached.transition(option,attack) if cached is not None else transition_cost(previous,attack,roles)
            if cost is None:return None
            cost+=role_cost
            for row,choice in zip(group,option,strict=True):
                if row[0] in response_targets:
                    from score_data_generator.notation.music_development import motive_cost
                    target,delta=response_targets[row[0]];candidate=row[-1][choice]
                    p=candidate.pitches[0];lane=row[3]['voice_id']+':'+candidate.leaves[0][0]
                    if role_motion and not structural[row[0]]:
                        cost+=2*abs((p[1]-target+3)%7-3)
                    else:
                        cost+=motive_cost(p,target,previous.get(lane),delta)
            next_state=tuple(sorted(updated.values()))
            if role_motion:
                next_state=(cached.canonicalize(next_state) if cached is not None
                    else canonical_history(next_state,future_history[layer]))
            return ((next_state,covered) if coverage_enabled else next_state),cost
        instrumental = spec.get('arrangement_order') == 'instrumental_roles'
        if cached is not None and coverage_enabled and not instrumental and not strict:
            from score_data_generator.notation.role_motion import factor_timed_attacks
            advance = factor_timed_attacks(advance,
                (((voice['voice_id'], domain) for *_, voice, part, domain in group)
                 for group in groups), times, roles, future_history)
        if cached is not None and coverage_enabled and (instrumental or 'free' in laws):
            from score_data_generator.notation.role_motion import factor_repetition_memory
            advance=factor_repetition_memory(advance, (
                ((voice['voice_id'],voice['role'],end-start,role_context[key],domain)
                 for key,start,end,voice,_,domain in group) for group in groups),future_history,suffix_only=not instrumental)
        kwargs=({'search_profile':search_profile} if search_profile is not None else
            {'limits':GRAPH_LIMITS} if role_motion else {})
        return result_mapping(sample_paths(tuple(layers),initial,advance,law=laws[0],
            layer_laws=laws,address=address,storage_profile=edge_storage,**kwargs), policy=spec)
    def compute_graph(graph_source):
        if selection_mode is not None:
            return compute_sampled_graph(graph_source)
        cost_kernel=None
        if search_profile is not None:
            from score_data_generator.notation.constrained_voicing import BoundedTransitionCost
            cost_kernel=BoundedTransitionCost(roles)
        initial_key=cached_state(initial) if search_profile is not None else initial
        table={initial_key: _ReaderPath(0,None,-1,0)};counts=[];checks=legal=total=0
        from score_data_generator.notation.role_motion import history_key,history_leq,_same_key_history_leq
        # This independent DP compares only members of one exact key bucket.
        bucket_leq=_same_key_history_leq if search_profile is not None else history_leq
        dominance_key=(lambda s:(history_key(s[0]),s[1])) if coverage_enabled else history_key
        dominance_leq=(lambda a,b:a[1]==b[1] and bucket_leq(a[0],b[0])) if coverage_enabled else bucket_leq
        def emit(event, **fields):
            if observer is not None:
                observer({'owner':'reader', 'event':event, 'search_profile':search_profile,
                    'bounds':graph_limits, 'checked_transitions':checks, 'legal_transitions':legal,
                    'total_states':total, **fields})
        emit('start', layers=len(layers))
        for layer,(group,options,time) in enumerate(zip(groups,layers,times,strict=True)):
            from score_data_generator.notation.graph_profiles import LayerStateHash
            state_hash_for_layer=LayerStateHash() if search_profile is not None else hash
            canonicalize=None
            if role_motion and search_profile is not None:
                from score_data_generator.notation.role_motion import layer_history_canonicalizer
                canonicalize=layer_history_canonicalizer(future_history[layer])
            if search_profile is not None:
                options=layer_candidates(options)
            profile_rows=None
            # A candidate's attacked spelled pitches do not depend on history.
            # Keep only this bounded active layer; large domains stay exact and
            # uncached rather than being shortened or eagerly materialized.
            cost_current={} if cost_kernel is not None and len(options)<=cost_kernel.max_entries else None
            next_={}
            buckets={}
            exact_merges=dominance_rejected=dominance_removed=dominance_checks=0
            retained_peak=bucket_peak=0
            def progress(event, **extra):
                emit(event, layer=layer, candidates=len(options), frontier=len(table), retained=len(next_),
                    retained_peak=retained_peak, bucket_peak=bucket_peak, exact_merges=exact_merges,
                    dominance_rejected=dominance_rejected, dominance_removed=dominance_removed,
                    dominance_checks=dominance_checks, **extra)
            progress('layer_start')
            for graph_state,path in table.items():
                cost=path.cost
                graph_state=raw_state(graph_state) if search_profile is not None else graph_state
                state,coverage=graph_state if coverage_enabled else (graph_state,None)
                # Independently reconstruct one immutable predecessor context.
                # No updated/attack dictionary is shared between candidate edges.
                previous={r[0]:r[1:4] for r in state}
                base_updated={r[0]:r for r in state}
                cost_previous=cost_kernel.previous(previous) if cost_kernel is not None else None
                for index,option in enumerate(options):
                    if checks>=graph_limits[3]:
                        progress('limit',reason='CONSTRAINED_TRANSITION_BOUND')
                        require(False,'CONSTRAINED_TRANSITION_BOUND')
                    checks+=1
                    if observer is not None and checks % 4096 == 0:
                        progress('progress')
                    if coverage_enabled:
                        attacks={}
                        for row,choice in zip(group,option,strict=True):
                            attacks.setdefault(row_harmonies[row[0]]['harmony_id'],[]).extend(row[-1][choice].pitches)
                        covered=cover(coverage,attacks,layer)
                        if covered is None:continue
                    if search_profile is not None and profile_rows is None:
                        profile_rows=_profile_row_data(group)
                    updated=base_updated.copy();attack={};valid=True;role_cost=0
                    for row,choice in zip(group,option,strict=True):
                        key,start,end,voice,part,domain=row;c=domain[choice]
                        static=profile_rows.get(key) if search_profile is not None else None
                        leaf_rows=(static[1][choice][0] if static is not None else
                            ((voice['voice_id']+':'+lane,p) for lane,_,p in c.leaves))
                        for identifier,p in leaf_rows:
                            require(identifier not in updated or updated[identifier][4]<=time,'CONSTRAINED_OVERLAPPING_ATTACK')
                            if not tonal:
                                updated[identifier]=(identifier,*p,end);attack[identifier]=p
                                continue
                            h=row_harmonies[key] if role_motion else next(h for h in graph_source['harmonies'] if h['anchor']['measure_index']==key[1]
                                and _ratio(h['anchor']['onset'])<=key[2]<_ratio(h['anchor']['onset'])+_ratio(h['duration']))
                            if tonal and identifier in updated and (voice['role']!='bass' or contexts[updated[identifier][5]].get('advanced')) and not (
                                    role_resolution(previous[identifier],p,updated[identifier][5],h['harmony_id']) if role_motion else resolution_valid(
                                    previous[identifier],p,contexts[updated[identifier][5]],contexts[h['harmony_id']])):
                                valid=False
                            memory=()
                            if role_motion and voice['role'] in ('support','bass'):
                                phrase_role,held=role_context[key]
                                value,penalty=history_edge(updated.get(identifier),p,static[0] if static is not None else end-start,phrase_role,held=held)
                                memory=(value,);role_cost+=penalty
                            updated[identifier]=(identifier,*p,end,*((h['harmony_id'],) if tonal else ()),*memory);attack[identifier]=p
                        if role_motion:
                            if key in melody_allowed and not melody_allowed[key][choice]:valid=False
                        elif (len(parts)>1 or form_graph(graph_source.get('score_variation'))) and requires_melody_ceiling(
                                spec, voice['role'], part['instrument_id']) and any(a<end and start<b and max(c.pitches)[0]>=min(values) for a,b,values in melody):valid=False
                    sounding=[r for r in updated.values() if r[4]>time]
                    low=[r[1] for r in sounding if roles[r[0]]=='bass'];upper=[r[1] for r in sounding if roles[r[0]]=='accompaniment']
                    if low and upper and max(low)>=min(upper):valid=False
                    if strict:
                        from score_data_generator.notation.strict_voices import valid as strict_valid,goal
                        harmony=next(c for c in contexts.values() if c['measure_index']==group[0][0][1]
                            and Fraction(*c['onset'])<=group[0][0][2]<Fraction(*c['onset'])+_ratio(c['duration']))
                        before=contexts[state[0][5]] if state else None
                        if not strict_valid(previous,{r[0]:r[1:4] for r in sounding},harmony,before=before,
                                soprano_goal=goal(graph_source['score_variation']['theory'],harmony['harmony_ref'])):valid=False
                    # Finish all structural checks, including later-row overlap
                    # errors, before dropping a musically illegal edge. Its pure
                    # style cost cannot make it legal. Keep visit/count order and
                    # every feasible edge's cost and lexicographic priority intact.
                    if not valid:continue
                    if cost_kernel is None:
                        edge=transition_cost(previous,attack,roles)
                    else:
                        current_cost_key=cost_current.get(index) if cost_current is not None else None
                        if current_cost_key is None:
                            current_cost_key=cost_kernel.current(attack)
                            if cost_current is not None:cost_current[index]=current_cost_key
                        edge=cost_kernel(cost_previous,current_cost_key)
                    if edge is None:continue
                    edge+=role_cost
                    for row,choice in zip(group,option,strict=True):
                        if row[0] in response_targets:
                            from score_data_generator.notation.music_development import motive_cost
                            target,delta=response_targets[row[0]];candidate=row[-1][choice]
                            static=profile_rows.get(row[0]) if search_profile is not None else None
                            pitches=static[1][choice][1] if static is not None else candidate.pitches
                            first_lane=(static[1][choice][0][0][0] if static is not None else
                                row[3]['voice_id']+':'+candidate.leaves[0][0])
                            if role_motion:
                                distance=abs((pitches[0][1]-target+3)%7-3)
                                edge+=(motive_cost(pitches[0],target,previous.get(first_lane),delta)
                                    if structural[row[0]] else 2*distance)
                            else:
                                edge+=motive_cost(pitches[0],target,previous.get(first_lane),delta)
                    legal+=1;new=tuple(sorted(updated.values()));priority=(cost+edge,path.rank,index)
                    if role_motion:new=(canonicalize(new) if canonicalize is not None else canonical_history(new,future_history[layer]))
                    if coverage_enabled:new=(new,covered)
                    new_key=cached_state(new,state_hash_for_layer(new)) if search_profile is not None else new
                    if new_key in next_:exact_merges+=1
                    if new_key in next_ and next_[new_key][0]<=priority:continue
                    if role_motion:
                        bucket=buckets.setdefault(dominance_key(new),set())
                        rejected=False
                        for old in bucket:
                            dominance_checks+=1
                            if next_[old][0]<=priority and dominance_leq(
                                    raw_state(old) if search_profile is not None else old,new):
                                rejected=True;break
                        if rejected:
                            dominance_rejected+=1;continue
                        for old in tuple(bucket):
                            dominance_checks+=1
                            if priority<=next_[old][0] and dominance_leq(
                                    new,raw_state(old) if search_profile is not None else old):
                                bucket.remove(old);del next_[old];dominance_removed+=1
                        bucket.add(new_key)
                        bucket_peak=max(bucket_peak,len(bucket))
                    if new_key not in next_ or priority<next_[new_key][0]:next_[new_key]=(priority,path)
                    retained_peak=max(retained_peak,len(next_))
                    if len(next_)>graph_limits[1]:
                        progress('limit',reason='CONSTRAINED_LAYER_STATE_BOUND')
                    require(len(next_)<=graph_limits[1],'CONSTRAINED_LAYER_STATE_BOUND')
                if total+len(next_)>graph_limits[2]:
                    progress('limit',reason='CONSTRAINED_TOTAL_STATE_BOUND')
                require(total+len(next_)<=graph_limits[2],'CONSTRAINED_TOTAL_STATE_BOUND')
            if not next_:
                progress('infeasible',reason='CONSTRAINED_NO_FEASIBLE_PATH')
            require(next_,'CONSTRAINED_NO_FEASIBLE_PATH');table=_rank_reader_paths(next_);counts.append(len(table));total+=len(table)
            progress('layer_end')
        selected_path=min(table.values(),key=lambda path:(path.cost,path.rank))
        return dict(cost=selected_path.cost,path=_reader_path_indices(selected_path),
            counts=counts,total=total,checks=checks,legal=legal)
    reused=False
    if search_profile is None:
        value=compute_graph(source)
    else:
        # Preceding source/ID/domain/realization checks run on every invocation.
        # These exact components cover every source dependency of the Bellman
        # calculation, including actual events, spellings, times, ranges,
        # harmony, role/history/coverage context and the selected finite bound.
        # Document/input-plan metadata and composition presentation are not
        # graph inputs; their own checks above are never skipped.
        from .validation_session import operation_computation_result
        problem=_graph_problem_inputs(source,search_profile,graph_limits)
        if piano_costs:
            problem['piano_occupancy'] = occupancy_key(occupancy)
        if observer is not None:
            observer(dict(owner='reader',event='computation_lookup',search_profile=search_profile,
                bounds=graph_limits,checked_transitions=0,legal_transitions=0,total_states=0))
        value,reused=operation_computation_result('reader_constrained_voicing_graph',
            'exact_source_sampling_components_v1' if selection_mode is not None else 'exact_source_graph_components_v2',
            problem,lambda:compute_graph(problem['components']))
        if reused and observer is not None:
            observer(dict(owner='reader',event='computation_reuse',search_profile=search_profile,
                bounds=graph_limits,checked_transitions=0,legal_transitions=0,total_states=0,
                reused_checked_transitions=value['checked_transitions' if selection_mode is not None else 'checks'],
                reused_legal_transitions=value['legal_transitions' if selection_mode is not None else 'legal'],
                reused_total_states=value['total_states' if selection_mode is not None else 'total'],
                reused_layer_state_counts=value['layer_state_counts' if selection_mode is not None else 'counts'],
                total_cost=value['total_cost' if selection_mode is not None else 'cost'],
                cache_authority='operation-local-independent-calculation'))
    if selection_mode is not None:
        observed_path=[options.index(tuple(actual[row[0]] for row in group))
            for group,options in zip(groups,layers,strict=True)]
        require(observed_path==value['path'],'CONSTRAINED_ACTUAL_SAMPLED_PATH')
        matches = plan['sampling'] == value
        if matches and ('integer_encoding' in value or 'history_correction' in value):
            from score_data_generator.notation.path_receipt import exact_wire_equal
            matches = exact_wire_equal(plan['sampling'], value)
        require(matches,'CONSTRAINED_SAMPLING_RECEIPT_RECONSTRUCTED')
        return {'status':'PASSED','policy_id':POLICY,'sampling':value,'actual_passings':len(expected_bridge),
                **({'phrase_transfer':transfer} if transfer is not None else {})}
    cost,path,counts,total,checks,legal=(value['cost'],tuple(value['path']),value['counts'],
        value['total'],value['checks'],value['legal'])
    observed_path=[]
    for group,options in zip(groups,layers,strict=True):
        observed_path.append(options.index(tuple(actual[r[0]] for r in group)))
    require(tuple(observed_path)==path,'CONSTRAINED_ACTUAL_GLOBAL_OPTIMUM')
    receipt={'algorithm':spec['algorithm'],'path':list(path),'total_cost':cost,'layer_state_counts':counts,'total_states':total,
        'checked_transitions':checks,'legal_transitions':legal,'initial_cost':0,'terminal_cost':0,'tie_break':'lexicographic_candidate_index_path'}
    require(plan['optimization']==receipt,'CONSTRAINED_OPTIMALITY_RECEIPT_RECONSTRUCTED')
    if not reused and observer is not None:
        observer(dict(owner='reader',event='complete',search_profile=search_profile,
            bounds=graph_limits,checked_transitions=checks,legal_transitions=legal,total_states=total,
            total_cost=cost,layer_state_counts=tuple(counts)))
    return {'status':'PASSED','policy_id':POLICY,'optimization':receipt,'actual_passings':len(expected_bridge)}


def _graph_problem_inputs(source, search_profile, graph_limits):
    """Exact independently reconstructed graph inputs, without document metadata.

    Deliberately retain complete components instead of an approximate feature
    fingerprint. Current event-path and optimization-receipt checks still run
    after calculation reuse. Projected sources returned before this boundary.
    """
    names=('parts','voices','measures','events','relations','state_timeline','harmonies',
        'structured_harmony','grammar_plan','register_plan','score_variation','voicing')
    components={name:source[name] for name in names if name in source}
    # The claimed optimum is an output, compared with the independently solved
    # receipt after every lookup. It is never an input to graph construction or
    # Bellman cost. Keep all actual notes, domains, policy and realizations; a
    # changed pitch/time/path still receives the checks above and below.
    components['voicing']={k:v for k,v in source['voicing'].items() if k not in ('optimization','sampling')}
    return dict(search_profile=search_profile,bounds=list(graph_limits),components=components)

def _texture_graph_source(source, occupancy=None):
    """Independently recover full decision cells from actual arpeggio lanes."""
    from copy import deepcopy
    groups=source['voicing']['texture_groups']
    require(source.get('polyphony',{}).get('policy',{}).get('policy_id') in {'planned-piano-textures-v1', 'planned-piano-textures-v2', 'planned-piano-textures-v3', 'difficulty-planned-piano-textures-v1'}
        and 'score_variation' in source and type(groups) is list and groups,'CONSTRAINED_TEXTURE_SELECTION')
    from score_data_generator.notation.accompaniment_patterns import local_texture_selected
    if local_texture_selected(source['score_variation']):
        # A missing or forged local schedule must not silently fall back to the
        # phrase's bar-level intent before recovering the decision cells.
        from .accompaniment_patterns import _validate_interval_patterns
        accompaniment = [r['voice_id'] for r in source['polyphony']['voice_roles']
            if r['role'] == 'accompaniment']
        require(len(accompaniment) == 1, 'CONSTRAINED_TEXTURE_VOICE_AUTHORITY')
        voices = [v for v in source['voices'] if v['voice_id'] == accompaniment[0]
            and v['role'] == 'broken_chord']
        require(len(voices) == 1, 'CONSTRAINED_TEXTURE_VOICE_AUTHORITY')
        _validate_interval_patterns(source, source['polyphony']['policy'], voices[0]['semantic_staff_id'])
    events={e['event_id']:e for e in source['events']}; replacement={}; omitted=set()
    realizations={r['event_id']:r for r in source['voicing']['realizations']}
    for group in groups:
        require(set(group)=={'voice_id','measure_index','onset','end','event_ids','lane_ids'}
            and len(group['event_ids'])==len(group['lane_ids']) and group['event_ids']
            and not (set(group['event_ids'])&omitted),'CONSTRAINED_TEXTURE_GROUP')
        members=[events[i] for i in group['event_ids']]
        require(all(e['voice_id']==group['voice_id'] and e['measure_index']==group['measure_index']
            and e['kind']=='note' and len(e['notes'])==1 for e in members),'CONSTRAINED_TEXTURE_ACTUAL_ATTACKS')
        receipt=realizations.get(members[0]['event_id']);require(receipt is not None,'CONSTRAINED_TEXTURE_ANCHOR')
        leaves=receipt['final_leaves']; lanes={p['lane_id']:p for p in leaves}
        from score_data_generator.notation.musical_variety import selected as varied, texture_order
        order=(texture_order(source['score_variation'],group['voice_id'],group['measure_index'],len(leaves),len(members),
                durations=tuple(_ratio(e['duration']) for e in members),start=_ratio(group['onset']))
            if varied(source['score_variation']) else tuple(i%len(leaves) for i in range(len(members))))
        require(group['lane_ids']==[leaves[i]['lane_id'] for i in order],
            'CONSTRAINED_TEXTURE_LANE_ORDER')
        cursor=_ratio(group['onset']); ids=[];notes=[]
        for event,lane in zip(members,group['lane_ids'],strict=True):
            note=event['notes'][0];p=lanes[lane]
            require(_ratio(event['onset'])==cursor and note['written_pitch']==p['written_pitch']
                and note['sounding_midi']==p['sounding_midi'],'CONSTRAINED_TEXTURE_PITCH_TIME')
            cursor+=_ratio(event['duration'])
            if lane not in ids:ids.append(lane);notes.append(note)
        notes=[notes[ids.index(p['lane_id'])] for p in leaves]
        require(cursor==_ratio(group['end']) and len(notes)==len(leaves)
            and receipt['note_ids']==[n['note_id'] for n in notes],'CONSTRAINED_TEXTURE_FULL_VOICING')
        if occupancy is not None:
            key = group['voice_id'], group['measure_index'], _ratio(group['onset'])
            require(key not in occupancy, 'CONSTRAINED_TEXTURE_DUPLICATE_START')
            occupancy[key] = tuple((lane, _ratio(event['duration']))
                                   for lane, event in zip(order, members, strict=True))
        require(not any(r['kind']=='tie' and set(r['event_ids'])&set(group['event_ids']) for r in source['relations']),
            'CONSTRAINED_TEXTURE_NO_UNDECLARED_TIE')
        virtual=deepcopy(members[0]);duration=cursor-_ratio(group['onset'])
        virtual.update(kind='chord',notes=deepcopy(notes),duration={'numerator':duration.numerator,'denominator':duration.denominator})
        replacement[members[0]['event_id']]=virtual;omitted.update(group['event_ids'][1:])
    from score_data_generator.notation.accompaniment_patterns import interval_pattern_at
    expected={e['event_id'] for e in source['events'] if e['voice_id']=='voice_1_arpeggio' and e['notes']
        and interval_pattern_at(source['polyphony']['policy']['patterns'][e['measure_index']-1],
            source['polyphony'].get('interval_patterns',()),e['measure_index'],_ratio(e['onset']))=='voiced_arpeggio'}
    require(expected==omitted|set(replacement),'CONSTRAINED_TEXTURE_EXACT_MEMBERSHIP')
    copy=deepcopy(source);copy['voicing'].pop('texture_groups')
    copy['events']=[replacement.get(e['event_id'],e) for e in copy['events'] if e['event_id'] not in omitted]
    return copy
