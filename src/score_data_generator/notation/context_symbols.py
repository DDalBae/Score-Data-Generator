"""Seed-addressed annotations on eligible current source attacks.

The declaration reserves a vocabulary before event generation. Attachment is
resolved from actual attack/state/resource facts; it never edits metrical music.
The same portable contract reconstructs expected controls without a producer,
native call, stored PASS or original execution directory.
"""
from dataclasses import dataclass
from fractions import Fraction
from .rule_sampling import integer

POLICY = 'current-context-symbols'
VOCABULARY = ('arpeggio:up', 'glissando:straight', 'grace:before')


@dataclass(frozen=True, slots=True)
class ContextSymbolPlan:
    policy_id: str
    density: str
    targets: tuple[str, ...]


def normalize(value):
    if (type(value) is not dict or set(value) != {'policy_id','density','targets'}
            or value['policy_id'] != POLICY or value['density'] not in ('sparse','normal','rich')
            or type(value['targets']) is not list or value['targets'] != sorted(set(value['targets']))
            or not value['targets'] or not set(value['targets']) <= set(VOCABULARY)):
        raise ValueError('CONTEXT_SYMBOL_SELECTION')
    return dict(policy_id=POLICY,density=value['density'],targets=list(value['targets']))


def is_control(control):
    return (control.get('control_id','').startswith('auto_symbol_')
        or control.get('occurrence',{}).get('occurrence_id','').startswith('auto_symbol_'))


def _q(v): return Fraction(v['numerator'],v['denominator'])
def _position(e): return e['measure_index'],_q(e['onset'])


