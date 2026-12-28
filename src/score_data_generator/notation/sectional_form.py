"""Bounded form choices compiled to existing motives and exact rhythm cells.

This owner has no event builder. A referenced section carries a relative
motif and rhythmic identity; bars retain one continuous source time axis.
"""
from copy import deepcopy
from fractions import Fraction
import hashlib
import re

POLICY = 'sectional-form-plan-v1'
FUNCTIONS = {'statement','response','varied_return','contrast','recapitulation'}
V2_POLICY = 'sectional-form-plan-v2'
V2_FUNCTIONS = {'introduction','statement','response','development','contrast','return','transition','coda'}


def selected_v2(value):
    """Recognize the explicit arm on a policy, grammar, intent or source."""
    if type(value) is dict:
        if value.get('policy_id') == V2_POLICY:
            return True
        plan = value.get('grammar_plan')
        grammar = value.get('grammar', plan.get('policy', value) if type(plan) is dict else value)
        return type(grammar) is dict and type(grammar.get('section_form')) is dict and grammar['section_form'].get('policy_id') == V2_POLICY
    return (getattr(value, 'policy_id', None) == V2_POLICY
        or getattr(getattr(value, 'section_form', None), 'policy_id', None) == V2_POLICY)


def selected(value):
    if selected_v2(value):
        return True
    if type(value) is dict:
        grammar=value.get('grammar',value.get('grammar_plan',{}).get('policy',value))
        return type(grammar) is dict and type(grammar.get('section_form')) is dict and grammar['section_form'].get('policy_id')==POLICY
    return getattr(getattr(value,'section_form',None),'policy_id',None)==POLICY


def normalize(value, measure_count=None):
    if selected_v2(value):
        return _normalize_v2(value, measure_count)
    if (type(value) is not dict or set(value)!={'policy_id','variation_seed','sections'}
            or value['policy_id']!=POLICY or type(value['variation_seed']) is not int
            or not 0<=value['variation_seed']<=15 or type(value['sections']) is not list
            or not 1<=len(value['sections'])<=8):
        raise ValueError('SECTION_FORM_SELECTION')
    cursor=1;seen=set()
    for row in value['sections']:
        if (type(row) is not dict or set(row)-{'reference'}!={'section_id','start_measure','measure_count','function'}
                or type(row['section_id']) is not str or re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,31}',row['section_id']) is None
                or row['section_id'] in seen or type(row['start_measure']) is not int or row['start_measure']!=cursor
                or type(row['measure_count']) is not int or row['measure_count'] not in {4,8}
                or row['function'] not in FUNCTIONS):
            raise ValueError('SECTION_FORM_PARTITION')
        reference=row.get('reference')
        if ('reference' in row and (type(reference) is not str or reference not in seen)
                or (row['function'] in {'response','varied_return','recapitulation'}) != ('reference' in row)):
            raise ValueError('SECTION_FORM_REFERENCE')
        seen.add(row['section_id']);cursor+=row['measure_count']
    if cursor-1 not in {8,16,32} or measure_count is not None and cursor-1!=measure_count:
        raise ValueError('SECTION_FORM_SOURCE_LENGTH')
    return deepcopy(value)


def _identifier(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}', value) is not None


def transform_motive(motive, operations):
    """Apply declared operations in order, without range clamp or reordering."""
    if (type(motive) not in (tuple, list) or not 2 <= len(motive) <= 16
            or any(type(n) is not int for n in motive)
            or type(operations) not in (tuple, list) or len(operations) > 3):
        raise ValueError('SECTION_FORM_V2_MOTIVE_OR_OPERATIONS')
    result = tuple(motive)
    for operation in operations:
        if type(operation) is not dict or type(operation.get('kind')) is not str:
            raise ValueError('SECTION_FORM_V2_OPERATION')
        kind = operation['kind']
        fields = {'identity': {'kind'}, 'diatonic_shift': {'kind', 'steps'},
            'inversion': {'kind', 'axis'}, 'retrograde': {'kind'},
            'rotate': {'kind', 'index'}}
        if kind not in fields or set(operation) != fields[kind]:
            raise ValueError('SECTION_FORM_V2_OPERATION')
        if kind == 'diatonic_shift':
            steps = operation['steps']
            if type(steps) is not int or not -7 <= steps <= 7:
                raise ValueError('SECTION_FORM_V2_SHIFT')
            result = tuple(n + steps for n in result)
        elif kind == 'inversion':
            axis = operation['axis']
            if type(axis) is not int:
                raise ValueError('SECTION_FORM_V2_INVERSION_AXIS')
            result = tuple(2 * axis - n for n in result)
        elif kind == 'retrograde':
            result = tuple(reversed(result))
        elif kind == 'rotate':
            index = operation['index']
            if type(index) is not int or not 0 <= index < len(result):
                raise ValueError('SECTION_FORM_V2_ROTATION')
            result = result[index:] + result[:index]
    return result


