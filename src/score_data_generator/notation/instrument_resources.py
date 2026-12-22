"""Pure pre-event instrument resources for the common material planner.

Registry identity, declared range and resource capacity are separate from a
phrase's musical role. This module neither produces events nor renders them.
"""
from score_data_generator.contracts.instrument_resources import InstrumentResource

from .instrument_registry import INSTRUMENTS, PRESETS, MAX_ENSEMBLE_PARTS, valid_role
from .capability_routing import instrument_capabilities, DEFAULT_PARTS, MIXED_PARTS
from .capability_types import CapabilityRoute
from .rule_sampling import choose

POLICY = 'shared-instrument-resources-v1'
ALGORITHM = 'capability-contextual-owned-plan'
ROUTE_POLICY = 'role-capability-ensemble-v1'


def selected(selection):
    return isinstance(selection, dict) and selection.get('shared_resources') == POLICY


def group(instrument):
    row = INSTRUMENTS[instrument]
    if instrument == 'piano': return 'keyboard'
    if instrument in ('guitar', 'electric_bass'): return 'fretted'
    if instrument == 'marimba': return 'struck_pitched'
    if row[3] is None: return 'unpitched'
    if row[2] == 'strings': return 'bowed'
    if row[2] in ('woodwind', 'brass'): return 'wind'
    return 'vocal'


def eligible(instrument, role, requirement):
    if not valid_role(instrument, role): return False
    family = group(instrument)
    groups = {'pitched': ('wind', 'bowed', 'struck_pitched', 'vocal'),
        'wind': ('wind',), 'bowed': ('bowed',), 'vocal': ('vocal',),
        'struck_pitched': ('struck_pitched',), 'unpitched': ('unpitched',),
        'fretted': ('fretted',), 'keyboard': ('keyboard',)}
    return family in groups.get(requirement, ()) and (family != 'unpitched' or instrument == 'snare')


def tonal_surface_capable(instruments):
    """Monodic episodes may step only where their pitch resource accepts a new attack."""
    return any(group(name) in ('wind', 'bowed', 'vocal', 'keyboard', 'struck_pitched')
        for name in instruments) and not any(group(name) == 'fretted' for name in instruments)


def dialogue_capable(route, polyphony):
    independent = sum(p.pitch_kind == 'pitched' for p in route.parts)
    return (independent >= 2 or any(p.instrument_id == 'piano' for p in route.parts)
        or polyphony and route.logical_family in ('fretted_guitar', 'pitched_marimba'))


def assign_lower_bowed_role(route, seed):
    """Arrange an already drawn, unlocked string roster for functional order.

    A bass root can visit all twelve pitch classes. If even the first octave
    of the bass reaches the top of an inner part, it leaves no reliable space
    for guide tones. Exchange seats with a lower support, never redraw players.
    """
    from .instrument_profiles import resource_bounds
    players = list(route.parts)
    bounds = [resource_bounds(p.instrument_id, instrumental=True)[2:] for p in players]
    bass = next(j for j,p in enumerate(players) if p.role == 'bass')
    inner = [j for j,p in enumerate(players) if p.role == 'support']
    if not any(bounds[bass][0] + 12 >= bounds[j][1] for j in inner):
        return route
    lower = min([bass, *inner], key=lambda j: bounds[j][0])
    if lower == bass:
        return route
    ids = [p.instrument_id for p in players]
    ids[bass], ids[lower] = ids[lower], ids[bass]
    return resolve_route(route.logical_family, seed=seed, parts=[
        dict(part_id=p.part_id, instrument_id=name, role=p.role)
        for p, name in zip(players, ids, strict=True)])