def resolve(source):
    selection=(source.get('musical_notation') or {}).get('symbol_plan')
    if selection is None: return dict(controls=[],graces=[],opportunities=[])
    from .score_display import compact, compact_attachment_plan
    if compact(source):
        return compact_attachment_plan(source, resolve)
    selection=normalize(selection)
    strategy=source.get('composition_strategy')
    if not strategy or strategy['selection']['policy_id'] != 'instrumental-section-strategy-v1':
        raise ValueError('CONTEXT_SYMBOL_CURRENT_PLAN_REQUIRED')
    from .instrument_resources import group
    from .occurrences import normalize as normalize_occurrences, resolve as resolve_occurrences
    from .occurrence_grace import resolve as resolve_graces
    from .registry import control_spec
    seed=strategy['component_seed']
    staves={s['staff_id']:s for s in source['staves']}
    voices={v['voice_id']:v for v in source['voices']}
    topology=strategy['topology']['voices']
    tied={n for r in source['relations'] if r['kind']=='tie' for n in r['note_ids'][1:]}
    events=[e for e in source['events'] if e.get('sound_kind','pitched')=='pitched' and e['notes']
        and any(n['note_id'] not in tied for n in e['notes'])]
    events.sort(key=lambda e:(_position(e),e['event_id']))
    def state(e):
        return max((s for s in source['state_timeline'] if s['staff_id']==e['semantic_staff_id']
            and (s['measure_index'],_q(s['onset']))<=_position(e)),key=lambda s:(s['measure_index'],_q(s['onset'])))
    def anchor(e,pid):
        local=[x for x in events if x['voice_id']==e['voice_id'] and x['measure_index']==e['measure_index']]
        return dict(part_id=pid,voice_role=voices[e['voice_id']]['role'],measure_index=e['measure_index'],
            event_selector='pitched_attack',index=local.index(e))
    origin=source.get('composition',{}).get('principal_source_id',source['score_id'])
    from .attachment_plan import Occupancy, active_instrument, selected as combined, required_occupancy
    occupied = Occupancy(source)
    if combined(source.get('musical_notation')):
        occupied, _, _ = required_occupancy(source)
    expression = (source.get('musical_notation') or {}).get('expression_plan')
    if expression is not None:
        from .expression_plan import resolve_plan
        for row in resolve_plan(source, expression):
            occupied.control(row['control'])
    controls=[];graces=[];opportunities=[];declined=[]
    for part in source['parts']:
        pid=part['part_id']
        # Roles which identify several simultaneous subgroup voices cannot be
        # addressed by an occurrence anchor. They keep their original controls.
        local=[e for e in events if staves[e['semantic_staff_id']]['part_id']==pid
            and sum(v['part_id']==pid and v['role']==voices[e['voice_id']]['role'] for v in topology)==1]
        domains={t:[] for t in selection['targets']}
        for event in local:
            profile = active_instrument(source, event)
            family = group(profile['instrument_id'])
            if event.get('tuplet_group_id') or _q(event['duration'])<Fraction(1,8): continue
            fresh=all(n['note_id'] not in tied for n in event['notes'])
            if 'arpeggio:up' in domains and family in ('keyboard','fretted') and event['kind']=='chord' and fresh:
                domains['arpeggio:up'].append(event)
            if ('grace:before' in domains and family in ('keyboard','wind','bowed','struck_pitched','vocal')
                    and fresh and event['semantic_staff_id']==event['display_staff_id']):
                pitch=event['notes'][0]['written_pitch'];active=state(event)
                degree=pitch['octave']*7+'cdefgab'.index(pitch['step'])-1
                from .tonal_grammar import scale_spell
                # Written key owns the approach spelling; use the immediately
                # lower diatonic degree, never a default C4 or changed main note.
                step='cdefgab'[degree%7];octave=degree//7
                alter=scale_spell(degree,active['key_fifths'],active['key_mode'],active['minor_policy'])[2]
                midi=12*(octave+1)+dict(zip('cdefgab',(0,2,4,5,7,9,11)))[step]+alter+active['transposition_semitones']
                bounds=part.get('declared_range')
                if source.get('ensemble_context'):
                    bounds=dict(sounding_min=profile['sounding_range'][0],sounding_max=profile['sounding_range'][1],written_min=profile['written_range'][0],written_max=profile['written_range'][1])
                if bounds and bounds['sounding_min']<=midi<=bounds['sounding_max'] and bounds['written_min']<=midi-active['transposition_semitones']<=bounds['written_max'] and 0<=octave<=9:
                    domains['grace:before'].append((event,dict(step=step,octave=octave,alter=alter)))
        if 'glissando:straight' in domains:
            by_voice = {}
            for event in local:
                by_voice.setdefault(event['voice_id'], []).append(event)
            pairs = [pair for voice_events in by_voice.values() for pair in zip(voice_events, voice_events[1:])]
            for a,b in pairs:
                first_profile, last_profile = active_instrument(source, a), active_instrument(source, b)
                if (group(first_profile['instrument_id']) not in ('keyboard','bowed','struck_pitched')
                        or first_profile['instrument_id'] != last_profile['instrument_id']
                        or first_profile.get('instance_id') != last_profile.get('instance_id')):
                    continue
                if (a['voice_id']!=b['voice_id'] or a['measure_index']!=b['measure_index']
                        or a['display_staff_id']!=b['display_staff_id'] or len(a['notes'])!=1 or len(b['notes'])!=1
                        or _q(a['duration'])<Fraction(1,4) or _q(b['duration'])<Fraction(1,8)
                        or _q(a['onset'])+_q(a['duration'])!=_q(b['onset'])
                        or a.get('tuplet_group_id') or b.get('tuplet_group_id')
                        or any(n['note_id'] in tied for e in (a,b) for n in e['notes'])
                        or not 2<=abs(b['notes'][0]['sounding_midi']-a['notes'][0]['sounding_midi'])<=12):continue
                sa,sb=state(a),state(b)
                if any(sa[k]!=sb[k] for k in ('clef_shape','clef_line','key_fifths','transposition_semitones')):continue
                domains['glissando:straight'].append((a,b))
        targets=sorted((t for t,d in domains.items() if d),key=lambda t:(integer([POLICY,seed,pid,'kind',t],2**63),t))
        limit={'sparse':1,'normal':2,'rich':3}[selection['density']]
        selected_events=set()
        for target in targets[:limit]:
            domain=domains[target]
            opportunities.append(dict(part_id=pid,target=target,eligible_count=len(domain)))
            index=integer([POLICY,seed,pid,'attachment',target],len(domain));chosen=domain[index]
            event=chosen[0] if isinstance(chosen,tuple) else chosen
            if event['event_id'] in selected_events:
                declined.append(dict(origin='auto_symbol', part_id=pid, target=target,
                    event_id=event['event_id'], reason='prior_auto_symbol_attachment'))
                continue
            ident='auto_symbol_'+pid+'_'+target.replace(':','_')
            if target.startswith('glissando:'):
                a,b=chosen;direction='up' if b['notes'][0]['sounding_midi']>a['notes'][0]['sounding_midi'] else 'down'
                candidate = dict(control_id='auto_symbol_'+origin+'_'+pid+'_glissando',kind='glissando',value='straight',
                    event_ids=[a['event_id'],b['event_id']],note_ids=[a['notes'][0]['note_id'],b['notes'][0]['note_id']],
                    staff_id=a['display_staff_id'],voice_id=a['voice_id'],placement='above',strokes=None,
                    performance_policy=control_spec('glissando','straight').performance_policy,display_policy='ordinary',
                    span=dict(policy_id='pitched-span-v1',direction=direction,label=None,auxiliary_upper=None,auxiliary_lower=None))
                accepted = occupied.control(candidate, required=False)
                if accepted:
                    controls.append(candidate)
            else:
                row=dict(id=ident,target=target,anchors=[anchor(event,pid)],attachment='chord' if target.startswith('arpeggio:') else 'event')
                if target.startswith('grace:'):
                    row['grace']=dict(pitches=[chosen[1],event['notes'][0]['written_pitch']],duration_base=16,slashed=True)
                plan=normalize_occurrences(dict(policy_id='notation-occurrences-v1',occurrences=[row]),measure_count=len(source['measures']))
                candidates, groups = resolve_occurrences(source,plan), resolve_graces(source,plan)
                accepted = (occupied.control(candidates[0], required=False) if candidates
                    else occupied.grace(groups[0], required=False))
                if accepted:
                    controls.extend(candidates);graces.extend(groups)
            if accepted:
                selected_events.add(event['event_id'])
            else:
                declined.append(dict(origin='auto_symbol', part_id=pid, target=target,
                    event_id=event['event_id'], reason='required_or_prior_attachment_conflict'))
    return dict(controls=controls,graces=graces,opportunities=opportunities,declined=declined)


def validate_source(source):
    expected=resolve(source)
    actual=[c for c in source.get('notation_controls',()) if is_control(c)]
    graces=[g for g in source.get('grace_groups',()) if '_auto_symbol_' in g['group_id']]
    if actual!=expected['controls'] or graces!=expected['graces']:
        raise ValueError('CONTEXT_SYMBOL_EXACT_SOURCE_REPLAY')
    return expected
