"""Finite chord-member domains for an explicitly unlocked structural bass.

Fixed octaves are held obligations. Only the new phrase-register marker leaves
an octave/interior member for pre-event allocation. No Event is edited here.
"""
from score_data_generator.notation.variation_context import form_graph
from fractions import Fraction
from .voicing import pitch
from .structured_harmony import recipe_tones

POLICY = 'phrase-register-bass-v1'
JOINT_MEMBER_ALGORITHM = 'joint-moving-bass-members-v1'


def selected(plan):
    return (form_graph(plan)
        and plan.get('policy', plan).get('bass_style') == 'developed')


def octave_selected(plan):
    """Octave choice and developed rhythmic cells have separate authorities."""
    from .rule_sampling import selected as rule_selected
    if rule_selected(plan):
        selection = plan.get('policy', plan)
        from .role_motion import selected as role_selected
        if role_selected(plan):
            return selection['sampling']['harmony_mode'] == 'auto'
        from .capability_routing import MIXED_PARTS
        return (selection['sampling']['harmony_mode'] == 'auto'
            and selection['sampling']['logical_family'] in (
                'solo_pitched_wind_brass', 'string_quartet', 'fretted_guitar', 'pitched_marimba', *MIXED_PARTS))
    return selected(plan)


def joint_members_selected(plan):
    from .music_development import sentence_selected
    return (sentence_selected(plan) and selected(plan)
        and plan.get('policy', plan)['sampling']['harmony_mode'] == 'auto'
        and plan.get('policy', plan)['sampling']['music_style'] != 'strict-four-part-v1')


def row_for(plan, voice, measure):
    return next(b for b in plan['bars'] if b['voice_id'] == voice and b['measure_index'] == measure)


def rhythm(plan, voice, measure, duration, *, fixed=False, onset=Fraction(0)):
    """Binary held/pulse/member attacks, retaining actual harmonic boundaries."""
    from .binary_rhythm import split_binary
    from .functional_dialogue import binding, voice_durations
    reply = binding(plan, voice, measure)
    if reply and reply.get('arrival_function') == 'bass_anchor' and voice == reply['responder']:
        if fixed or onset or duration != Fraction(*plan['meter']):
            raise ValueError('FUNCTIONAL_DIALOGUE_BASS_HARMONY_AUTHORITY')
        return tuple((base, dots, rest) for (base, dots, _), rest in
                     voice_durations(reply, voice, duration))
    row = row_for(plan, voice, measure)
    from .variation_context import part_complexity
    if part_complexity(plan) and plan['kind'] == 'wind' and row['activity'] == 'silence':
        return tuple((b, d, True) for b, d, _ in split_binary(duration))
    pattern = 'held' if fixed else row['bass_pattern']
    if pattern in ('held', 'preserve'):
        return tuple((b, d, False) for b, d, _ in split_binary(duration))
    from .role_motion import selected as role_selected
    if role_selected(plan) and plan['kind']=='grouped':
        # This lane used to bypass the phrase transform through the legacy
        # constant eighth-note allocator. Use the same exact metric material
        # owner before events, split at the immutable harmonic boundaries.
        from .rule_sampling import packet
        from .tonal_grammar import metric_groups
        from .music_development import sentence_selected, is_arrival_bar
        from .advanced_tonality import held_measure
        phrase=sentence_selected(plan)
        protected=(held_measure(plan.get('theory'),voice,measure) or any(
            d['voice_id']==voice and measure in (d['from_measure'],d['from_measure']+1)
            for d in plan.get('theory',{}).get('suspensions',())))
        cadence=is_arrival_bar(plan,measure)
        result=[];cursor=Fraction(0);end=onset+duration
        entries = row.get('development',{}).get('entry_plan',())
        groups = metric_groups(plan['meter'])
        for group,span in enumerate(groups):
            left=max(cursor,onset);right=min(cursor+span,end)
            if left<right:
                if entries and entries[group]=='span_tail':
                    if not group or entries[group-1]!='span_head':
                        raise ValueError('BASS_MISSING_SPAN_HEAD')
                    cursor+=span
                    continue
                if entries and entries[group]=='span_head':
                    if (protected or left!=cursor or group+1>=len(groups)
                            or entries[group+1]!='span_tail' or right+groups[group+1]>end):
                        raise ValueError('BASS_SPAN_HARMONIC_BOUNDARY')
                    right+=groups[group+1]
                    if 'pulse_join' in row['development']:
                        from .pulse_plan import linked_packet
                        atoms,_,_ = linked_packet(row['development'],right-left)
                        result.extend((b,d,False) for b,d,_ in atoms)
                        cursor+=span
                        continue
                    held=split_binary(right-left)
                    if len(held)!=1:
                        raise ValueError('BASS_SPAN_DURATION')
                    result.append((*held[0][:2],False))
                    cursor+=span
                    continue
                atoms,rests,_=packet(plan['policy'],row,right-left,group,
                    role='bass',force_attacks=not phrase or protected or cadence)
                if (rests and not phrase) or any(ratio is not None for _,_,ratio in atoms):
                    raise ValueError('ROLE_GROUPED_BASS_EXACT_CARRIER')
                result.extend((base,dots,i in rests) for i,(base,dots,_) in enumerate(atoms))
            cursor+=span
        if sum((Fraction(2**(d+1)-1,b*2**d) for b,d,_ in result),Fraction(0))!=duration:
            raise ValueError('ROLE_GROUPED_BASS_HARMONIC_CLOSURE')
        return tuple(result)
    unit = Fraction(1, 8) if pattern == 'chord_member' else Fraction(3, 8) if plan['meter'] == [6, 8] else Fraction(1, 4)
    if (duration / unit).denominator != 1:
        raise ValueError('DEVELOPED_BASS_HARMONIC_GRID')
    base, dots = (8, 0) if unit == Fraction(1, 8) else (4, 1) if unit == Fraction(3, 8) else (4, 0)
    return ((base, dots, False),) * int(duration / unit)