def resolve_route(logical, *, seed, parts=None, ensemble=None, preset=None, allowed_instruments=None):
    """Select only unspecified slots. Explicit legacy presets remain exact."""
    from .capability_routing import resolve, policy_for
    from .score_formats import FIXED_SCORES
    if logical in FIXED_SCORES:
        if preset is not None and parts is not None:
            raise ValueError('SHARED_ENSEMBLE_DUAL_AUTHORITY')
        if ensemble is not None or preset not in (None, logical):
            raise ValueError('FIXED_SCORE_TOPOLOGY')
        instruments, _ = FIXED_SCORES[logical]
        rows = tuple(instrument_capabilities(name,
            'vocal_melody' if group(name) == 'vocal' else 'broken_chord' if name == 'piano' else 'melody',
            f'part_{i}') for i, name in enumerate(instruments, 1))
        if parts is not None and parts != [dict(part_id=p.part_id, instrument_id=p.instrument_id, role=p.role) for p in rows]:
            raise ValueError('FIXED_SCORE_PART_MEMBERSHIP')
        return CapabilityRoute(ROUTE_POLICY, logical, logical, rows, tuple(p.role for p in rows),
            ('D1', 'D2', 'D3', 'D4', 'D5'), tuple(range(8, 33)), ((4, 4), (6, 8)), ('full_score',))
    if preset is not None:
        if parts is not None or ensemble is not None:
            raise ValueError('SHARED_ENSEMBLE_DUAL_AUTHORITY')
        if preset == logical and logical in (*DEFAULT_PARTS, *MIXED_PARTS):
            return resolve(dict(policy_id=policy_for(logical), logical_family=logical))
        if logical != 'mixed_ensemble' or preset not in PRESETS:
            raise ValueError('SHARED_ENSEMBLE_PRESET')
        from .instrumentation import normalize_declaration
        from .instrument_profiles import RESOURCE_PROFILE
        declaration = normalize_declaration(dict(policy_id='declarative-instruments-v1', preset=preset,
            range_profile=RESOURCE_PROFILE))
        parts = [{k: p[k] for k in ('part_id','instrument_id','role')} for p in declaration['parts']]
    slots = None
    if ensemble is not None:
        if (logical != 'mixed_ensemble' or type(ensemble) is not dict
                or set(ensemble) != {'slots'} or type(ensemble['slots']) is not list
                or not 2 <= len(ensemble['slots']) <= MAX_ENSEMBLE_PARTS or parts is not None):
            raise ValueError('SHARED_ENSEMBLE_SELECTION')
        slots = ensemble['slots']
        for slot in slots:
            if (type(slot) is not dict or set(slot) - {'part_id', 'role', 'group', 'instrument_id'}
                    or not {'role', 'group'} <= set(slot)
                    or 'part_id' in slot and type(slot['part_id']) is not str):
                raise ValueError('SHARED_ENSEMBLE_SLOT')
    elif logical == 'wind_string_trio':
        slots = [dict(role='melody', group='wind'), dict(role='support', group='wind'), dict(role='bass', group='bowed')]
    elif logical == 'string_quartet':
        slots = [dict(role=r, group='bowed') for r in ('melody','support','support','bass')]
    elif logical == 'mixed_ensemble' and parts is not None:
        # Explicit topology owns its count and roles. Do not compare it with
        # an unrelated random slot draw or silently reorder its identities.
        if (type(parts) is not list or not 2 <= len(parts) <= MAX_ENSEMBLE_PARTS
                or any(type(p) is not dict or set(p) != {'part_id','instrument_id','role'}
                    or p['instrument_id'] not in INSTRUMENTS for p in parts)):
            raise ValueError('SHARED_ENSEMBLE_PARTS')
        slots = [dict(role=p['role'], group=group(p['instrument_id'])) for p in parts]
    elif logical == 'mixed_ensemble':
        count = choose([ROUTE_POLICY, seed, 'part_count'], (3,4,5,6))
        indices = tuple(range(count))
        melody = choose([ROUTE_POLICY, seed, 'melody_slot'], indices)
        bass = choose([ROUTE_POLICY, seed, 'bass_slot'], tuple(i for i in indices if i != melody))
        slots = [dict(role='melody' if i == melody else 'bass' if i == bass else 'support',
            group=choose([ROUTE_POLICY, seed, 'group', i], ('wind', 'bowed', 'struck_pitched', 'vocal')))
            for i in indices]
    elif logical == 'wordless_vocal':
        slots = [dict(role='melody', group='vocal')]
    if slots is None:
        return resolve(dict(policy_id=policy_for(logical), logical_family=logical,
            **({'parts': parts} if parts is not None else {})))
    if parts is not None:
        if type(parts) is not list or len(parts) != len(slots):
            raise ValueError('SHARED_ENSEMBLE_PARTS')
        declared = parts
    else:
        declared = []
        for i, slot in enumerate(slots):
            domain = tuple(n for n in INSTRUMENTS if eligible(n, slot['role'], slot['group']))
            if allowed_instruments is not None:
                domain = tuple(n for n in domain if n in allowed_instruments)
            if logical in ('wind_string_trio', 'string_quartet'):
                # These named chamber arrangements retain their own choice
                # vocabulary when the independent mixed roster gains players.
                from .instrumental_views import INSTRUMENT_IDS
                domain = tuple(n for n in domain if n in INSTRUMENT_IDS)
            if not domain: raise ValueError('SHARED_ENSEMBLE_EMPTY_CAPABILITY')
            identity = slot.get('part_id', f'part_{i+1:03}')
            name = slot['instrument_id'] if 'instrument_id' in slot else choose(
                [ROUTE_POLICY, seed, 'instrument', identity if 'part_id' in slot else i], domain)
            if name not in domain: raise ValueError('SHARED_ENSEMBLE_EXPLICIT_CAPABILITY')
            declared.append(dict(part_id=identity, instrument_id=name, role=slot['role']))
    rows = []
    for row, slot in zip(declared, slots, strict=True):
        if (type(row) is not dict or set(row) != {'part_id','instrument_id','role'}
                or row['role'] != slot['role'] or row['instrument_id'] not in INSTRUMENTS
                or not eligible(row['instrument_id'], row['role'], slot['group'])):
            raise ValueError('SHARED_ENSEMBLE_PART_CAPABILITY')
        rows.append(instrument_capabilities(row['instrument_id'], row['role'], row['part_id']))
    if len({r.part_id for r in rows}) != len(rows): raise ValueError('CAPABILITY_ROUTE_DUPLICATE_PART')
    if not any(r.pitch_kind == 'pitched' for r in rows): raise ValueError('SHARED_ENSEMBLE_PITCHED_REQUIRED')
    return CapabilityRoute(ROUTE_POLICY, logical, 'ensemble_score_bounded', tuple(rows),
        tuple(r.role for r in rows), ('D1','D2','D3','D4','D5'), tuple(range(8,33)),
        ((4,4),(6,8)), ('full_score','original_parts') if len(rows)>1 else ('full_score',))