def motif_pitch(degrees, index, pool, center, tonic_step):
    """Select an exact tonic-relative degree from a complete finite domain.

    The octave anchor covers every degree before the attack is selected. A
    narrow register never changes a degree or clamps it to an edge pitch.
    ``tonic_step`` accepts the common numeric scale step or its written letter.
    """
    if (type(degrees) not in (tuple, list) or not 2 <= len(degrees) <= 16
            or any(type(n) is not int for n in degrees)
            or type(index) is not int or index < 0
            or type(pool) not in (tuple, list) or not pool
            or type(center) not in (int, Fraction)):
        raise ValueError('SECTION_FORM_V2_PITCH_ARGUMENT')
    if type(tonic_step) is int and 0 <= tonic_step < 7:
        tonic_step = 'cdefgab'[tonic_step]
    if type(tonic_step) is not str or tonic_step not in tuple('cdefgab'):
        raise ValueError('SECTION_FORM_V2_PITCH_TONIC')
    by_diatonic = {}
    for pitch in pool:
        if (type(getattr(pitch, 'step', None)) is not str
                or pitch.step not in tuple('cdefgab')
                or type(getattr(pitch, 'diatonic', None)) is not int
                or type(getattr(pitch, 'midi', None)) is not int):
            raise ValueError('SECTION_FORM_V2_PITCH_POOL')
        previous = by_diatonic.get(pitch.diatonic)
        if previous is not None and previous.midi != pitch.midi:
            raise ValueError('SECTION_FORM_V2_AMBIGUOUS_DIATONIC_PITCH')
        by_diatonic[pitch.diatonic] = pitch
    anchors = [pitch for pitch in by_diatonic.values() if pitch.step == tonic_step
        and all(pitch.diatonic + degree in by_diatonic for degree in degrees)]
    if not anchors:
        raise ValueError('UNSATISFIED_TARGET:SECTION_FORM_V2_MOTIVE_REGISTER')
    base = min(anchors, key=lambda pitch: (abs(pitch.midi - center), pitch.midi, pitch.diatonic))
    return by_diatonic[base.diatonic + degrees[index % len(degrees)]]


