"""Closed lane selection and finite spelling domains, independent of generation."""
from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
import re

from .voicing import pitch, NATURAL

POLICY = 'constrained-spelled-voicing-v2'
ALGORITHM = 'global-candidate-voice-leading-v1'
TONAL_ALGORITHM = 'global-contextual-voice-leading-v1'
DEVELOPMENT_ALGORITHM = 'global-development-voice-leading-v1'
ADVANCED_ALGORITHM = 'global-advanced-functional-voice-leading-v1'
STRICT_ALGORITHM = 'global-strict-four-part-voice-leading-v1'
from .role_motion import ALGORITHM as ROLE_ALGORITHM
CONTEXTUAL_ALGORITHMS = (TONAL_ALGORITHM, DEVELOPMENT_ALGORITHM, ADVANCED_ALGORITHM, STRICT_ALGORITHM, ROLE_ALGORITHM)
PASSING = 'anchored-passing-bass-v1'


def selected(value):
    return (value.get('policy_id') if type(value) is dict else getattr(value, 'policy_id', None)) == POLICY


def instrumental_arrangement(family, instrumentation, selection):
    """A declared general ensemble role is not a permanent vertical staff lane."""
    from .instrument_profiles import selected_resource_profile
    from .selection_law import mode_for
    policy = (selection or {}).get('policy', selection or {})
    sampling = policy.get('sampling', policy)
    return (family == 'ensemble_score_bounded'
        and type(instrumentation) is dict and selected_resource_profile(instrumentation)
        and len(instrumentation.get('parts', ())) > 1
        and policy.get('policy_id') == 'rule-sampled-varied-tonal-music-v4'
        and sampling.get('music_style') != 'strict-four-part-v1'
        and mode_for(policy) is not None)


def check_arrangement_binding(policy, family, instrumentation, selection):
    expected = instrumental_arrangement(family, instrumentation, selection)
    if (policy.get('arrangement_order', 'strict_register') == 'instrumental_roles') != expected:
        raise ValueError('CONSTRAINED_ARRANGEMENT_SELECTION_BINDING')


def requires_melody_ceiling(policy, voice_role, instrument):
    """Keep bass, keyboard/fretted and strict voices under their existing ceiling."""
    from .instrument_profiles import PROTECTED_REGISTER_INSTRUMENTS
    return not (policy.get('arrangement_order') == 'instrumental_roles'
        and voice_role == 'support' and instrument not in PROTECTED_REGISTER_INSTRUMENTS)


def _identifier(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}', value) is not None


