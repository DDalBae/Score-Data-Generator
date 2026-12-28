"""Phrase-role obligations and bounded history on the shared tonal graph.

Pure plan/edge mathematics. No events, optimizer, render calls or task paths.
Historical selections never enter this owner.
"""
from array import array
from fractions import Fraction
from math import prod

POLICY = 'rule-sampled-varied-tonal-music-v3'
ALGORITHM = 'global-phrase-role-voice-leading-v1'
NAMED_FORMS = ('statement_response_return', 'contrast_return', 'build_release')
FORMS = (*NAMED_FORMS, 'evolving')
MOVING = ('lead', 'counterline', 'moving_inner')


def selected(value):
    return isinstance(value, dict) and value.get('policy', value).get('policy_id') in (POLICY, 'rule-sampled-varied-tonal-music-v4')


def purposes(selection, count):
    from .musical_variety import options
    name = options(selection)['phrase_form']
    if name == 'evolving':
        from .music_development import flexible_boundaries
        from .selection_law import draw, laws_for, mode_for
        from .rule_sampling import address
        if not flexible_boundaries(selection) or not 8 <= count <= 128:
            raise ValueError('EVOLVING_FORM_REQUIRES_UNLOCKED_SPANS')
        law, = laws_for(mode_for(selection), selection['root_seed'], 'form', ('span',))
        # Draw the number of destinations first. A longer route does not
        # get more weight just because it admits more partitions.
        sizes = tuple(range(max(2, (count+31)//32), min(16, count//2)+1))
        size = draw(law, address(selection, 'structure', 'destinations'), sizes,
                    costs=[abs(3*n-count) for n in sizes])
        # Begin in motion or hint at the theme before revealing its original
        # shape. Both gestures consume real bars. No future section reference
        # is needed, since the two statements use one latent motif.
        # There is no previous gesture to favour at this point. In particular
        # the number of spans is not evidence for an obligatory exposition.
        from .development_arc import opening
        first = opening(law, address(selection, 'structure', 'opening'), has_following=True,
                        statement='exposition')
        # A developmental opening may remain a process (no literal theme),
        # or reveal the latent theme only after several changing fragments.
        # Pick that fact separately from the number of admissible positions.
        reveal = 0 if first == 'exposition' else None
        if reveal is None and size > 2 and draw(law, address(selection, 'structure', 'literal_theme'),
                                   (True, False), costs=(0, 6)):
            domain = tuple(range(1, size-1))
            reveal = draw(law, address(selection, 'structure', 'theme_entry'), domain,
                          costs=[2*(i-1) for i in domain])
        route = [first]
        for step in range(1, size-1):
            if step == reveal:
                route.append('exposition')
                continue
            previous = route[-1]
            choices = ['contrast', 'development']
            if 'exposition' in route:
                choices.append('response')
            if previous in ('development', 'transition', 'contrast', 'response'):
                choices.append('climax')
            if reveal is not None and step > reveal + 1:
                choices.append('return')
            if step+2 < size:
                choices.append('transition')
            if previous in ('climax','return'):
                choices = ['contrast','transition','development']
                if 'exposition' in route:
                    choices.append('response')
            costs = [5*int(x == previous) + 3*int(x in route)
                     + 3*int(step == size-2 and x not in ('return','climax'))
                     for x in choices]
            route.append(draw(law, address(selection, 'structure', 'next_purpose', *route),
                              choices, costs=costs))
        # The final harmonic landing need not have a separate closing
        # section. A literal return recalls the exposition, and an answer
        # can leave the dominant open without appending a stock coda.
        endings = ['closure', 'contrast']
        if reveal is not None:
            endings.append('response')
        if reveal is not None and len(route) > reveal + 1 and route[-1] != 'return':
            endings.append('return')
        ending = draw(law, address(selection, 'structure', 'ending', *route),
                      endings, costs=[5*int(x==route[-1]) + int(x=='contrast')
                                      for x in endings])
        return [*route, ending]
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
        from .music_development import evolving
        if (not evolving(selection) and roles[plan['lead_voice']]=='melody' and transform=='identity' and any(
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
    # Lanes with no repetition memory have no transformation. Passing
    # their release Fractions through the hash table does work on every
    # Cartesian edge for a value already present in the exact input.
    return lambda state: tuple(row if len(row) <= 6 else row_value(row) for row in state)


def _lane_keys(visible=None):
    """Layer-local labels, with every field retained unless proved invisible.

    Neutral joint templates and ordinary transitions must use the *same*
    injective table. The labels are private indices, never musical IDs.
    """
    labels = {}

    def intern(row):
        if len(labels) < 1024:
            return labels.setdefault(row, len(labels))
        # Lanes are tuples. The fallback cannot collide with an integer label.
        return labels.get(row, row)

    if visible is None:
        key = intern
    else:
        from functools import lru_cache
        key = lru_cache(maxsize=4096)(lambda row: intern(visible(row)))

    def state_key(state):
        return tuple(key(row) for row in state[0]), state[1]
    state_key.lane = key
    return state_key


def _suffix_keys(layers, laws, *, future=None):
    """Equal keys admit identical legal suffixes with identical edge weights.

    Count only future, unheld attacks on this lane up to its next weighted
    attack. Holding a pitch does not advance any repetition counter. A run
    resets or saturates in three attacks. An alternating pair also needs
    the first attack to replace the older pitch. Hard fields never expire.
    """
    from functools import lru_cache
    ahead, horizons = {}, []
    for attacks, law in zip(reversed(layers), reversed(laws), strict=True):
        horizons.append(dict(ahead))
        for lane, (duration, _, held) in attacks.items():
            if held:
                continue
            if law != 'free':
                ahead[lane] = 0, Fraction()
            elif lane in ahead:
                n, span = ahead[lane]
                ahead[lane] = n+1, span+duration
    horizons.reverse()

    def bind(index):
        horizon = horizons[index]

        @lru_cache(maxsize=64)
        def through_weighted(lane):
            # Only for a still-overflowing free frontier. Domains are
            # necessary pitch supersets from the local caller, never a
            # sampled path. A hold keeps the previous equivalence intact.
            sequence = []
            duration = Fraction()
            for j in range(index + 1, len(layers)):
                if lane not in layers[j]:
                    continue
                span, _, held = layers[j][lane]
                domain = future[j - 1].get(lane)
                if held or domain is None or domain[1]:
                    return None
                sequence.append(domain[0])
                duration += span
                if laws[j] != 'free':
                    return sequence, duration
            return None

        def visible(row):
            if len(row) <= 6 or row[0] not in horizon:
                return row[:6]
            n, span = horizon[row[0]]
            if n == 0:
                return row
            older, run, cycle, elapsed = row[6]
            if future is not None and n < 4 and (look := through_weighted(row[0])):
                domains, span = look
                # To charge any previous run, *all* n free attacks and
                # the weighted one must repeat the last pitch. Similarly
                # an old ABA cycle must alternate without interruption.
                # A break resets the corresponding term. With no break
                # the weighted attack adds n + 1 and saturates at four.
                if any(row[1] not in values for values in domains):
                    run, elapsed = 0, Fraction()
                if older is None or any((row[1] if i % 2 else older[0]) not in values
                                        for i, values in enumerate(domains)):
                    older, cycle = None, 0
                run, cycle = min(run, 3 - n), min(cycle, 3 - n)
            if n >= 4:
                older, cycle = None, 0
            if n >= 3:
                run = 1
            elapsed = min(elapsed, max(Fraction(), Fraction(1, 2)-span))
            return row[:6]+((older, run, cycle, elapsed),)

        return _lane_keys(visible)
    return bind


class _ResolvedAttackRow:
    """Expose suffix keys first, materializing just the first representative.

    A lane's canonical state and cost correction depend on its incoming
    history and the neutral lane, never on the other simultaneous choices.
    This view lives for one predecessor. Its labels come from the exact
    visibility rule used for non-prepared rows in the same graph layer.
    """
    def __init__(self, joint, lane_key):
        self.joint = joint
        self.lane_key = lane_key
        self.resolved = [None] * len(joint.lane_ids)

    def materialize(self, template):
        joint = self.joint
        return (tuple(self.resolved[i][0] for i in joint.lane_indices[template]),
                joint.values[template][1])

    def __iter__(self):
        for index, (template, cost, key) in self.indexed():
            yield index, (self.materialize(template), cost, key)

    def indexed(self):
        joint = self.joint
        resolved = self.resolved
        values, indices = joint.values, joint.lane_indices
        for index, code in enumerate(joint.table):
            if code == 1:
                continue
            template = (code >> 16) - 1
            rows, coverage = values[template]
            ordinals = indices[template]
            cost = code & 65535
            # A three-lane Cartesian layer is common under a fixed melody.
            # Avoid list assembly on the many repeated triples. The first
            # use of any lane always takes the same general resolution path.
            if len(ordinals) == 3:
                a, b, c = ordinals
                x, y, z = resolved[a], resolved[b], resolved[c]
                if x is not None and y is not None and z is not None:
                    key = (x[2], y[2], z[2]), coverage
                    yield index, (template, cost + x[1] + y[1] + z[1], key)
                    continue
            labels = []
            for pos, ordinal in enumerate(ordinals):
                item = resolved[ordinal]
                if item is None:
                    updated, delta = joint._resolve(rows[pos])
                    item = resolved[ordinal] = updated, delta, self.lane_key(updated)
                labels.append(item[2])
                cost += item[1]
            yield index, (template, cost, (tuple(labels), coverage))


class _JointAttacks:
    """Operation-local memo for one wide simultaneous attack.

    A sparse 4096-edge cache can saturate after just a few dozen distinct
    pitch combinations. Thousands of histories still repeat those exact
    base transitions. Store 32-bit references to *neutral* successors and
    their costs, then reconstruct the incoming history separately. Never
    deduplicate candidate paths or omit a coverage state from either key.
    """
    def __init__(self, width, advance, layer, rewrite):
        self.width = width
        self.advance = advance
        self.layer = layer
        self.rewrite = rewrite
        self.tables = {}
        self.columns = {}
        self.candidate_order = None
        self.numbers = {}
        self.values = []
        self.current = None
        self.reducer = None
        self.resolved = {}
        self.lane_ids = {}
        self.lane_indices = []

    def bind(self, state, reduce_row):
        if self.current is not state or self.reducer is not reduce_row:
            self.current = state
            self.reducer = reduce_row
            lanes, coverage = state
            self.old = {row[0]: row for row in lanes}
            self.base = (tuple(row[:6] for row in lanes), coverage)
            self.resolved.clear()
            self.table = self.tables.get(self.base)
            # <= 512 KiB of dense cells. When full, compute normally.
            if self.table is None and len(self.tables) < min(1024, 131072 // self.width):
                self.table = self.tables[self.base] = array('I', [0]) * self.width

    def prepared(self, state, candidates, reduce_row, key_of):
        """Reuse only a complete neutral row in the original candidate order.

        The first walk still computes the hard conditions in order. A zero
        means unseen or uncacheable, 1 is a proven hard rejection. Empty
        and repeated columns must never turn into missing proposal paths.
        """
        if type(candidates) is not tuple or len(candidates) != self.width:
            return None
        if candidates is not self.candidate_order:
            if len(self.columns) != self.width or tuple(self.columns) != candidates:
                return None
            # A tuple of immutable choices is fixed for this layer. Once all
            # slots are bound, move() can no longer add or reorder columns.
            self.candidate_order = candidates
        self.bind(state, reduce_row)
        if self.table is None or 0 in self.table or self.lane_indices is None:
            return None
        # Intern the unchanged row fields once per template, avoiding
        # repeated hashing of the same release fractions in every chord.
        while len(self.lane_indices) < len(self.values):
            rows, _ = self.values[len(self.lane_indices)]
            if len(rows) > 16 or len(self.lane_ids) + len(rows) > 1024:
                self.lane_indices = None
                self.lane_ids.clear()
                return None
            self.lane_indices.append(tuple(self.lane_ids.setdefault(row, len(self.lane_ids))
                                           for row in rows))
        return self._edges(key_of.lane)

    def _resolve(self, row):
        old = self.old.get(row[0])
        updated, delta = self.rewrite(old, row) if old is not None else (row, 0)
        return (self.reducer(self.layer, updated) if self.reducer else updated), delta

    def _edges(self, lane_key):
        return _ResolvedAttackRow(self, lane_key)

    def move(self, state, choice, reduce_row):
        self.bind(state, reduce_row)
        table = self.table
        slot = self.columns.get(choice)
        if slot is None and len(self.columns) < self.width:
            slot = self.columns[choice] = len(self.columns)
        code = table[slot] if table is not None and slot is not None else 0
        if code == 1:
            return None
        if code:
            rows, coverage = self.values[(code >> 16) - 1]
            cost = code & 65535
        else:
            value = self.advance(self.base, choice, self.layer)
            if value is None:
                if table is not None and slot is not None:
                    table[slot] = 1
                return None
            (lanes, coverage), cost = value
            # Existing lanes have their history replaced by rewrite. A
            # newly entering lane must keep its original initial history.
            rows = tuple(row[:6] if row[0] in self.old else row for row in lanes)
            if table is not None and slot is not None and type(cost) is int and 0 <= cost <= 65535:
                key = rows, coverage
                number = self.numbers.get(key)
                if number is None and len(self.values) < 1024:
                    self.values.append(key)
                    number = self.numbers[key] = len(self.values)
                if number is not None:
                    table[slot] = (number << 16) | cost

        # One lane usually has only 4-7 possible pitches, even when
        # hundreds of joint chords share this predecessor.
        result = []
        for row in rows:
            item = self.resolved.get(row)
            if item is None:
                item = self._resolve(row)
                if len(self.resolved) < 1024:
                    self.resolved[row] = item
            updated, delta = item
            result.append(updated)
            cost += delta
        return (tuple(result), coverage), cost


def factor_timed_attacks(advance, groups, times, roles, future):
    """Factor a non-strict piano attack without folding graph states.

    At a given onset the original cost, coverage, ceiling, spelling,
    resolution and attack-history checks read the attacked lanes and
    incoming coverage. Untouched rows matter in two more places. Every
    carried release must participate in bass order, and even idle histories
    must be canonicalized in the next domain. Restore both before returning
    a literal successor. Never reuse this closure across owners or layers.
    """
    affected = [frozenset(voice + ':' + lane for voice, domain in group
                          for choice in domain for lane, _, _ in choice.leaves)
                for group in groups]
    if len(roles) > 12:
        return advance
    layer = current = None
    tables = {}
    retained = 0

    def limits(rows, time):
        low = high = None
        for row in rows:
            if row[4] <= time:
                continue
            role = roles[row[0]]
            if role == 'bass':
                low = row[1] if low is None else max(low, row[1])
            elif role == 'accompaniment':
                high = row[1] if high is None else min(high, row[1])
        return low, high

    def step(state, choice, index):
        nonlocal layer, current, retained, canon, table, reduced, idle, lo, hi
        if index != layer:
            layer, current = index, None
            tables.clear()
            retained = 0
            canon = layer_history_canonicalizer(future[index])
        if current is not state:
            current = state
            rows, coverage = state
            live = affected[index]
            idle = canon(tuple(row for row in rows if row[0] not in live))
            if idle:
                reduced = tuple(row for row in rows if row[0] in live), coverage
                lo, hi = limits(idle, times[index])
                table = tables.get(reduced)
                if table is None:
                    table = {}
                    if len(tables) < 2048:
                        tables[reduced] = table
        if not idle:
            return advance(state, choice, index)
        if choice in table:
            value = table[choice]
        else:
            edge = advance(reduced, choice, index)
            if edge is None:
                value = None
            else:
                (attacks, covered), cost = edge
                value = (attacks, covered, cost, *limits(attacks, times[index]))
            if retained < 8192:
                table[choice] = value
                retained += 1
        if value is None:
            return None
        attacks, covered, cost, a, b = value
        if ((lo is not None and hi is not None and lo >= hi)
                or (lo is not None and b is not None and lo >= b)
                or (a is not None and hi is not None and a >= hi)):
            return None
        return (tuple(sorted(attacks + idle)), covered), cost

    canon = table = reduced = idle = lo = hi = None
    step.timed_proposal = lambda: _timed_proposal(step)
    return step


def _timed_proposal(literal):
    """Lower bound for a timed chord graph with a crowded frontier.

    Only the ABA term of history_edge reads the penultimate pitch. Resetting
    that field and its nonnegative cycle count cannot raise any future charge.
    Keep the run length, elapsed duration and *all* pitch, coverage, spelling
    and release fields, including idle lanes. This is a proposal only. The
    sampler replays and charges the unmodified path before it can be accepted.
    """
    from functools import lru_cache

    @lru_cache(maxsize=4096)
    def without_echo(row):
        if len(row) == 6:
            return row
        older, run, cycle, elapsed = row[6]
        if older is None and cycle == 0:
            return row
        return (*row[:6], (None, run, 0, elapsed))

    def move(state, candidate, index):
        edge = literal(state, candidate, index)
        if edge is None:
            return None
        (lanes, coverage), cost = edge
        return ((tuple(map(without_echo, lanes)), coverage), cost)
    return move


def factor_repetition_memory(advance, groups, future, *, suffix_only=False):
    """Factor a fixed-lane graph without merging paths or their masses.

    A layer's legal keys, release, motion, chord and coverage costs can be
    computed on the six musical fields of every lane. Only history_edge
    reads the seventh field. Replace its neutral contribution separately
    for each lane and restore the exact successor used by the sampler.
    Each caller supplies its own advance and independently built domains.

    A strict-register graph can also contain multi-leaf chord attacks.
    Only support and bass rows carry repetition memory in this graph.
    In suffix-only mode keep the literal evaluator (including every chord
    lane) and expose just the equivalence of future repetition charges.
    """
    from functools import lru_cache
    layers, widths = [], []
    for group in groups:
        attacks, width = {}, {}
        for voice, role, duration, context, domain in group:
            if suffix_only and role not in ('support', 'bass'):
                continue
            if role not in ('support','bass') or not domain or not domain[0].leaves:
                return advance
            lane = domain[0].leaves[0][0]
            identity = voice + ':' + lane
            if (identity in attacks or any(len(c.leaves)!=1 or c.leaves[0][0]!=lane for c in domain)):
                return advance
            attacks[identity] = (duration,*context)
            width[identity] = len(domain)
        layers.append(attacks)
        widths.append(width)
    if not layers:
        return advance
    if suffix_only:
        if any(layers):
            advance.role_suffix_keys = lambda laws: _suffix_keys(layers, laws)
        return advance

    def bind(index):
        attacks = layers[index]
        canonicalize = layer_history_canonicalizer(future[index])
        @lru_cache(maxsize=4096)
        def rewrite(old, row):
            if row[0] not in attacks:
                return canonicalize((old,))[0], 0
            duration, role, held = attacks[row[0]]
            new = row[1:4]
            memory, cost = history_edge(old, new, duration, role, held=held)
            _, neutral = history_edge(old[:6], new, duration, role, held=held)
            return canonicalize((row[:6]+(memory,),))[0], cost-neutral
        return rewrite

    index = current = joint = None
    tables = {}
    def step(state, choice, layer, reduce_row=None):
        nonlocal index, current, rewrite, base, old, table, retained, joint
        if index != layer:
            index = layer
            current = None
            tables.clear()
            retained = 0
            rewrite = bind(layer)
            width = prod(widths[layer].values())
            joint = _JointAttacks(width, advance, layer, rewrite) if 32 <= width <= 1024 else None
        if joint is not None:
            return joint.move(state, choice, reduce_row)
        if current is not state:
            current = state
            lanes, coverage = state
            old = {row[0]:row for row in lanes}
            base = (tuple(row[:6] for row in lanes), coverage)
            table = tables.get(base)
            if table is None:
                table = {}
                if len(tables) < 1024:
                    tables[base] = table
        if choice in table:
            value = table[choice]
        else:
            value = advance(base, choice, layer)
            if retained < 4096:
                table[choice] = value
                retained += 1
        if value is None:
            return None
        (lanes, coverage), cost = value
        result = []
        for row in lanes:
            previous = old.get(row[0])
            if previous is not None:
                row, delta = rewrite(previous, row)
                cost += delta
            result.append(reduce_row(layer, row) if reduce_row else row)
        return (tuple(result), coverage), cost
    rewrite = base = old = table = None
    retained = 0
    def prepared(state, candidates, layer, reduce_row, key_of):
        if layer != index or joint is None:
            return None
        return joint.prepared(state, candidates, reduce_row, key_of)
    step.prepared = prepared
    step.free_suffix_keys = lambda laws: _suffix_keys(layers, laws)
    step.domain_suffix_keys = lambda laws: _suffix_keys(layers, laws, future=future)
    step.repetition_proposal = lambda: _repetition_proposal(step, layers, widths)
    return step


def _repetition_proposal(literal, attacks, widths):
    """A lower envelope of the fixed-lane repetition cost, never a pitch filter.

    The next step still sees every current note and harmonic obligation. Keep
    three attacks' worth of duration, a first alternation and moves up to
    a perfect fifth in either direction. Longer run lengths,
    jumps back to older pitches and repeated AB cycles are charged at draw
    time. All three penalties are monotone on each lane. Ties leave time
    and memory unchanged. This proposal alone is not the target distribution.
    """
    from functools import lru_cache

    # A sixteenth after a long repeated pitch does not erase that pitch's
    # duration. Bound by the actual three most recent attacks on this lane.
    # This adds no per-path dimension. Neither ties nor rests advance it.
    previous = {}
    spans = []
    for group in attacks:
        span = {}
        for lane, (duration, _, held) in group.items():
            if not held:
                prior = previous.get(lane, ())
                span[lane] = duration + sum(prior)
                previous[lane] = (duration, *prior[:1])
        spans.append(span)

    # Only the proposal may lose the non-negative ABA surcharge. Literal
    # path re-evaluation below the sampler still charges *every* alternation.
    # Pick the same lanes for the whole layer, before the first transition.
    from .path_sampling import MAX_MASS_OPERATIONS
    # In staggered orchestration the old attack of one lane stays live
    # when the others take over. One-step work misses the Cartesian fan
    # across the handoff. Budget the proposal *before* retaining those
    # histories, leaving every state and cost in the literal evaluator.
    fan = [prod(right.values()) if len(left.keys() | right.keys()) >= 4
           and len(left) >= 3 and len(right) >= 3 else 0
           for left, right in zip(widths, widths[1:])] + [0]
    crowded = {}
    def reserve_frontier(j, states, options, capacity):
        work = states * options
        if work < 4 * capacity and work * fan[j] < MAX_MASS_OPERATIONS:
            return
        broad = sorted((lane for lane, width in widths[j].items()
                        if width > 2 and not attacks[j][lane][2]),
                       key=lambda lane: (-widths[j][lane], lane))
        if len(broad) >= 2:
            crowded[j] = frozenset(broad[:2])

    @lru_cache(maxsize=4096)
    def reduce_row(j, row):
        attack = attacks[j].get(row[0])
        # In a narrow register the same key can be compulsory for much
        # of the phrase. Retaining the full incoming memory here avoids a
        # rejection penalty for every such attack across the whole piece.
        if not attack or attack[2] or len(row) == 6 or widths[j][row[0]] <= 2:
            return row
        older, run, cycle, elapsed = row[6]
        if older is not None and (abs(row[1] - older[0]) > 7
                                  or row[0] in crowded.get(j, ())):
            older = None
            cycle = 0
        return row[:6] + ((older, min(run, 3), min(cycle, 1), min(elapsed, spans[j][row[0]])),)

    def step(state, choice, j):
        return literal(state, choice, j, reduce_row)
    step.reserve_frontier = reserve_frontier
    step.exact_lane_keys = _lane_keys
    step.prepared_proposal_row = lambda state, candidates, j, key_of: (
        literal.prepared(state, candidates, j, reduce_row, key_of))
    return step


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