def _normalize_v2(value, measure_count):
    if (type(value) is not dict or set(value) != {'policy_id','variation_seed','motives','sections'}
            or value['policy_id'] != V2_POLICY or type(value['variation_seed']) is not int
            or not 0 <= value['variation_seed'] <= 15
            or type(value['motives']) is not dict or not value['motives']
            or any(not _identifier(name) or type(motive) is not list or not 2 <= len(motive) <= 16
                or any(type(n) is not int for n in motive) for name, motive in value['motives'].items())
            or type(value['sections']) is not list or not 1 <= len(value['sections']) <= 16
            or measure_count is not None and (type(measure_count) is not int or not 4 <= measure_count <= 128)):
        raise ValueError('SECTION_FORM_V2_SELECTION')
    cursor = 1
    realized, seen, expected_voices = {}, set(), None
    for section in value['sections']:
        if (type(section) is not dict or set(section) != {'section_id','start_measure','measure_count','function','voices','cadence'}
                or not _identifier(section['section_id']) or section['section_id'] in seen
                or type(section['start_measure']) is not int or section['start_measure'] != cursor
                or type(section['measure_count']) is not int or not 1 <= section['measure_count'] <= 32
                or type(section['function']) is not str or section['function'] not in V2_FUNCTIONS
                or type(section['voices']) is not list or not section['voices']):
            raise ValueError('SECTION_FORM_V2_PARTITION')
        stop = cursor + section['measure_count']
        voice_ids = set()
        for voice in section['voices']:
            if (type(voice) is not dict or set(voice) != {'voice_id','motive_ref','operations','repeat_policy','silent_measures'}
                    or not _identifier(voice['voice_id']) or voice['voice_id'] in voice_ids
                    or type(voice['operations']) is not list or len(voice['operations']) > 3
                    or type(voice['silent_measures']) is not list
                    or any(type(n) is not int or not cursor <= n < stop for n in voice['silent_measures'])
                    or voice['silent_measures'] != sorted(set(voice['silent_measures']))):
                raise ValueError('SECTION_FORM_V2_VOICE')
            voice_ids.add(voice['voice_id'])
            reference = voice['motive_ref']
            if reference is None:
                if voice['operations'] or voice['repeat_policy'] is not None:
                    raise ValueError('SECTION_FORM_V2_HARMONIC_OWNER_SELECTION')
                realized[section['section_id'], voice['voice_id']] = ()
                continue
            if voice['repeat_policy'] != 'repeat-and-cut':
                raise ValueError('SECTION_FORM_V2_REPEAT_POLICY')
            if (type(reference) is not dict or set(reference) != {'kind','ref'}
                    or type(reference['kind']) is not str or reference['kind'] not in {'motive','section'}
                    or not _identifier(reference['ref'])):
                raise ValueError('SECTION_FORM_V2_REFERENCE')
            if reference['kind'] == 'motive':
                if reference['ref'] not in value['motives']:
                    raise ValueError('SECTION_FORM_V2_REFERENCE')
                original = value['motives'][reference['ref']]
            else:
                key = reference['ref'], voice['voice_id']
                if reference['ref'] not in seen or key not in realized or not realized[key]:
                    raise ValueError('SECTION_FORM_V2_EARLIER_VOICE_REFERENCE')
                original = realized[key]
            realized[section['section_id'], voice['voice_id']] = transform_motive(original, voice['operations'])
        if expected_voices is None:
            expected_voices = voice_ids
        elif voice_ids != expected_voices:
            raise ValueError('SECTION_FORM_V2_VOICE_PARTITION')
        cadence = section['cadence']
        if (type(cadence) is not dict or set(cadence) != {'kind','harmony_refs'}
                or type(cadence['kind']) is not str or cadence['kind'] not in {'open','half','authentic'}
                or type(cadence['harmony_refs']) is not list
                or len(cadence['harmony_refs']) != {'open':0,'half':1,'authentic':2}[cadence['kind']]
                or any(not _identifier(ref) for ref in cadence['harmony_refs'])
                or len(set(cadence['harmony_refs'])) != len(cadence['harmony_refs'])):
            raise ValueError('SECTION_FORM_V2_CADENCE_REFERENCES')
        seen.add(section['section_id'])
        cursor = stop
    if not 4 <= cursor - 1 <= 128 or measure_count is not None and cursor - 1 != measure_count:
        raise ValueError('SECTION_FORM_V2_SOURCE_LENGTH')
    return deepcopy(value)


def validate_voice_roles(value, voices):
    """Bind explicit motif ownership to the actual resolved voice topology.

    Harmony-owned voices retain the form's rhythm and silence, while their
    pitches remain with the existing harmony/voicing owner. A non-null motif
    on such a voice is rejected rather than silently left unrealized.
    """
    if not selected_v2(value):
        return
    value = normalize(value)
    roles = {}
    for voice in voices:
        identity = voice.get('voice_id') if type(voice) is dict else getattr(voice, 'voice_id', None)
        role = voice.get('role') if type(voice) is dict else getattr(voice, 'role', None)
        if not _identifier(identity) or type(role) is not str or not role or identity in roles:
            raise ValueError('SECTION_FORM_V2_ACTUAL_VOICES')
        roles[identity] = role
    if not roles:
        raise ValueError('SECTION_FORM_V2_ACTUAL_VOICES')
    for section in value['sections']:
        if {voice['voice_id'] for voice in section['voices']} != set(roles):
            raise ValueError('SECTION_FORM_V2_VOICE_MEMBERSHIP')
        for voice in section['voices']:
            selected = voice['motive_ref'] is not None
            if selected != (roles[voice['voice_id']] == 'melody'):
                raise ValueError('SECTION_FORM_V2_MOTIVE_ROLE_AUTHORITY')


def _realized_v2(value):
    realized, roots = {}, {}
    for section in value['sections']:
        for voice in section['voices']:
            key = section['section_id'], voice['voice_id']
            ref = voice['motive_ref']
            if ref is None:
                realized[key], roots[key] = (), section['section_id']
                continue
            if ref['kind'] == 'motive':
                original, root = value['motives'][ref['ref']], section['section_id']
            else:
                previous = ref['ref'], voice['voice_id']
                original, root = realized[previous], roots[previous]
            realized[key] = transform_motive(original, voice['operations'])
            roots[key] = root
    return realized, roots


def realized_motives(value):
    """Return transformed motifs, or an empty tuple for the harmonic owner."""
    value = normalize(value)
    if value['policy_id'] != V2_POLICY:
        raise ValueError('SECTION_FORM_V2_REQUIRED')
    return _realized_v2(value)[0]