def normalize(value, harmony=None):
    if (type(value) is not dict or set(value) - {'search_profile', 'arrangement_order'} != {'policy_id','algorithm','principal','slots','passing'}
            or not selected(value) or value['algorithm'] not in (ALGORITHM, *CONTEXTUAL_ALGORITHMS)
            or type(value['principal']) is not dict or set(value['principal']) - {'voicing'}
            or type(value['slots']) is not list or not 1 <= len(value['slots']) <= 1024):
        raise ValueError('CONSTRAINED_VOICING_FIELDS')
    if 'arrangement_order' in value:
        if (value['arrangement_order'] not in ('strict_register', 'instrumental_roles')
                or value['arrangement_order'] == 'instrumental_roles' and value['algorithm'] != ROLE_ALGORITHM):
            raise ValueError('CONSTRAINED_ARRANGEMENT_ORDER')
    if 'search_profile' in value:
        from .graph_profiles import profile_limits
        profile_limits(value['search_profile'])
        if value['algorithm'] != ROLE_ALGORITHM:
            raise ValueError('CONSTRAINED_SEARCH_PROFILE_ROLE_CONTEXT')
    if 'voicing' in value['principal']:
        from .voicing import normalize_policy, POLICY as OLD
        old = value['principal']['voicing']
        if type(old) is not dict or old.get('policy_id') != OLD or old != normalize_policy(old, harmony):
            raise ValueError('CONSTRAINED_PRINCIPAL_VOICING')
    ids = set()
    for row in value['slots']:
        fields = {'voice_id','harmony_ref','placement','occurrences','required_degrees','register'}
        if value['algorithm'] in CONTEXTUAL_ALGORITHMS:
            fields.add('lane_order')
            if row.get('placement')=='single':fields.add('degree_options')
            if value['algorithm']==STRICT_ALGORITHM and row.get('placement')=='inner_pair':fields.add('degree_options')
        if 'interior_degrees' in row:
            fields.add('interior_degrees')
            interior = row['interior_degrees']
            if (value['algorithm'] != ROLE_ALGORITHM or row.get('placement') != 'single'
                    or type(row.get('degree_options')) is not list or len(row['degree_options']) != 1
                    or type(interior) is not list or not 1 <= len(interior) <= 2
                    or any(type(n) is not int or n not in (1, 3, 5) or n in row['degree_options'] for n in interior)
                    or interior != sorted(set(interior))):
                raise ValueError('CONSTRAINED_INTERIOR_DEGREES')
        if 'degree_allocations' in row:
            fields |= {'degree_allocations','placement_options','coverage_scope'}
            if (value['algorithm'] not in CONTEXTUAL_ALGORITHMS or value['algorithm']==STRICT_ALGORITHM
                    or row.get('coverage_scope')!='harmonic_interval' or row.get('required_degrees')!=[]
                    or type(row['degree_allocations']) is not list or not 1<=len(row['degree_allocations'])<=16
                    or type(row['placement_options']) is not list or not row['placement_options']
                    or len(set(row['placement_options']))!=len(row['placement_options'])
                    or any(p not in ('close','drop2') for p in row['placement_options'])
                    or any(type(ds) is not list or len(ds)!=len(row['occurrences'])
                        or ds!=sorted(set(ds)) or any(type(d) is not int or not 1<=d<=13 for d in ds)
                        for ds in row['degree_allocations'])):
                raise ValueError('CONSTRAINED_JOINT_ALLOCATION_DOMAIN')
        if (type(row) is not dict or set(row) != fields
                or not _identifier(row['voice_id']) or not _identifier(row['harmony_ref'])
                or type(row['placement']) is not str or row['placement'] not in ({'single','close','open','drop2','inner_pair'}
                    if value['algorithm'] in (ADVANCED_ALGORITHM,STRICT_ALGORITHM,ROLE_ALGORITHM) else {'single','close','open','drop2'})
                or type(row['occurrences']) is not list
                or len(row['occurrences']) not in ({1} if row['placement']=='single' else {2} if row['placement']=='inner_pair' else {4} if row['placement']=='drop2' else {3,4})
                or type(row['required_degrees']) is not list
                or any(type(d) is not int or not 1<=d<=13 for d in row['required_degrees'])
                or row['required_degrees'] != sorted(set(row['required_degrees']))
                or type(row['register']) is not list or len(row['register']) != 2
                or any(type(n) is not int for n in row['register']) or not 0<=row['register'][0]<=row['register'][1]<=127):
            raise ValueError('CONSTRAINED_VOICING_SLOT')
        if value['algorithm'] in CONTEXTUAL_ALGORITHMS and (type(row['lane_order']) is not list
                or len(row['lane_order']) != len(row['occurrences'])
                or any(not _identifier(l) for l in row['lane_order'])
                or len(set(row['lane_order'])) != len(row['lane_order'])):
            raise ValueError('CONSTRAINED_TONAL_LANE_ORDER')
        if 'degree_options' in row and (type(row['degree_options']) is not list
                or not row['degree_options'] or row['degree_options']!=sorted(set(row['degree_options']))
                or any(type(d) is not int or not 1<=d<=13 for d in row['degree_options'])
                or row['required_degrees']):
            raise ValueError('CONSTRAINED_TONAL_SINGLE_DEGREE_DOMAIN')
        key=row['voice_id'],row['harmony_ref']
        if key in ids:raise ValueError('CONSTRAINED_VOICING_DUPLICATE_SLOT')
        ids.add(key); lanes=set(); degrees=[]
        for occurrence in row['occurrences']:
            if (type(occurrence) is not dict or set(occurrence)!={'lane_id','degree','octave_offset'}
                    or not _identifier(occurrence['lane_id']) or occurrence['lane_id'] in lanes
                    or type(occurrence['degree']) is not int or not 1<=occurrence['degree']<=13
                    or type(occurrence['octave_offset']) is not int or occurrence['octave_offset'] not in {-1,0,1}
                    or row['placement'] != 'open' and occurrence['octave_offset'] != 0):
                raise ValueError('CONSTRAINED_DEGREE_OCCURRENCE')
            lanes.add(occurrence['lane_id']); degrees.append(occurrence['degree'])
        if not set(row['required_degrees'])<=set(degrees):
            raise ValueError('CONSTRAINED_REQUIRED_DEGREE')
        if any(degrees.count(d)>1 and d not in {1,5} for d in degrees):
            raise ValueError('CONSTRAINED_FORBIDDEN_DOUBLING')
        if row['placement'] in {'close','drop2'} and len(set(degrees))!=len(degrees):
            raise ValueError('CONSTRAINED_DOUBLED_CLOSE_PRECURSOR')
    passing=value['passing']
    if (type(passing) is not dict or set(passing)!={'policy_id','windows'} or passing['policy_id']!=PASSING
            or type(passing['windows']) is not list or len(passing['windows'])>256):
        raise ValueError('PASSING_POLICY_FIELDS')
    windows=set()
    from .harmony_timeline import rational
    for row in passing['windows']:
        if (type(row) is not dict or set(row)!={'window_id','voice_id','from_harmony','to_harmony','interior_onsets','kind'}
                or any(not _identifier(row[k]) for k in ('window_id','voice_id','from_harmony','to_harmony'))
                or row['window_id'] in windows or row['from_harmony']==row['to_harmony']
                or type(row['kind']) is not str or row['kind'] not in {'diatonic','chromatic'} or type(row['interior_onsets']) is not list
                or not 1<=len(row['interior_onsets'])<=2):
            raise ValueError('PASSING_WINDOW_FIELDS')
        windows.add(row['window_id'])
        times=[rational(t,positive=True) for t in row['interior_onsets']]
        if times!=sorted(set(times)):raise ValueError('PASSING_WINDOW_ORDER')
    if harmony is not None:
        from .harmony_timeline import normalize as normalize_harmony, POLICY as TIMED
        from .structured_harmony import recipe_tones
        if harmony.get('policy_id')!=TIMED:raise ValueError('CONSTRAINED_HARMONY_TIMELINE_REQUIRED')
        h=normalize_harmony(harmony); events={r['event_id']:r for r in h['events']}
        for row in value['slots']:
            if row['harmony_ref'] not in events:raise ValueError('CONSTRAINED_HARMONY_REFERENCE')
            recipe=h['symbols'][events[row['harmony_ref']]['recipe_ref']]
            if recipe['kind']=='no_chord':raise ValueError('CONSTRAINED_NC_SLOT_FORBIDDEN')
            tones=dict(recipe_tones(recipe,policy_id=TIMED))
            if any(d not in tones for d in [*(o['degree'] for o in row['occurrences']),*row.get('degree_options',[]),
                    *row.get('interior_degrees',[]),
                    *(d for ds in row.get('degree_allocations',[]) for d in ds)]):
                raise ValueError('CONSTRAINED_DEGREE_NOT_SURVIVING')
        for row in passing['windows']:
            if any(ref not in events for ref in (row['from_harmony'],row['to_harmony'])):
                raise ValueError('PASSING_HARMONY_REFERENCE')
    return deepcopy(value)