def domain(plan, voice, measure, attack, harmony, declaration, window, *, cadence=False):
    """Return exact concert (MIDI, diatonic, alter) candidates and degree.

The caller supplies the actual pre-event attack index within the interval.
The reader independently derives it from metrical attacks, excluding ties.
"""
    if not octave_selected(plan) or type(attack) is not int or attack < 0:
        raise ValueError('DEVELOPED_BASS_SELECTION')
    bass = declaration['bass']
    if bass is None or harmony['harmony_kind'] == 'no_chord':
        raise ValueError('DEVELOPED_BASS_NC_SOUND')
    structural = harmony['bass_step'] or harmony['root_step']
    alteration = harmony['bass_alter'] if harmony['bass_step'] else harmony['root_alter']
    if 'octave' in bass:
        return (pitch(structural, bass['octave'], alteration),), bass['degree']
    if bass != {'degree': bass['degree'], 'octave_policy': POLICY}:
        raise ValueError('DEVELOPED_BASS_OCTAVE_AUTHORITY')
    tones = dict(recipe_tones({'kind': harmony['harmony_kind'], 'quality': harmony['quality'],
        'degrees': harmony['degrees']}, policy_id='structured-harmony-timeline-v1'))
    row = row_for(plan, voice, measure)
    degree = bass['degree']
    if attack and not cadence and row['bass_pattern'] == 'chord_member' and degree == 1:
        members = sorted(tones)
        degree = members[attack % len(members)]
    return _degree_domain(harmony, window, degree), degree


def _degree_domain(harmony, window, degree, *, required=True):
    tones = dict(recipe_tones({'kind': harmony['harmony_kind'], 'quality': harmony['quality'],
        'degrees': harmony['degrees']}, policy_id='structured-harmony-timeline-v1'))
    root = pitch(harmony['root_step'], 4, harmony['root_alter'])
    dia = root[1] + degree - 1
    natural = pitch('cdefgab'[dia % 7], dia // 7, 0)
    alter = root[0] + tones[degree] - natural[0]
    if not -2 <= alter <= 2:
        raise ValueError('DEVELOPED_BASS_SPELLING')
    candidates = tuple(pitch('cdefgab'[dia % 7], octave, alter) for octave in range(1, 8)
        if window['sounding_min'] <= pitch('cdefgab'[dia % 7], octave, alter)[0] <= window['sounding_max'])
    if required and not candidates:
        raise ValueError('DEVELOPED_BASS_EMPTY_DOMAIN')
    return candidates


def joint_member_domain(plan, voice, measure, attack, harmony, declaration, window, *, cadence=False, joint=True):
    """Keep structural choices; jointly select unlocked interior chord members.

    Each candidate carries its real degree. The existing joint graph retains
    all tendency, sustain order, range, coverage and probability checks.
    """
    expand = (joint and joint_members_selected(plan) and type(attack) is int and attack > 0
        and not cadence and declaration.get('bass') == {'degree': 1, 'octave_policy': POLICY}
        and row_for(plan, voice, measure)['bass_pattern'] == 'chord_member')
    if not expand:
        values, degree = domain(plan, voice, measure, attack, harmony, declaration, window, cadence=cadence)
        return tuple((degree, value) for value in values)
    tones = dict(recipe_tones({'kind': harmony['harmony_kind'], 'quality': harmony['quality'],
        'degrees': harmony['degrees']}, policy_id='structured-harmony-timeline-v1'))
    result = tuple((degree, value) for degree in sorted(tones)
        for value in _degree_domain(harmony, window, degree, required=False))
    if not result:
        raise ValueError('DEVELOPED_BASS_EMPTY_DOMAIN')
    return result


def monophonic_choice(candidates, center, previous):
    return min(candidates, key=lambda p: (abs(p[0] - center),
        abs(p[0] - previous) if previous is not None else 0, p))