def validate_parts(rows):
    """Bound the actual supported resources, not instrument-name tuples."""
    if not 1 <= len(rows) <= MAX_ENSEMBLE_PARTS: raise ValueError('SHARED_RESOURCE_PART_BOUND')
    for row in rows:
        name = row['instrument_id']
        if name not in INSTRUMENTS or not valid_role(name, row['role']):
            raise ValueError('SHARED_RESOURCE_INSTRUMENT_ROLE')
        if group(name) == 'unpitched' and name != 'snare':
            raise ValueError('SHARED_RESOURCE_TYPED_HIT_OWNER')
        if row['voice_count'] != 1 and (name not in ('guitar','marimba') or row['voice_count'] != 2):
            raise ValueError('SHARED_RESOURCE_VOICE_CAPACITY')
        expected = 'unpitched' if group(name) == 'unpitched' else 'standard'
        if row['staff_type'] != expected or row['line_count'] != (1 if expected == 'unpitched' else 5):
            raise ValueError('SHARED_RESOURCE_STAFF_KIND')


def plan_resources(voices, parts, ensemble_context=None):
    result = []
    for part in parts:
        family = group(part.instrument_id)
        local = tuple(v.voice_id for v in voices if v.part_id == part.part_id)
        limit = 1 if family in ('wind','vocal','bowed','unpitched') else 3 if family in ('fretted','struck_pitched') else 8
        if ensemble_context is not None:
            from .ensemble_context import player_for
            player = player_for(ensemble_context, part.part_id)
            if player['kind'] == 'section': limit = len(player['subgroups'])
        if len(local) > limit: raise ValueError('SHARED_RESOURCE_VOICE_CAPACITY')
        r = part.declared_range
        caps = instrument_capabilities(part.instrument_id,
            next(v.role for v in voices if v.part_id == part.part_id), part.part_id).capabilities
        result.append(InstrumentResource(part.part_id, part.instrument_id, family,
            {'wind':'breath_sustain','vocal':'breath_sustain','bowed':'bow_sustain',
             'fretted':'string_decay','struck_pitched':'struck_decay','keyboard':'key_decay','unpitched':'struck_decay'}[family],
            local, limit, (r.sounding_min,r.sounding_max) if r else None,
            (r.written_min,r.written_max) if r else None,
            part.transposition_semitones, part.transposition_diatonic, tuple(caps)))
    return tuple(result)


def role_domains(voices, parts, domains=None):
    """Joint resource domains before notes, derived from the declared profile.

    Guitar roles share the actual setup domain. Exact joint string occupancy is
    solved after pitch intent and before event materialization, including tied
    leaves across windows. Marimba uses declared-key overlap, no hands.
    """
    result = dict(domains or {})
    for part in parts:
        local = [v for v in voices if v.part_id == part.part_id]
        if len(local) != 2 or part.instrument_id not in ('guitar','marimba'): continue
        r = part.declared_range
        for voice in local:
            domain = tuple(result.get(voice.voice_id, range(r.sounding_min,r.sounding_max+1)))
            if part.instrument_id == 'guitar':
                # The TAB setup owner supplies the exact capo/fret domain.
                # Do not silently substitute standard tuning or a fret limit.
                if voice.voice_id not in result:
                    raise ValueError('SHARED_RESOURCE_STRING_PLAN_REQUIRED')
            else:
                pivot = (r.sounding_min+r.sounding_max)//2
                domain = tuple(n for n in domain if (n <= pivot if voice.role=='bass' else n > pivot))
            if len(domain) < 8: raise ValueError('SHARED_RESOURCE_REGISTER_CAPACITY')
            result[voice.voice_id] = domain
    return result