def plan_inner_turns(slots, selection, plan, harmony, voices):
    '''A quiet line can still articulate several fresh notes over one chord.

    Keep the assigned background tone on the boundary attacks. Bind a small
    alternative domain to the middle of this harmonic interval. It is used
    only if there is a real interior note there. No extra attacks are made.
    '''
    from .music_development import interlocking
    from .structured_harmony import recipe_tones
    from .advanced_tonality import held_measure
    if not interlocking(selection) or selection['sampling']['harmony_mode'] != 'auto':
        return
    voices = {v for v, role in voices if role == 'support'}
    if len(voices) < 2:
        return
    static = selection['sampling']['variety']['repetition_windows']
    declarations = {h['event_id']: h for h in harmony['events']}
    bars = {(b['voice_id'], b['measure_index']): b for b in plan['bars']}
    for slot in slots:
        voice = slot['voice_id']
        if voice not in voices or len(slot.get('degree_options', ())) != 1:
            continue
        event = declarations[slot['harmony_ref']]
        m = event['measure_index']
        bar = bars[voice, m]
        phrase = bar['development']
        if (bar['phrase_role'] != 'sparse_line' or phrase['rhythm_relation'] == 'held'
                or sum(phrase.get('pulse_contour', ())) < 3
                or held_measure(plan['theory'], voice, m)
                or any(w['voice_id'] == voice and w['start_measure'] <= m <= w['end_measure']
                       for w in static)):
            continue
        # Do not add another seventh or a leading tone to a quiet lane.
        tones = recipe_tones(harmony['symbols'][event['recipe_ref']], policy_id=harmony['policy_id'])
        changes = sorted(d for d, _ in tones if d in (1, 3, 5) and d not in slot['degree_options']
                         and not (event['root_degree'] == 5 and d == 3
                                  or event['root_degree'] == 7 and d == 1))
        if changes:
            slot['interior_degrees'] = changes


