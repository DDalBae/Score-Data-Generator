"""Phrase-role obligations and bounded history on the shared tonal graph.

Pure plan/edge mathematics. No events, optimizer, render calls or task paths.
Historical selections never enter this owner.
"""
from fractions import Fraction

POLICY = 'rule-sampled-varied-tonal-music-v3'
ALGORITHM = 'global-phrase-role-voice-leading-v1'
FORMS = ('statement_response_return', 'contrast_return', 'build_release')
MOVING = ('lead', 'counterline', 'moving_inner')


def selected(value):
    return isinstance(value, dict) and value.get('policy', value).get('policy_id') in (POLICY, 'rule-sampled-varied-tonal-music-v4')


def purposes(selection, count):
    from .musical_variety import options
    name = options(selection)['phrase_form']
    if name == 'statement_response_return':
        return ['exposition', 'response', 'return', 'closure']
    if name == 'contrast_return':
        return ['exposition', 'contrast', 'closure'] if count < 12 else [
            'exposition', 'contrast', 'development', 'return', 'closure']
    if name == 'build_release':
        return ['exposition', 'climax', 'closure'] if count < 12 else [
            'exposition', 'development', 'climax', 'closure']
    raise ValueError('ROLE_FORM_SELECTION')


def condition_roles(selection, rows, sections, voices, theory, development):
    from .advanced_tonality import held_measure
    from .rule_sampling import address, choose
    roles = dict(voices)
    plans = {s['section_id']: s for s in (development or {}).get('sections', [])}
    lead_transforms={}
    for identity,plan in plans.items():
        transform=plan['rhythm_transform']
        # A selected voiced arpeggio has an existing eighth-note carrier.
        # Resolve the independent lead's exact transform before creating notes,
        # instead of calling identical eighth streams an independent relation.
        if (roles[plan['lead_voice']]=='melody' and transform=='identity' and any(
                r['section_id']==identity and roles[r['voice_id']]=='broken_chord'
                and r['texture']=='voiced_arpeggio' for r in rows)):
            transform=choose(address(selection,'rhythm',plan['lead_voice'],identity,'role_lead_transform'),
                ('augment','diminish'))
        lead_transforms[identity]=transform
    for row in rows:
        if 'development' not in row:
            continue
        role = roles[row['voice_id']]
        lead = plans[row['section_id']]['lead_voice']
        if row['voice_id'] == lead:
            phrase_role = 'lead'
        elif role == 'bass':
            phrase_role = 'bass'
        elif role == 'broken_chord':
            phrase_role = row['phrase_role']
        elif row['activity'] in ('silence', 'sparse', 'release'):
            phrase_role = 'held_inner'
        else:
            melodic = [v for v, r in voices if r in ('melody', 'support') and v != lead]
            phrase_role = 'counterline' if row['voice_id'] == melodic[0] else 'moving_inner'
        row['phrase_role'] = phrase_role
        held = held_measure(theory, row['voice_id'], row['measure_index'])
        relation = ('held' if held or phrase_role == 'held_inner' else
            'material' if phrase_role == 'lead' else 'complementary' if phrase_role == 'counterline' else 'independent')
        row['development']['rhythm_relation'] = relation
        lead_transform=lead_transforms[row['section_id']]
        if relation=='material':
            row['development']['rhythm_transform']=lead_transform
        if relation in ('independent', 'complementary'):
            # Distinct addressed material rather than all voices copying the lead.
            row['development']['material_voice'] = row['voice_id']
            if role!='broken_chord':
                row['development']['rhythm_transform']=choose(address(selection,'rhythm',
                    row['voice_id'],row['section_id'],'role_transform'),
                    tuple(t for t in ('identity','augment','diminish') if t!=lead_transform))
        if role == 'bass' and not held and selection['sampling']['harmony_mode'] == 'auto':
            # Activity determines real rests/attacks, not a second pitch freeze.
            # An unlocked interior must follow the member-motion owner even
            # when a sparse/releasing phrase contains several exact attacks.
            row['bass_pattern'] = 'chord_member'
    return rows


def context(plan, voice, measure):
    return next(b for b in plan['bars'] if b['voice_id'] == voice and b['measure_index'] == measure)


def history_edge(old, current, duration, role, *, held=False):
    """Sufficient bounded memory; section/rest boundaries do not clear it.

    Tuple stores older attack, equal run, AB run and repeated metrical duration.
    The most recent pitch lives in the graph's existing lane state. Held/tied
    continuations retain the prior attack history without incrementing counts.
    Intent labels never disable this edge cost.
    """
    previous = old[1:4] if old else None
    memory = old[6] if old and len(old) > 6 else (None, 0, 0, Fraction(0))
    if held and old:
        return memory, 0
    older, run, cycle, elapsed = memory
    same = previous is not None and current[0] == previous[0]
    alternate = older is not None and previous is not None and current[0] == older[0] != previous[0]
    run = min(4, run + 1) if same else 1
    cycle = min(4, cycle + 1) if alternate else 0
    elapsed = min(Fraction(1, 2), elapsed + duration if same else duration)
    weight = 3 if role in ('lead', 'counterline') else 2 if role == 'moving_inner' else 1
    cost = weight * ((0, 0, 8, 24, 48)[run] + int(24 * elapsed)) if same else 0
    if alternate:
        cost += weight * (0, 4, 12, 24, 40)[cycle]
    return (previous, run, cycle, elapsed), cost


