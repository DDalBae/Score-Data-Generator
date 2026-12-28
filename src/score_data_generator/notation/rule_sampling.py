"""Versioned, addressed finite-domain sampling, with no composer or I/O.

The rational soft weight is base_weight * (12 / (12 + cost - min_cost)) ** 2.
It is deliberately not an optimality claim. Hard feasibility is a caller input;
zero-weight or impossible options never enter the draw. All music addresses
exclude layout, font, capture, iteration order and process-local state.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from fractions import Fraction
from hashlib import sha256
import json
from math import lcm

RHYTHM_LIMITS = (8, 16, 16, 32, 32)
POLICY = 'rule-sampled-music-v1'
LONG_POLICY = 'rule-sampled-music-v2'
TONAL_POLICY = 'rule-sampled-tonal-music-v1'
DEVELOPMENT_POLICY = 'rule-sampled-development-music-v1'
ADVANCED_POLICY = 'rule-sampled-advanced-tonal-music-v1'
from .musical_variety import POLICY as VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY
POLICIES = (POLICY, LONG_POLICY, TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY)
AXES = ('structure', 'motive', 'harmony', 'rhythm', 'activity', 'pitch',
        'register', 'texture', 'expression')


def selected(value):
    return isinstance(value, dict) and value.get('policy', value).get('policy_id') in POLICIES


def document_meters(selection, meters):
    """Check observed meters, including the shared functional trio in 3/4."""
    if not selected(selection) or not meters:
        return False
    policy = selection.get('policy', selection)
    return meters <= {(4, 4), (6, 8)} or (
        meters == {(3, 4)} and policy['policy_id'] == FUNCTIONAL_POLICY and
        policy['sampling']['logical_family'] == 'wind_string_trio')


def long_selected(value):
    return isinstance(value, dict) and value.get('policy', value).get('policy_id') in (LONG_POLICY, TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY)


def validate_length(value, count):
    s = value.get('policy', value)
    sampling = s.get('sampling', s)
    if not long_selected(s):
        if count != 8:
            raise ValueError('RULE_MUSIC_EIGHT_BAR_SCOPE')
        return
    if (type(count) is not int or not 4 <= count <= 128
            or sampling.get('body_measures') != count
            or type(sampling.get('primary_pages')) is not int
            or not 1 <= sampling['primary_pages'] <= 16
            or sampling.get('logical_family') in ('sustained_piano', 'two_voice_drum_kit') and count != 8):
        raise ValueError('RULE_MUSIC_LONG_LENGTH_OR_TARGET_SCOPE')


def address(selection, axis, *parts):
    if not selected(selection) or axis not in AXES:
        raise ValueError('RULE_SAMPLING_ADDRESS')
    s = selection.get('policy', selection)
    a = s['sampling']
    prefix = [s['policy_id'], s['root_seed'], a['logical_family'], s['difficulty'],
        a['seed_index'], a['candidate_index'], axis, a['stream_offsets'][axis], *parts]
    return prefix + ([a['body_measures'], a['primary_pages']] if long_selected(s) else []) + (
        [a['music_style']] if s['policy_id'] in (TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY) else []) + (
        [a['advanced_harmony']] if s['policy_id'] == ADVANCED_POLICY else
        [a.get('advanced_harmony')] if s['policy_id'] in (VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY) and axis == 'harmony' else [])


_DECISION = ContextVar('musical_decision_observer', default=None)


@contextmanager
def observe_choices(callback):
    """Optional inspection of local draws, separate from graph path counts.

    A validator can ask for the very same decision more than once. The token
    identifies its ordered domain, address and masses (including duplicates).
    It never participates in the draw or in an ID. No mutable values escape.
    """
    if not callable(callback):
        raise TypeError('RULE_SAMPLING_OBSERVER')
    token = _DECISION.set(callback)
    try:
        yield
    finally:
        _DECISION.reset(token)


def _publish_draw(address_, candidates, masses, index, law):
    # Purely observational. Use the actual integer masses after quantization.
    # Repeated aliases are distinct tickets but a single musical outcome.
    combined = {}
    for item, mass in zip(candidates, masses, strict=True):
        key = repr(item)
        combined[key] = combined.get(key, 0) + mass
    positive = [m for m in combined.values() if m]
    token = sha256(repr((address_, candidates, tuple(masses), law)).encode()).hexdigest()
    parts = address_ if isinstance(address_, (list, tuple)) else (address_,)
    axis = next((part for part in parts if isinstance(part, str) and part in AXES), None)
    if axis is None:
        axis = next((part for part in parts[1:] if isinstance(part, str)), 'other')
    _DECISION.get()(dict(token=token, axis=axis, law=law, candidates=len(candidates),
        distinct=len(combined), supported=len(positive), picked=index,
        effective_milli=1000 * sum(positive)**2 // sum(v*v for v in positive)))


def integer(address_, upper):
    """Unbiased bounded integer from a fresh, stable address (not an RNG stream)."""
    if type(upper) is not int or not 1 <= upper <= 2**4096:
        raise ValueError('RULE_SAMPLING_WEIGHT_BOUND')
    width = max(1, (upper.bit_length() + 255) // 256)
    limit = 2**(256 * width)
    cutoff = limit - limit % upper
    for retry in range(16):
        raw = b''.join(sha256(json.dumps([address_, retry, i], ensure_ascii=True,
            allow_nan=False, separators=(',', ':'), sort_keys=True).encode()).digest()
            for i in range(width))
        value = int.from_bytes(raw, 'big')
        if value < cutoff:
            return value % upper
    raise ValueError('SEARCH_BUDGET_EXHAUSTED:addressed_integer')


def choose(address_, candidates, *, weights=None, costs=None, law=None):
    """The caller's finite legal domain must have a canonical, stable order."""
    candidates = tuple(candidates)
    if not candidates:
        raise ValueError('NO_FEASIBLE_DOMAIN:empty_legal_candidates')
    if len(candidates) > 512:
        raise ValueError('SEARCH_BUDGET_EXHAUSTED:candidate_domain')
    # Unit masses have denominator one. Keep the identical draw address,
    # upper bound and cumulative order, including repeated candidates.
    if weights is None and costs is None:
        picked = integer(address_, len(candidates))
        if _DECISION.get() is not None:
            _publish_draw(address_, candidates, (1,) * len(candidates), picked, law or 'unit')
        return candidates[picked]
    weights = tuple(weights) if weights is not None else (1,) * len(candidates)
    costs = tuple(costs) if costs is not None else (0,) * len(candidates)
    if len(weights) != len(candidates) or len(costs) != len(candidates):
        raise ValueError('RULE_SAMPLING_DOMAIN_ALIGNMENT')
    if (any(type(n) not in (int, Fraction) or n < 0 for n in weights)
            or any(type(n) not in (int, Fraction) for n in costs)):
        raise ValueError('RULE_SAMPLING_WEIGHT_OR_COST')
    minimum = min(costs)
    masses = [Fraction(w) * (Fraction(12) / (12 + c - minimum))**2
        for w, c in zip(weights, costs, strict=True)]
    denominator = lcm(*(v.denominator for v in masses))
    masses = [int(v * denominator) for v in masses]
    total = sum(masses)
    if not total:
        raise ValueError('NO_FEASIBLE_DOMAIN:zero_weight')
    draw = integer(address_, total)
    for picked, mass in enumerate(masses):
        if draw < mass:
            if _DECISION.get() is not None:
                _publish_draw(address_, candidates, masses, picked, law or 'weighted')
            return candidates[picked]
        draw -= mass
    raise AssertionError('RULE_SAMPLING_CDF')