def string_role_domains(tab, instrumentation, voices):
    """Admit every actual setup pitch; a musical role does not own strings."""
    from .composition_strategy import _tab_pitch_domains
    admitted = _tab_pitch_domains(tab, instrumentation)
    result = {}
    for setup in tab['parts']:
        local = [v for v in voices if v.part_id == setup['part_id']]
        for voice in local:
            domain = admitted[voice.part_id]
            result[voice.voice_id] = domain
    return result


def choose_fretted_shapes(decisions, alternatives, strategy, setups):
    """Complete chord shapes against every simultaneous and tied carrier in the part."""
    from .composition_strategy import metric_for_plan
    from .ensemble_context import continuation_owner
    from .string_positions import choose_shapes
    metric = metric_for_plan(strategy, strategy.sections[-1].end_measure)
    rules = {(r.voice_id, r.measure_index): (r.mode, r.source_voice_id)
             for r in strategy.ensemble_rules or ()}
    result = list(decisions)
    for setup in setups:
        voices = {v.voice_id for v in strategy.topology.voices if v.part_id == setup['part_id']}
        if len(voices)<2 and not any(decisions[i][0] in voices and domain for i,domain in alternatives.items()):
            continue
        frozen_boundaries = {(b.voice_id,b.measure_index) for b in strategy.boundaries or ()
                             if b.kind == 'prepared_seventh_resolution'}
        prior = {}
        slots = []
        for i, (voice, bar, onset, duration, rest, pitches) in enumerate(decisions):
            if voice not in voices:
                continue
            start = metric[bar-1].absolute_start + onset
            prev = prior.get(voice)
            tied = False
            if not rest and prev is not None and prev[1] == start:
                owner = continuation_owner(rules, voice, prev[0], bar)
                tied = any(w.voice_id == owner and w.start_measure <= prev[0] <= bar <= w.end_measure
                           and w.activity == 'sustain' for w in strategy.windows)
                tied |= (voice, bar) in frozen_boundaries and onset == 0
            prior[voice] = None if rest else (bar,start+duration)
            if not rest:
                slots.append((i,voice,start,start+duration,(pitches,*alternatives.get(i,())),tied))
        choices = choose_shapes(slots,setup)
        for index,pitches in choices.items():
            result[index] = (*result[index][:5],pitches)
    return result


def validate_planned_strings(decisions, strategy, tab, voices):
    """Solve all selected voices together before creating note/event IDs.

    Pitch/rhythm/material decisions are fixed inputs. A resource failure is
    reported as such, never repaired by dropping a leaf or changing its pitch.
    The same common matcher is used by the actual TAB assignment owner; the
    portable reader separately checks actual intervals and string assignments.
    """
    from .composition_strategy import metric_for_plan
    from .string_positions import solve_intervals
    from .ensemble_context import continuation_owner
    rules={(r.voice_id,r.measure_index):(r.mode,r.source_voice_id) for r in strategy.ensemble_rules or ()}
    metric = metric_for_plan(strategy, strategy.sections[-1].end_measure)
    for setup in tab['parts']:
        owners = {v.voice_id for v in voices if v.part_id == setup['part_id']}
        leaves = []; ties = {}; previous = {}
        for ordinal, (voice, bar, onset, duration, rest, pitches) in enumerate(decisions):
            if voice not in owners:
                continue
            start = metric[bar-1].absolute_start + onset
            current = {}
            for index, pitch in enumerate(pitches or ()):
                key = f'{ordinal:05d}_{index}'
                leaves.append((key, start, start + duration, pitch))
                prior = previous.get(voice)
                if prior is not None:
                    old_bar, old_end, old_notes = prior
                    owner=continuation_owner(rules,voice,old_bar,bar)
                    window = next((w for w in strategy.windows if w.voice_id == owner
                        and w.start_measure <= old_bar <= w.end_measure),None)
                    if (window is not None and window.activity == 'sustain' and bar <= window.end_measure
                            and old_end == start and pitch in old_notes):
                        ties[key] = old_notes[pitch]
                current[pitch] = key
            previous[voice] = (bar, start + duration, current)
        solve_intervals(leaves, setup, ties)