def displaced_inner_turns(policy, harmony, timeline):
    """Find one actual weak note when the planned inner turn falls on a rest.

    The producer provides its duration cells, the reader its own parsed events.
    Do not infer rests from empty space or quantize a tuplet onset. Only sparse
    slots with a predeclared degree choice can move. A real boundary tone stays
    in place and a turn that already sounds anywhere in the interval suffices.
    """
    slots = [s for s in policy['slots'] if 'interior_degrees' in s]
    if not slots:
        return frozenset()
    declarations = {h['event_id']: h for h in harmony['events']}
    bars = {(s['voice_id'], declarations[s['harmony_ref']]['measure_index']): [] for s in slots}
    for voice, measure, onset, duration, rest in timeline:
        if (voice, measure) in bars:
            bars[voice, measure].append((onset, duration, rest))

    turns = set()
    for slot in slots:
        voice, ref = slot['voice_id'], slot['harmony_ref']
        event = declarations[ref]
        start = Fraction(*event['onset'])
        end = start + Fraction(*event['duration'])
        middle = (start + end) / 2
        cells = bars[voice, event['measure_index']]
        if not any(rest and t <= middle < t + d for t, d, rest in cells):
            continue
        notes = [(t, d) for t, d, rest in cells if not rest and start <= t < t + d <= end]
        if not any(t == start or t + d == end for t, d in notes):
            continue
        if any(attack_slot(slot, event, t, d) is not slot for t, d in notes):
            continue
        # An eighth is the maximum length of a neighbouring articulation.
        # Prefer the closest sounding edge, then the earlier of equal distances.
        candidates = [(max(middle - t - d, t - middle), t, d)
                      for t, d in notes if start < t and t + d < end and d <= Fraction(1, 8)]
        if candidates:
            _, t, d = min(candidates)
            turns.add((voice, ref, t, d))
    return frozenset(turns)


def attack_slot(slot, declaration, onset, duration, *, displaced=()):
    '''Project interior choices in harmonic time, independent of the bar.

    Use half-open intervals. The first and last notes touching a boundary keep
    the original degree, including when one long note covers the midpoint.
    '''
    if 'interior_degrees' not in slot:
        return slot
    start = Fraction(*declaration['onset'])
    span = Fraction(*declaration['duration'])
    end = start + span
    if not start < onset < onset + duration < end:
        return slot
    turns = (start + span/2,)
    # In a long stationary harmony, allow short notes an eighth inside
    # either boundary to move as well. A rest never consumes a turn and
    # the exact first and last attacks remain pinned.
    if span >= Fraction(3,4) and duration <= Fraction(1,8):
        turns += (start + Fraction(1,8), end - Fraction(1,8))
    if (any(onset <= point < onset + duration for point in turns) or
            (slot['voice_id'], slot['harmony_ref'], onset, duration) in displaced):
        return dict(slot, degree_options=sorted(slot['degree_options'] + slot['interior_degrees']))
    return slot


@dataclass(frozen=True,slots=True)
class Candidate:
    # Each leaf retains (lane identity, degree occurrence, exact sounding pitch).
    precursor: tuple
    leaves: tuple
    moved_lane: str|None

    @property
    def pitches(self):return tuple(p for _,_,p in self.leaves)