def packet(selection, row, span, group, *, role, force_attacks=False, min_atoms=1):
    from .music_development import selected as development_selected, rhythm_packet
    if development_selected(selection):
        return rhythm_packet(selection,row,span,group,role=role,force_attacks=force_attacks,
            min_atoms=min_atoms,base_packet=_ordinary_packet)
    return _ordinary_packet(selection,row,span,group,role=role,force_attacks=force_attacks,min_atoms=min_atoms)


def _ordinary_packet(selection, row, span, group, *, role, force_attacks=False, min_atoms=1,max_base_override=None,reserve_carrier=True,material_scale=Fraction(1)):
    from .rule_music import roll_attack
    if reserve_carrier and group == 0 and roll_attack(selection, row):
        # A stem-owned roll needs one ungrouped carrier. Reserve it before
        # rhythmic event allocation; its notated time still fills this group.
        if span == Fraction(1, 4):
            return ((4, 0, None),), (), False
        if span == Fraction(3, 8):
            return ((4, 1, None),), (), False
        raise ValueError('RULE_ROLL_METRIC_GROUP')
    """Construct a group from atoms and exact remainder reachability.

    A finite DAG of remaining Fractions proves completion before each choice.
    The source-owned tuplet allocator separately reserves its rational windows.
    No completed measure/packet bank or rounded tail is used here.
    """
    from .music_development import sentence_selected
    if (selection.get('sampling', {}).get('selection_mode') is not None
            and selection['sampling']['logical_family'] == 'sustained_piano'):
        # Choose the amount of movement first. Free durations are uniform
        # over complete legal rest/note spellings at that count, rather than
        # repeated locally uniform choices that prefer short paths.
        from .selection_law import draw, episode
        from .pulse_plan import legal_counts
        grade = int(selection['difficulty'][1])
        limit = RHYTHM_LIMITS[grade-1]
        counts = tuple(n for n in legal_counts(span, limit) if min_atoms <= n <= grade)
        focus = {'sparse': 1, 'release': 1, 'response': 2, 'dense': grade-1}[row['activity']]
        law = episode(selection, 'rhythm_material',
                      (row['voice_id'], row['reference_section']))
        count = draw(law, address(selection, 'rhythm', 'support_count',
            row['voice_id'], row['measure_index'], group), counts,
            costs=[6*abs(n-focus) for n in counts])
        return _sampled_packet(selection, dict(row, pulse_count=count), span, group, role=role,
            force_attacks=force_attacks, min_atoms=min_atoms, max_base_override=limit)
    if sentence_selected(selection):
        return _sampled_packet(selection,row,span,group,role=role,force_attacks=force_attacks,
            min_atoms=min_atoms,max_base_override=max_base_override,material_scale=material_scale)
    if material_scale != 1:
        raise ValueError('RULE_SAMPLING_MATERIAL_SCALE_SELECTION')
    if type(span) is not Fraction or span <= 0 or span > 1 or type(min_atoms) is not int or not 1<=min_atoms<=2:
        raise ValueError('RULE_SAMPLING_RHYTHM_SPAN')
    grade = int(selection['difficulty'][1])
    max_base = RHYTHM_LIMITS[grade - 1]
    if max_base_override is not None:
        if type(max_base_override) is not int or max_base_override not in (4,8,16,32) or max_base_override>max_base:
            raise ValueError('RULE_SAMPLING_RHYTHM_ATOM_BOUND')
        max_base=max_base_override
    atoms = tuple((base, dots, None) for base in (1, 2, 4, 8, 16, 32)
        if base <= max_base for dots in (0, 1)
        if Fraction(2**(dots+1)-1, base * 2**dots) <= span)
    duration = {a: Fraction(2**(a[1]+1)-1, a[0] * 2**a[1]) for a in atoms}
    reachable = {Fraction(0): True}

    def completes(left):
        if left not in reachable:
            reachable[left] = any(d <= left and completes(left-d) for d in duration.values())
        return reachable[left]

    if not completes(span):
        raise ValueError('NO_FEASIBLE_DOMAIN:exact_rhythm_remainder')
    values, rests, left = [], [], span
    key = (row['voice_id'], row['reference_section'], row['measure_index'], group,
        span.numerator, span.denominator)
    while left:
        legal = [a for a in atoms if duration[a] <= left and completes(left-duration[a])
            and (len(values)+1>=min_atoms or duration[a]<left)]
        target = (8 if row['activity'] == 'dense' else 2 if row['activity'] in ('sparse', 'release') else 4)
        costs = [abs(a[0] - target * (2 if grade >= 3 else 1)) // 2 for a in legal]
        atom = choose(address(selection, 'rhythm', *key, len(values)), legal, costs=costs)
        is_rest = (not force_attacks and row['activity'] == 'silence')
        if not force_attacks and row['activity'] != 'silence' and values:
            is_rest = choose(address(selection, 'activity', *key, len(values)), (False, True),
                weights=(12, 4 if row['activity'] in ('sparse', 'release') else 1))
        if is_rest:
            rests.append(len(values))
        values.append(atom)
        left -= duration[atom]
        if len(values) > 64:
            raise ValueError('SEARCH_BUDGET_EXHAUSTED:rhythm_atoms')
    return tuple(values), tuple(rests), len(values) > 1 and all(a[0] >= 8 for a in values) and not rests


def _sampled_packet(selection,row,span,group,*,role,force_attacks,min_atoms,
        max_base_override=None,material_scale=Fraction(1)):
    """Exact complete source-packet draw; a unique terminal pad is not music.

    The returned source durations are scaled by the development owner. The
    finite latent palette is the inverse image of the admitted emitted grid;
    latent material is not printed at a finer difficulty. Free is uniform over
    complete legal duration/rest packets, conditional on this source span,
    the phrase's atom count (when supplied) and attack obligations. Weighted
    uses the same edge-product law within each count.
    """
    from .selection_law import mode_for,laws_for
    from .path_sampling import sample_paths
    if (type(span) is not Fraction or span<=0 or type(material_scale) is not Fraction
            or material_scale not in (Fraction(1,2),Fraction(1),Fraction(2))
            or span*material_scale>1 or type(min_atoms) is not int or not 1<=min_atoms<=3):
        raise ValueError('RULE_SAMPLING_RHYTHM_SPAN')
    grade=int(selection['difficulty'][1]);limit=RHYTHM_LIMITS[grade-1]
    if max_base_override is not None:
        if type(max_base_override) is not int or max_base_override not in (4,8,16,32) or max_base_override>limit:
            raise ValueError('RULE_SAMPLING_RHYTHM_ATOM_BOUND')
        limit=max_base_override
    # Construct source material first. Every duration has exactly one emitted
    # binary spelling under the selected literal scale factor.
    def source_base(base):
        value=Fraction(base)*material_scale
        return int(value) if value.denominator==1 else value
    atoms=tuple((source_base(base),dots,None)
        for base in (1,2,4,8,16,32) if base<=limit for dots in (0,1)
        if Fraction(2**(dots+1)-1,base*2**dots)<=span*material_scale)
    duration={a:Fraction(2**(a[1]+1)-1,2**a[1])/a[0] for a in atoms}
    if not atoms:raise ValueError('NO_FEASIBLE_DOMAIN:exact_rhythm_remainder')
    maximum=int(span/min(duration.values()))
    if maximum>64:raise ValueError('SEARCH_BUDGET_EXHAUSTED:rhythm_atoms')
    contour = row.get('pulse_count')
    if contour is not None:
        from .pulse_plan import legal_counts
        counts = [n for n in legal_counts(span*material_scale,limit) if n >= min_atoms]
        if not counts:
            raise ValueError('NO_FEASIBLE_DOMAIN:obligatory_metric_pulse')
        if type(contour) is not int or not 1 <= contour <= 32:
            raise ValueError('PULSE_COUNT')
        # A clipped group or a coverage obligation may exclude the latent
        # count. Resolve only within the actual domain, before any event.
        from .selection_law import draw
        maximum = contour if contour in counts else draw(
            laws_for(mode_for(selection),selection['root_seed'],'pulse_reservation',
                     ((row['voice_id'],row['measure_index']),))[0],
            address(selection,'rhythm','pulse_reservation',row['voice_id'],row['measure_index'],
                    group,contour,min_atoms,limit,str(span),str(material_scale)),counts,
            costs=[8*abs(n-contour) for n in counts])
    candidates=(None,)+tuple((atom,rest) for atom in atoms for rest in (False,True))
    target=8 if row['activity']=='dense' else 2 if row['activity'] in ('sparse','release') else 4
    # A metric release can leave one long breath after the attack. Previously
    # sparse and release had identical edge costs, including their rests.
    # This is a preference only: the complete free law still counts each
    # legally spelled path once, and held/slurred groups remain protected.
    release=row['activity']=='release' and not force_attacks
    def advance(left,candidate,index):
        if candidate is None:
            return (left,0) if contour is None and left==0 and index>=min_atoms else None
        atom,rest=candidate
        if not left or duration[atom]>left:return None
        if force_attacks and rest:return None
        if not force_attacks and row['activity']=='silence' and not rest:return None
        if row['activity']!='silence' and not index and rest:return None
        remaining=left-duration[atom]
        if contour is not None:
            count = maximum-index-1
            if (not remaining and count or remaining and (not count or count not in
                    legal_counts(remaining*material_scale,limit))):
                return None
        if not remaining and index+1<min_atoms:return None
        # This preference concerns latent material duration. Scaling is still
        # literal arithmetic, not a relabelled preference for longer notes.
        cost=int(abs(atom[0]-target*(2 if grade>=3 else 1))/2)
        if rest:cost+=2 if row['activity'] in ('sparse','release','silence') else 8
        if release:
            if rest and not remaining:
                cost=0 if duration[atom]*2>=span else cost//2
            elif index:
                cost+=4
        return remaining,cost
    policy=selection.get('policy',selection);mode=mode_for(selection)
    episode=(row['voice_id'],row['reference_section'],row.get('phrase_id',
        row.get('development',{}).get('phrase_id',row['reference_section'])))
    law=laws_for(mode,policy['root_seed'],'rhythm_material',(episode,))[0]
    key=(row['voice_id'],row['reference_section'],row['measure_index'],group,
        span.numerator,span.denominator,material_scale.numerator,material_scale.denominator)
    # The same reference packet can be requested by several voices and by
    # repeated projections. Cache only immutable choices for the complete
    # lattice and its exact address, never the transformed score or evidence.
    from score_data_generator.dataset.validation_session import operation_computation_result
    packet_address=['rhythm-material-packet-v1',address(selection,'rhythm',*key)]
    if contour is not None:
        packet_address.extend(['phrase-count',maximum])
    binding=dict(address=packet_address,law=law,limit=limit,grade=grade,
        activity=row['activity'],force_attacks=force_attacks,min_atoms=min_atoms,
        span=[span.numerator,span.denominator],scale=[material_scale.numerator,material_scale.denominator])
    def draw_packet():
        return list(sample_paths((candidates,)*maximum,span,advance,law=law,
            address=packet_address,terminal=lambda left:left==0).path)
    path,_=operation_computation_result('notation.reference_packet','duration-rest-path',binding,draw_packet)
    values=[];rests=[]
    for selected_index in path:
        candidate=candidates[selected_index]
        if candidate is None:continue
        atom,rest=candidate
        if rest:rests.append(len(values))
        values.append(atom)
    return tuple(values),tuple(rests),len(values)>1 and all(a[0]/material_scale>=8 for a in values) and not rests