def history_key(state):
    """Equal hard state and two-attack pitch context; no history is reset."""
    return tuple(row[:6] + ((row[6][0][0] if row[6][0] is not None else None,)
        if len(row)>6 else ()) for row in state)


def history_leq(first, second):
    """A sufficient, exact dominance relation for the unchanged edge cost.

    Same pitch/spelling, release, harmonic obligation and older MIDI give the
    same legal continuations. Each nonnegative run/cycle/duration term is
    monotone under every next attack (or held continuation). A path with no
    larger accumulated cost and these no-larger memories cannot become better
    than its dominator. The caller also preserves lexicographic ties. Unlike a
    beam, this does not discard incomparable histories or cap the candidates.
    """
    return history_key(first)==history_key(second) and all(
        all(a<=b for a,b in zip(left[6][1:],right[6][1:],strict=True))
        for left,right in zip(first,second,strict=True) if len(left)>6)


def _same_key_history_leq(first, second):
    """Memory comparison ONLY after the caller establishes equal history_key.

    Internal explicit-profile bucket predicate, not a general dominance API.
    Each caller obtains both immutable states from one exact history-key
    bucket (dictionary equality, not merely equal hashes). Thus row order,
    hard pitch/spelling/release/harmony and older MIDI already agree. Reusing
    that established equality removes no candidates or history constraints.
    Use history_leq for arbitrary states or any caller without this invariant.
    """
    return all(
        all(a<=b for a,b in zip(left[6][1:],right[6][1:],strict=True))
        for left,right in zip(first,second,strict=True) if len(left)>6)


def future_history_domains(layers, *, policy=None, candidate_layers=None):
    """Next attack domains; selected instrumental roles may exclude zero suffixes.

    Original two-field (pitches, held) rows keep their existing meaning. The
    optional candidate rows additionally carry the exact next attack duration.
    Callers retain the original domains and indices for the musical graph.
    """
    if candidate_layers is not None and (policy or {}).get('arrangement_order') == 'instrumental_roles':
        layers=candidate_layers
    upcoming={};result=[]
    for rows in reversed(layers):
        result.append(dict(upcoming));upcoming.update(rows)
    return tuple(reversed(result))


def canonical_history(state, future):
    """Normalize only provably irrelevant memory before the next attack.

    No section/rest boundary appears here. If a next attack cannot equal the
    previous pitch, its run/duration branch resets regardless of old values.
    If it cannot close ABA, its cycle branch resets. That attack then installs
    identical fresh memory for every represented path. Counts 3 and 4 are
    suffix-equivalent: the next increment is min(4, count + 1), or it resets.
    Held rows preserve this equivalence with zero cost. Their other terms stay
    intact. Sounding pitch/spelling/release/harmonic state is never removed.
    """
    result=[]
    for row in state:
        if len(row)<=6:
            result.append(row);continue
        upcoming=future.get(row[0],((),False));values,held=upcoming[:2]
        older,run,cycle,elapsed=row[6]
        run=min(run,3);cycle=min(cycle,3)
        if held:
            result.append(row[:6]+((older,run,cycle,elapsed),));continue
        if row[1] not in values:run=0;elapsed=Fraction(0)
        elif len(upcoming)==3:
            # Same next pitch saturates at 1/2 above this threshold; another
            # pitch resets elapsed to its own duration. Both successors and
            # their charged costs are therefore identical. Held keeps memory.
            elapsed=min(elapsed,max(Fraction(0),Fraction(1,2)-upcoming[2]))
        if older is None or older[0] not in values or older[0]==row[1]:older=None;cycle=0
        result.append(row[:6]+((older,run,cycle,elapsed),))
    return tuple(result)


def layer_history_canonicalizer(future):
    """Bounded per-lane reuse of the exact formula within one graph layer.

    A row's canonical memory depends only on that complete row and its next
    attack domain. Other voices cannot affect it. Snapshot all domains here;
    no cache or mutable caller table escapes to another layer/operation.
    """
    from functools import lru_cache
    domains = {key: (frozenset(row[0]), *row[1:]) for key, row in future.items()}
    @lru_cache(maxsize=4096)
    def row_value(row):
        return canonical_history((row,), domains)[0]
    return lambda state: tuple(row_value(row) for row in state)


def transform_packet(material, rests, transform, span, *, limit):
    """Exact dilation of one half-group material, tiled to the same group.

    Ratios/nominal durations are not rounded. This local material derivation
    is reported separately from whole-phrase recurrence and novelty.
    """
    factor = {'identity': Fraction(1), 'augment': Fraction(2), 'diminish': Fraction(1, 2)}[transform]
    transformed = tuple((int(Fraction(base)/factor), dots, ratio) for base, dots, ratio in material)
    if any(Fraction(base)/factor != int(Fraction(base)/factor) or int(Fraction(base)/factor) > limit
           for base, _, _ in material):
        raise ValueError('ROLE_RHYTHM_TRANSFORM_NOTATION_BOUND')
    repeats = int(2/factor)
    values = transformed * repeats
    indices = tuple(j*len(material)+i for j in range(repeats) for i in rests)
    if len(values) > 64 or sum((Fraction(2**(dots+1)-1, base*2**dots) for base, dots, _ in values), Fraction(0)) != span:
        raise ValueError('ROLE_RHYTHM_TRANSFORM_CLOSURE')
    return values, indices