def candidates(root_step,root_alter,recipe,harmony_policy,slot):
    if 'degree_allocations' in slot:
        result=[]
        for degrees in slot['degree_allocations']:
            for placement in slot['placement_options']:
                current={k:v for k,v in slot.items() if k not in ('degree_allocations','placement_options','coverage_scope')}
                current['placement']=placement
                current['occurrences']=[dict(o,degree=d) for o,d in zip(slot['occurrences'],degrees,strict=True)]
                result.extend(candidates(root_step,root_alter,recipe,harmony_policy,current))
        # A different enumeration spelling of the same assigned musical lanes
        # is not another sampling ticket. Keep one canonical resource precursor.
        unique={}
        for c in sorted(result,key=lambda c:(c.leaves,c.precursor,c.moved_lane or '')):
            unique.setdefault(c.leaves,c)
        return tuple(unique[k] for k in sorted(unique))
    if 'degree_options' in slot:
        single={k:v for k,v in slot.items() if k!='degree_options'}
        result=[]
        from itertools import combinations_with_replacement
        choices=((d,) for d in slot['degree_options']) if slot['placement']=='single' else combinations_with_replacement(slot['degree_options'],2)
        for degrees in choices:
            if len(degrees)==2 and degrees[0]==degrees[1] and degrees[0] not in (1,5):continue
            single['occurrences']=[{**o,'degree':d} for o,d in zip(slot['occurrences'],degrees,strict=True)]
            result.extend(candidates(root_step,root_alter,recipe,harmony_policy,single))
        return tuple(sorted(result,key=lambda c:(c.pitches,c.leaves)))
    from .structured_harmony import recipe_tones
    tones=dict(recipe_tones(recipe,policy_id=harmony_policy)); low,high=slot['register']
    root=pitch(root_step,4,root_alter); occurrences=slot['occurrences']; domains=[]
    for occurrence in occurrences:
        degree=occurrence['degree']
        if degree not in tones:raise ValueError('CONSTRAINED_DEGREE_NOT_SURVIVING')
        dia=root[1]+degree-1; natural=pitch('cdefgab'[dia%7],dia//7,0)
        alter=root[0]+tones[degree]-natural[0]
        if not -2<=alter<=2:raise ValueError('CONSTRAINED_SPELLING_BOUND')
        # Precursors may be one octave outside the final register. The final
        # exact realization is checked separately; no footprint/range clamp.
        domains.append(tuple(pitch('cdefgab'[dia%7],o,alter) for o in range(1,8)
            if low-12<=pitch('cdefgab'[dia%7],o,alter)[0]<=high+12))
    result=[]
    for values in product(*domains):
        close=tuple(sorted(((o['lane_id'],o['degree'],p) for o,p in zip(occurrences,values,strict=True)),key=lambda r:(r[2],r[0])))
        if slot['placement']!='open' and len({r[2][0] for r in close})!=len(close):continue
        if slot['placement']!='single' and close[-1][2][0]-close[0][2][0]>=12:continue
        moved=close[-2][0] if slot['placement']=='drop2' else None
        offsets={o['lane_id']:o['octave_offset'] for o in occurrences}
        final=[]
        for lane,degree,p in close:
            shift=-1 if lane==moved else offsets[lane] if slot['placement']=='open' else 0
            final.append((lane,degree,(p[0]+12*shift,p[1]+7*shift,p[2])))
        final=tuple(sorted(final,key=lambda r:(r[2],r[0])))
        if (len({r[2][0] for r in final})!=len(final) or any(not low<=r[2][0]<=high for r in final)
                or final[-1][2][0]-final[0][2][0]>24):continue
        if 'lane_order' in slot:
            # New algorithm: independent ordered voices, not permanent chord
            # degrees. A seventh may resolve into a third in the same lane.
            names = {old: new for new,(old,_,_) in zip(slot['lane_order'], final, strict=True)}
            close = tuple((names[l],d,p) for l,d,p in close)
            final = tuple((names[l],d,p) for l,d,p in final)
            moved = names[moved] if moved is not None else None
        # Duplicate roots/fifths in open position use distinct octave
        # occurrences, with an unambiguous close pitch-class precursor.
        result.append(Candidate(close,final,moved))
    unique={(c.precursor,c.leaves,c.moved_lane):c for c in result}
    return tuple(unique[key] for key in sorted(unique,key=lambda k:(tuple(r[2] for r in k[1]),k[1],k[0],k[2] or '')))


def transition_cost(previous,current,roles):
    """Deterministic style cost; frozen melody is not a decision lane."""
    shared=sorted(set(previous)&set(current)); moved={}; total=0
    for lane in shared:
        a,b=previous[lane],current[lane]; delta=b[0]-a[0]
        if abs(delta)>12:return None
        total+=(2 if roles[lane]=='bass' else 1)*abs(delta)+2*abs(b[1]-a[1])
        total+=4*int(delta!=0 and delta%12==0)
        moved[lane]=delta
    for i,left in enumerate(shared):
        for right in shared[i+1:]:
            if moved[left]*moved[right]<=0:continue
            old=abs(previous[right][0]-previous[left][0])%12
            new=abs(current[right][0]-current[left][0])%12
            if old==new and old in {0,7}:total+=8
    return total


def monophonic_suffix_masks(records, contexts):
    """Necessary hard suffixes, retaining original candidate indices.

    Records are (voice, start, role, harmony, candidate leaves, static mask).
    Only an entire single, stable lane is eligible. Every complete legal path
    survives: its next pitch witnesses each backwards existential step. This
    removes zero-completion branches, never a costly but legal musical path.
    Other voices and all cross-voice constraints remain the graph's authority.
    """
    from .tonal_grammar import resolution_valid
    masks = [frozenset(range(len(row[4]))) for row in records]
    by_voice = {}
    for index, row in enumerate(records):
        by_voice.setdefault(row[0], []).append(index)
    for indices in by_voice.values():
        indices.sort(key=lambda i: records[i][1])
        rows = [records[i] for i in indices]
        # A changing/polyphonic lane can retain multiple historical pitches;
        # this local necessary relation intentionally makes no claim about it.
        if (len({r[1] for r in rows}) != len(rows)
                or len({r[2] for r in rows}) != 1
                or any(not r[4] or any(len(c) != 1 for c in r[4]) for r in rows)):
            continue
        lanes = {c[0][0] for r in rows for c in r[4]}
        if len(lanes) != 1:
            continue
        lane = next(iter(lanes)); role = rows[0][2]
        for row in rows:
            if len(row[4]) != len(row[5]):
                raise ValueError('CONSTRAINED_SUFFIX_STATIC_MASK')
        last = rows[-1]
        allowed = frozenset(j for j, ok in enumerate(last[5]) if ok)
        masks[indices[-1]] = allowed
        for position in range(len(rows) - 2, -1, -1):
            row, following = rows[position:position + 2]
            before, after = contexts[row[3]], contexts[following[3]]
            check_resolution = role != 'bass' or bool(before.get('advanced'))
            following_pitches = tuple(following[4][k][0][2] for k in allowed)
            def reaches(p):
                return any((not check_resolution or resolution_valid(p, q, before, after))
                    and transition_cost({lane: p}, {lane: q}, {lane: role}) is not None
                    for q in following_pitches)
            allowed = frozenset(j for j, c in enumerate(row[4])
                if row[5][j] and reaches(c[0][2]))
            masks[indices[position]] = allowed
    return tuple(masks)


class BoundedTransitionCost:
    """Exact pure style-cost memo; no history, feasibility or graph pruning.

    Only spelling and lane roles affect transition_cost. Durations/history and
    coverage remain independently checked by each graph owner on every edge.
    Keys are immutable complete spelled pitches, never pitch-class aliases.
    """
    def __init__(self, roles, *, max_entries=4096):
        from functools import lru_cache
        from types import MappingProxyType
        if type(max_entries) is not int or not 1 <= max_entries <= 4096:
            raise ValueError('TRANSITION_COST_CACHE_BOUND')
        self.roles = MappingProxyType(dict(roles))
        # Conservative tuple/int/dict-key retention allowance for both keys and
        # the result. A cache is local to one finite allocation, never persisted.
        self.max_entries = min(max_entries, max(1, (8 * 1024 * 1024) //
            (512 + 400 * max(1, len(self.roles)))))
        bound_roles = self.roles
        @lru_cache(maxsize=self.max_entries)
        def compute(previous, current):
            return transition_cost(dict(previous), dict(current), bound_roles)
        self._compute = compute

    @staticmethod
    def previous(mapping):
        return tuple(sorted(mapping.items()))

    current = previous

    def __call__(self, previous, current):
        return self._compute(previous, current)

    def cache_info(self):
        return self._compute.cache_info()

    def clear(self):
        self._compute.cache_clear()


def bridge(start,target,kind,interiors,state):
    """All required strict monotone steps; exact spelling is part of a path."""
    count=interiors+1; direction=1 if target[0]>start[0] else -1
    if start[0]==target[0]:raise ValueError('PASSING_ZERO_DIRECTION')
    if kind=='chromatic':
        if target[0]-start[0]!=direction*count:raise ValueError('PASSING_CHROMATIC_ENDPOINT')
        result=[]
        # Preserve the directional destination letter at the intermediate
        # chromatic pitch: A-Bb-B uses B at both later attacks, never a new recipe.
        for index in range(1,count):
            midi=start[0]+index*direction
            dia=start[1]+direction*min(index,abs(target[1]-start[1]))
            natural=pitch('cdefgab'[dia%7],dia//7,0)
            alter=midi-natural[0]
            if not -2<=alter<=2:raise ValueError('PASSING_CHROMATIC_SPELLING')
            result.append((midi,dia,alter))
    else:
        if target[1]-start[1]!=direction*count:raise ValueError('PASSING_DIATONIC_ENDPOINT')
        result=[]
        tonic=(4*state['concert_key_fifths']+(5 if state['key_mode']=='minor' else 0))%7
        for index in range(1,count):
            dia=start[1]+index*direction;step='cdefgab'[dia%7]
            fifths=state['concert_key_fifths']
            order='fcgdaeb' if fifths>0 else 'beadgcf'
            alter=(1 if fifths>0 else -1) if step in order[:abs(fifths)] else 0
            degree=(dia-tonic)%7+1
            if state['key_mode']=='minor' and (state['minor_policy']=='harmonic' and degree==7
                    or state['minor_policy']=='melodic' and direction>0 and degree in {6,7}):alter+=1
            result.append(pitch(step,dia//7,alter))
        values=[start,*result,target]
        if any((b[0]-a[0])*direction<=0 or abs(b[0]-a[0])>3 for a,b in zip(values,values[1:])):
            raise ValueError('PASSING_DIATONIC_DIRECTION')
    return tuple(result)


def principal_intent(intent):
    base=deepcopy(intent)
    original=base.pop('voicing')['principal']
    if 'voicing' in original:base['voicing']=deepcopy(original['voicing'])
    return base


def check_context(family,intent):
    spec=normalize(intent['voicing'],intent.get('harmony'))
    check_arrangement_binding(spec, family, intent.get('instrumentation'), intent.get('score_variation'))
    grammar=intent.get('grammar',{})
    if spec['algorithm'] in CONTEXTUAL_ALGORITHMS:
        from .tonal_grammar import selected as tonal_selected
        if not tonal_selected(intent.get('score_variation')):
            raise ValueError('CONSTRAINED_EXPLICIT_TONAL_CONTEXT_REQUIRED')
    if (family not in {'piano_grand_staff','ensemble_score_bounded'}
            or grammar.get('tonal_context',{}).get('policy_id') not in ('tonal-sections-v2','tonal-sections-v3')
            or intent.get('composition',{}).get('policy_id')!='composable-music-v1'
            or any(k in intent for k in ('piano_layout','harmony_bass','pitch_motion','phrase_distribution','measure_repeats'))
            or (family=='piano_grand_staff') != ('voicing' in spec['principal']) and 'score_variation' not in intent):
        raise ValueError('CONSTRAINED_COMPONENT_CONTEXT')
    from .music_features import check_scope
    if 'score_variation' in intent:
        from .metric_rhythm import check_context
        check_context(family, intent)
    else:
        check_scope(family,principal_intent(intent))


def passing_window(policy,voice_id,harmony_ref):
    matches=[w for w in policy['passing']['windows'] if w['voice_id']==voice_id and w['from_harmony']==harmony_ref]
    if len(matches)>1:raise ValueError('PASSING_WINDOW_OVERLAP')
    return matches[0] if matches else None


def slot_for(policy,voice_id,harmony_ref):
    rows=[r for r in policy['slots'] if r['voice_id']==voice_id and r['harmony_ref']==harmony_ref]
    if len(rows)!=1:raise ValueError('CONSTRAINED_SLOT_MEMBERSHIP')
    return rows[0]