def descriptor(seed, value, voice_id, number):
    """A stable per-voice section stream; presentation never consumes it."""
    value=normalize(value);sections={s['section_id']:s for s in value['sections']}
    if value['policy_id'] == V2_POLICY:
        if type(seed) is not int or seed < 0 or type(number) is not int:
            raise ValueError('SECTION_FORM_V2_SEED_OR_MEASURE')
        section=next((s for s in sections.values() if s['start_measure']<=number<s['start_measure']+s['measure_count']),None)
        voice=next((v for v in section['voices'] if v['voice_id']==voice_id),None) if section else None
        if voice is None:
            raise ValueError('SECTION_FORM_V2_VOICE_OR_MEASURE')
        realized,roots=_realized_v2(value)
        key=section['section_id'],voice_id;root=roots[key]
        raw=f"{seed}:{V2_POLICY}:{value['variation_seed']}:{voice_id}:{root}"
        rank=int.from_bytes(hashlib.sha256(raw.encode('ascii')).digest()[:8],'big')
        local=number-section['start_measure']
        return {**section,'policy_id':V2_POLICY,'local_bar':local,
            'transform':'ordered_operations' if voice['motive_ref'] is not None else 'harmonic_owner',
            'motive_degrees':realized[key],
            'motive_ref':deepcopy(voice['motive_ref']),'operations':deepcopy(voice['operations']),
            'repeat_policy':voice['repeat_policy'],'silent':number in voice['silent_measures'],
            'rhythm_variant':(rank+local)%4,'quiet':local%4==2,
            'developed':local%4==1,'stream_root_section':root}
    section=next((s for s in sections.values() if s['start_measure']<=number<s['start_measure']+s['measure_count']),None)
    if section is None:raise ValueError('SECTION_FORM_MEASURE')
    root=section
    while 'reference' in root:root=sections[root['reference']]
    raw=f"{seed}:{POLICY}:{value['variation_seed']}:{voice_id}:{root['section_id']}"
    rank=int.from_bytes(hashlib.sha256(raw.encode('ascii')).digest()[:8],'big')
    local=number-section['start_measure']
    function=section['function']
    transform={'statement':'original','response':'sequence','varied_return':'retrograde',
        'contrast':'inversion','recapitulation':'original'}[function]
    variant=(rank+local+(1 if function in {'response','varied_return'} else 2 if function=='contrast' else 0))%4
    # Recapitulation retains its referenced rhythmic motif except a declared
    # final-bar variation. Quiet bars and developed bars coexist in each form.
    if function=='recapitulation' and local==section['measure_count']-2:variant=(variant+1)%4
    return {**section,'local_bar':local,'transform':transform,'rhythm_variant':variant,
        'quiet':local%4==2,'developed':local%4==1,'stream_root_section':root['section_id']}


def phrase_rows(seed,value,voice_id,motive):
    value=normalize(value);motives={};result=[]
    if value['policy_id'] == V2_POLICY:
        realized,_=_realized_v2(value)
        for section in value['sections']:
            key=section['section_id'],voice_id
            if key not in realized:
                raise ValueError('SECTION_FORM_V2_VOICE_OR_MEASURE')
            result.append({'voice_id':voice_id,'start_measure':section['start_measure'],
                'end_measure':section['start_measure']+section['measure_count']-1,
                'transform':'ordered_operations' if realized[key] else 'harmonic_owner',
                'cadence':{'open':'continuation','half':'dominant','authentic':'tonic'}[section['cadence']['kind']],
                'motive_degrees':realized[key]})
        return result
    for section in value['sections']:
        d=descriptor(seed,value,voice_id,section['start_measure'])
        original=motives[section['reference']] if 'reference' in section else tuple(motive)
        transform=d['transform']
        degrees=tuple(-n for n in original) if transform=='inversion' else tuple(reversed(original)) if transform=='retrograde' else tuple(n+1 for n in original) if transform=='sequence' else original
        motives[section['section_id']]=degrees
        result.append({'voice_id':voice_id,'start_measure':section['start_measure'],
            'end_measure':section['start_measure']+section['measure_count']-1,'transform':transform,
            'cadence':'tonic' if section is value['sections'][-1] else 'dominant', 'motive_degrees':degrees})
    return result


def ordinary_packet(descriptor,voice_role,span,group_index,*,piano=False,force_attacks=False):
    """Use binary/compound cells; explicit tuplet windows remain separate."""
    from .phrase_variation import cell_duration
    if 'rule_sampling' in descriptor:
        if descriptor.get('tonal_held_measure') or descriptor['rule_sampling']['sampling'].get('music_style')=='strict-four-part-v1':
            from .binary_rhythm import split_binary
            return split_binary(span),(),False
        from .rule_sampling import packet
        cover = voice_role == 'support' and group_index in descriptor.get('support_duties', ())
        departure = group_index == 0 and descriptor.get('suspension_departure', False)
        entries = (descriptor['rule_row'].get('development') or {}).get('entry_plan')
        from .phrase_flow import PAIR_ENTRIES
        if (voice_role == 'support' and entries and entries[0] != 'sustain'
                and entries[group_index] in PAIR_ENTRIES):
            before_goal = group_index == 0 and descriptor.get('pre_arrival_span') == span
            if (departure or descriptor.get('tonal_suspension')
                    or descriptor.get('tonal_cadence') and not before_goal):
                raise ValueError('PHRASE_RESPONSE_PROTECTED_EDGE')
            if not force_attacks:
                from .phrase_flow import entry_packet
                return entry_packet(entries, group_index, span)
            # An explicitly reserved continuous slur still has priority.
            # Keep both available chord degrees for its complete group.
            cover = True
        link = descriptor.get('slur_group') == group_index
        return packet(descriptor['rule_sampling'], descriptor['rule_row'], span, group_index,
            role=voice_role, force_attacks=(force_attacks or link or cover or departure or descriptor.get('tonal_cadence', False)
                or voice_role=='melody' and descriptor.get('melodic_approach', False)),
            min_atoms=3 if departure else 2 if cover or link or group_index==0 and descriptor.get('tonal_suspension') else 1)
    if span<=0:raise ValueError('SECTION_FORM_PACKET_SPAN')
    if descriptor.get('policy_id') == V2_POLICY and descriptor['silent']:
        if force_attacks:
            raise ValueError('SECTION_FORM_V2_SILENCE_ENDPOINT_CONFLICT')
        from .binary_rhythm import split_binary
        durations=split_binary(span)
        packet=durations,tuple(range(len(durations))),False
        if cell_duration(packet)!=span:
            raise ValueError('SECTION_FORM_PACKET_CLOSURE')
        return packet
    variant=(descriptor['rhythm_variant']+group_index)%4
    quiet=descriptor['quiet'];developed=descriptor['developed']
    if not piano and voice_role in {'melody','support'}:
        leading = 'support' if descriptor['function'] in {'response','varied_return'} else 'melody'
        if developed:
            variant = 3 if voice_role == leading or descriptor.get('part_development') else 0
    # These packets use the existing Cell wire shape (durations,rests,beam).
    base=32 if piano and developed and voice_role=='melody' and group_index==0 else 16 if variant==3 else 8
    # An explicit difficulty palette limits the pre-event packet, not its
    # realized pitches, rests or durations after composition.
    if 'difficulty_grade' in descriptor:
        from .difficulty import BASES
        g = descriptor['difficulty_grade']
        if type(g) is not int or not 1 <= g <= 5 or descriptor['max_notated_base'] != BASES[g-1]:
            raise ValueError('DIFFICULTY_RHYTHM_DESCRIPTOR')
        base = min(base, BASES[g-1])
        if g == 5 and developed and voice_role == 'melody' and group_index == 0:
            base = 32 if descriptor.get('part_complexity_v2') and not piano else 64
        if (g == 5 and not piano and descriptor.get('part_development')
                and voice_role == 'melody' and group_index == 1):
            base = 32
    if quiet or variant==0 or voice_role=='bass' and not descriptor.get('controlled_roles'):
        from .binary_rhythm import split_binary
        packet=(split_binary(span),(),False)
    elif variant==2 and span in {Fraction(1,4),Fraction(3,8)} and descriptor.get('difficulty_grade') != 1:
        packet=(((8,1,None),(16,0,None)),(),True) if span==Fraction(1,4) else (((4,0,None),(8,0,None)),(),False)
    else:
        count=span*base
        if count.denominator!=1:raise ValueError('SECTION_FORM_BINARY_PACKET')
        packet=(tuple((base,0,None) for _ in range(int(count))),(),count>1)
    durations,rests,beam=packet
    # Role-specific release/re-entry is planned as ordinary timed rests, not
    # deleted attacks. Preserve phrase-edge/tie endpoints when constrained.
    rest=(not force_attacks and descriptor['local_bar']%4 in {1,2}
        and ((voice_role=='support' and group_index==0) or (voice_role=='melody' and group_index==1 and quiet)))
    if rest:rests=(0,);beam=False
    packet=durations,rests,beam
    if cell_duration(packet)!=span:raise ValueError('SECTION_FORM_PACKET_CLOSURE')
    return packet
