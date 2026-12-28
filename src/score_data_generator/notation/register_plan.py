"""Explicit written-register domains, shared by planning and portable readers.

These are project profiles, not assertions about every instrument or performer.
The existing core table is the sole numeric range authority. Regions are musical
phrase domains; no page, font, render identifier or random process state enters.
"""
from copy import deepcopy
from hashlib import sha256
from .instrument_profiles import INSTRUMENT_RANGES
from .instrument_profiles import RESOURCE_PROFILE, resource_bounds, selected_resource_profile

POLICY = 'role-aware-register-plan-v1'
PROFILE = 'existing-core-bounded-v1'
CAPABILITY_PROFILE = 'declared-instrument-capabilities-v1'
INSTRUMENTATION = 'declarative-instruments-register-v3'
INSTRUMENTS = frozenset(('piano', 'flute', 'oboe', 'clarinet_bb', 'cello'))
OBLIGATION_ALGORITHM = 'hard-obligation-register-plan-v1'


def require(ok, reason):
    if not ok:
        raise ValueError('REGISTER_PLAN_' + reason)


def bounds(instrument, profile=PROFILE):
    if profile == RESOURCE_PROFILE:
        result = resource_bounds(instrument, instrumental=True)
        require(result is not None, 'PITCHED_INSTRUMENT')
        return result
    if profile == CAPABILITY_PROFILE:
        from .instrument_registry import INSTRUMENTS as registry
        require(instrument in registry and registry[instrument][3] is not None, 'PITCHED_INSTRUMENT')
        row = registry[instrument]
        lo, hi = row[3]; offset = row[4] + 12 * row[6]
        return lo, hi, lo + offset, hi + offset
    require(instrument in INSTRUMENTS, 'INSTRUMENT')
    return INSTRUMENT_RANGES[instrument]


def normalize_policy(value):
    require(type(value) is dict and set(value) ==
        {'policy_id', 'range_profile', 'register_seed', 'voices'}, 'FIELDS')
    require(value['policy_id'] == POLICY and value['range_profile'] in (PROFILE, CAPABILITY_PROFILE, RESOURCE_PROFILE)
        and type(value['register_seed']) is int and 0 <= value['register_seed'] <= 65535, 'POLICY')
    rows = value['voices']
    require(type(rows) is list and 1 <= len(rows) <= 8, 'VOICE_COUNT')
    ids = set()
    for row in rows:
        require(type(row) is dict and set(row) == {'part_id', 'voice_id', 'written_range', 'regions'}, 'VOICE_FIELDS')
        require(all(type(row[k]) is str and row[k] for k in ('part_id', 'voice_id'))
            and row['voice_id'] not in ids, 'VOICE_ID')
        ids.add(row['voice_id'])
        pair = row['written_range']
        require(type(pair) is list and len(pair) == 2 and all(type(n) is int for n in pair)
            and 0 <= pair[0] <= pair[1] <= 127, 'WRITTEN_RANGE')
        regions = row['regions']
        require(type(regions) is list and 1 <= len(regions) <= 64, 'REGION_COUNT')
        end = 0
        for region in regions:
            require(type(region) is dict and set(region) == {'start_measure', 'end_measure', 'band', 'width'}, 'REGION_FIELDS')
            start, finish, width = (region[k] for k in ('start_measure', 'end_measure', 'width'))
            require(all(type(n) is int for n in (start, finish, width)) and start == end + 1
                and start <= finish <= 128 and width in (12, 18, 24)
                and region['band'] in ('lower', 'middle', 'upper'), 'REGION')
            end = finish
    return deepcopy(value)


def check_context(family, intent):
    policy = normalize_policy(intent['register_plan'])
    require(family in ('piano_grand_staff', 'ensemble_score_bounded')
        and intent.get('composition', {}).get('policy_id') == 'composable-music-v1'
        and 4 <= intent['measure_count'] <= 128 and 'grammar' in intent
        and intent.get('register_profile') == 'normal', 'CONTEXT')
    require(not set(intent) & {'piano_layout', 'rhythm_slash', 'ensemble_interaction'}, 'INCOMPATIBLE_OWNER')
    if family == 'ensemble_score_bounded':
        if policy['range_profile'] == RESOURCE_PROFILE:
            from .rule_music import instrumental_route
            require(selected_resource_profile(intent.get('instrumentation', {}))
                and instrumental_route(intent, family) is not None, 'RESOURCE_DECLARATION')
        elif policy['range_profile'] == CAPABILITY_PROFILE:
            from .rule_music import instrumental_route
            from .guitar_realization import selected as event_guitar_selected
            chart = intent.get('tablature', {}).get('harmony_chart')
            if event_guitar_selected(chart):
                from .instrumental_views import instrumentation
                instrumentation(intent.get('instrumentation'),
                    rule_selection=intent.get('score_variation'), guitar_chart=chart)
            else:
                require(instrumental_route(intent, family) is not None
                    and intent.get('instrumentation', {}).get('policy_id') == 'declarative-instruments-v1', 'CAPABILITY_DECLARATION')
        else:
            require(intent.get('instrumentation', {}).get('policy_id') == INSTRUMENTATION, 'DECLARATION_REQUIRED')
    else:
        require(policy['range_profile'] == PROFILE, 'CAPABILITY_INSTRUMENTAL_CONTEXT')
    require(all(r['regions'][-1]['end_measure'] == intent['measure_count'] for r in policy['voices']), 'PARTITION')


def fixed_obligations(harmony_policy, harmonies, voices, parts):
    """Reconstruct fixed bass pitches from original timed declarations.

    Inputs are plain source mappings, usable before Event allocation and by a
    portable reader. An explicitly unresolved octave contributes no fixed-pitch
    lock; it does not remove a lock from any other interval. Actual root/key and
    harmonic-time validity remain the existing harmony owner's responsibility.
    This helper does not admit previously unsupported bass ties.
    """
    from .harmony_timeline import normalize
    from .structured_harmony import recipe_tones
    from .voicing import pitch

    declared = normalize(harmony_policy)
    require(type(harmonies) in (list, tuple) and len(harmonies) == len(declared['events']),
        'OBLIGATION_HARMONY_MEMBERSHIP')
    part_map = {p['part_id']: p for p in parts}
    locks = []
    for row, harmony in zip(declared['events'], harmonies, strict=True):
        require(type(harmony) is dict and type(harmony.get('anchor')) is dict
            and harmony['anchor'].get('measure_index') == row['measure_index'],
            'OBLIGATION_HARMONY_BINDING')
        bass = row['bass']
        if bass is None or 'octave' not in bass:
            continue
        step, alter = harmony.get('root_step'), harmony.get('root_alter')
        require(type(step) is str and step in tuple('cdefgab')
            and type(alter) is int and -2 <= alter <= 2, 'OBLIGATION_ROOT')
        recipe = declared['symbols'][row['recipe_ref']]
        intervals = dict(recipe_tones(recipe, policy_id=declared['policy_id']))
        root = pitch(step, 4, alter)
        diatonic = root[1] + bass['degree'] - 1
        bass_step = 'cdefgab'[diatonic % 7]
        natural = pitch(bass_step, diatonic // 7, 0)
        bass_alter = root[0] + intervals[bass['degree']] - natural[0]
        require(-2 <= bass_alter <= 2, 'OBLIGATION_SPELLING')
        require((harmony.get('bass_step'), harmony.get('bass_alter')) ==
            ((bass_step, bass_alter) if bass['degree'] != 1 else (None, 0)),
            'OBLIGATION_BASS_BINDING')
        sounding = pitch(bass_step, bass['octave'], bass_alter)[0]
        for voice in voices:
            if voice.get('role') != 'bass':
                continue
            require(voice['part_id'] in part_map, 'OBLIGATION_PART_OWNER')
            offset = part_map[voice['part_id']]['transposition_semitones']
            require(type(offset) is int, 'OBLIGATION_TRANSPOSITION')
            locks.append({'voice_id': voice['voice_id'], 'measure_index': row['measure_index'],
                'written_midi': sounding - offset, 'harmony_ref': row['event_id']})
    return {'algorithm': OBLIGATION_ALGORITHM, 'locks': tuple(locks)}


def choose_center(centers, lo, hi, band, seed, part, lane, start):
    """One address for plan estimates and actual post-obligation selection."""
    target = centers[0] if band == 'lower' else centers[-1] if band == 'upper' else (lo + hi) // 2
    ranked = sorted(centers, key=lambda n: (abs(n - target), n))[:min(8, max(1, (len(centers) + 2) // 3))]
    token = f'{POLICY}:{seed}:{part}:{lane}:{start}'
    return ranked[int.from_bytes(sha256(token.encode()).digest()[:8], 'big') % len(ranked)]


def resolve(policy, parts, voices, phrases, measure_count, *, obligations=None, guitar_chart=None,
            joint_context=None):
    """Freeze finite domains before pitch allocation; one window per region.

    The selected window never expands a hard part/profile or user range. Seeded
    choice is confined to at most eight centers in the requested register band.
    With explicit obligations, one deterministic candidate plan is constructed
    after filtering all legal centers by fixed pitches. Actual pitch/voicing
    feasibility is still checked by the existing allocator and independent
    reader. Its optimum is conditional on this plan, not a joint optimum.
    Omission preserves the original v1 choice and wire representation exactly.
    Selected ordinary instrumental material additionally filters support centers
    by actual overlapping bass domains. For an automatic bass an impossible
    overlap also conditions the admissible centers before pitch assignment.
    Declared ranges, widths, fixed bass pitches and octaves stay fixed.
    If a shared register leaves no complementary third/seventh pair, prefer
    the nearest legal support center before any pitches have been selected.
    """
    policy = normalize_policy(policy)
    require(type(measure_count) is int and 4 <= measure_count <= 128, 'LENGTH')
    part_map = {p['part_id']: p for p in parts}
    voice_map = {v['voice_id']: v for v in voices if not (
        policy['range_profile'] in (CAPABILITY_PROFILE, RESOURCE_PROFILE)
        and part_map[v['part_id']].get('sound_kind') == 'unpitched')}
    require(set(voice_map) == {r['voice_id'] for r in policy['voices']}, 'TOPOLOGY_MEMBERSHIP')
    locks = ()
    if obligations is not None:
        require(type(obligations) is dict and set(obligations) == {'algorithm', 'locks'}
            and obligations['algorithm'] == OBLIGATION_ALGORITHM
            and type(obligations['locks']) in (list, tuple), 'OBLIGATION_CONTEXT')
        locks = obligations['locks']
        require(all(type(lock) is dict and set(lock) ==
            {'voice_id', 'measure_index', 'written_midi', 'harmony_ref'}
            and type(lock['voice_id']) is str and lock['voice_id'] in voice_map
            and voice_map[lock['voice_id']]['role'] == 'bass'
            and type(lock['measure_index']) is int and 1 <= lock['measure_index'] <= measure_count
            and type(lock['written_midi']) is int
            and type(lock['harmony_ref']) is str and lock['harmony_ref']
            for lock in locks), 'OBLIGATION_LOCK')
    chart_states=0
    joint_center_domains={}
    if guitar_chart is not None:
        from .guitar_chart import normalize, register_selected, realization_selected as rhythm_selected
        from .guitar_realization import selected as event_selected
        require(type(guitar_chart) is dict and set(guitar_chart)=={'selection','setup','harmonies'},
            'GUITAR_CONTEXT')
        selection=normalize(guitar_chart['selection'],parts=parts,measure_count=measure_count)
        require(register_selected(selection) and rhythm_selected(selection)
            and len(parts)==1 and (1<=len(voice_map)<=2 if event_selected(selection) else len(voice_map)==1)
            and (len(voice_map)==1 or sum(v['role']=='bass' for v in voice_map.values())==1)
            and guitar_chart['setup']['part_id']==parts[0]['part_id']
            and type(guitar_chart['harmonies']) in (list,tuple)
            and 1<=len(guitar_chart['harmonies'])<=128, 'GUITAR_SELECTION')
    windows = []
    rows = policy['voices']
    timed_domains = None
    support_centers, melody_centers, guides, tracks = {}, {}, {}, {}
    bass_regions = {}
    if joint_context is not None:
        from .register_feasibility import selected, topology
        require(type(joint_context) is dict and set(joint_context) == {'context', 'instrumentation',
            'selection', 'harmony_policy', 'harmonies', 'voicing', 'measures', 'grammar'}, 'JOINT_CONTEXT_FIELDS')
        require(policy['range_profile'] == RESOURCE_PROFILE and guitar_chart is None
            and selected(joint_context['instrumentation'], joint_context['voicing'],
                joint_context['grammar'], joint_context['harmony_policy']), 'JOINT_SELECTION')
        full_parts, full_voices = topology(joint_context['context'], joint_context['instrumentation'],
            policy, joint_context['measures'])
        require(len(joint_context['measures']) == measure_count and full_voices == [
            {k: v[k] for k in ('voice_id', 'part_id', 'role')} for v in voices
            if v['voice_id'] in voice_map], 'JOINT_VOICE_BINDING')
        for p in full_parts:
            require(all(part_map[p['part_id']][k] == p[k] for k in
                ('instrument_id', 'declared_range', 'transposition_semitones')), 'JOINT_PART_BINDING')
        # Bass and melody retain their existing independent seed addresses.
        # Support centers are filtered only after the exact bass windows exist.
        rows = sorted(rows, key=lambda r: voice_map[r['voice_id']]['role'] == 'support')
    for row in rows:
        voice = voice_map[row['voice_id']]
        require(voice['part_id'] == row['part_id'] and row['part_id'] in part_map, 'PART_OWNER')
        part = part_map[row['part_id']]
        if joint_context is not None and voice['role'] == 'support' and timed_domains is None:
            from .register_feasibility import _auto_tonal, support_domains
            timed_domains = support_domains(joint_context['context'], joint_context['selection'],
                joint_context['harmony_policy'], joint_context['harmonies'], joint_context['voicing'],
                parts, voices, joint_context['measures'], phrases, windows, guides=guides,
                tracks=tracks if _auto_tonal(joint_context['selection']) else None,
                bass_regions=bass_regions)
        wlo, whi, slo, shi = bounds(part['instrument_id'], policy['range_profile'])
        declared = part['declared_range']
        require(declared is not None and wlo <= declared['written_min'] <= declared['written_max'] <= whi,
            'PROFILE_BINDING')
        offset = part['transposition_semitones']
        require(declared['sounding_min'] == declared['written_min'] + offset
            and declared['sounding_max'] == declared['written_max'] + offset
            and slo <= declared['sounding_min'] <= declared['sounding_max'] <= shi, 'SOUNDING_BINDING')
        lo = max(wlo, declared['written_min'], row['written_range'][0])
        hi = min(whi, declared['written_max'], row['written_range'][1])
        require(lo <= hi, 'EMPTY_DOMAIN')
        owned = [p for p in phrases if p['voice_id'] == row['voice_id']]
        starts = {p['start_measure'] for p in owned}
        ends = {p['end_measure'] for p in owned}
        require(row['regions'][-1]['end_measure'] == measure_count, 'PARTITION')
        for region in row['regions']:
            require(region['start_measure'] in starts and region['end_measure'] in ends, 'PHRASE_BOUNDARY')
            width = region['width']
            require(hi - lo >= width, 'WINDOW_CAPACITY')
            centers = list(range(lo + width // 2, hi - width // 2 + 1))
            if obligations is not None:
                required = [lock['written_midi'] for lock in locks
                    if lock['voice_id'] == row['voice_id']
                    and region['start_measure'] <= lock['measure_index'] <= region['end_measure']]
                centers = [center for center in centers
                    if all(center - width // 2 <= value <= center + width // 2 for value in required)]
                require(centers, 'HARD_OBLIGATION_WINDOW_EMPTY')
            if guitar_chart is not None:
                # Filter the unchanged finite centers by whole chord shapes,
                # before the existing band ranking and seed choice. Explicit
                # ranges and fixed-pitch obligations have already intersected.
                if event_selected(selection):
                    context_key=(tuple(centers),width,lo,hi,offset,
                        region['start_measure'],region['end_measure'])
                    if context_key not in joint_center_domains:
                        centers,chart_states=_guitar_centers(centers,width,lo,hi,offset,
                            region,guitar_chart,chart_states)
                        joint_center_domains[context_key]=tuple(centers)
                    else:
                        centers=list(joint_center_domains[context_key])
                else:
                    centers,chart_states=_guitar_centers(centers,width,lo,hi,offset,
                        region,guitar_chart,chart_states)
            if joint_context is not None and voice['role'] == 'support':
                from .register_feasibility import filter_centers
                centers = filter_centers(centers, width, offset, region,
                    timed_domains.get(voice['voice_id'], ()))
                support_centers[len(windows)] = centers
            if joint_context is not None and voice['role'] == 'melody':
                melody_centers[len(windows)] = centers
            band = region['band']
            if joint_context is not None and voice['role'] == 'bass':
                bass_regions[len(windows)] = (centers, lo, hi, band, policy['register_seed'])
            voice_token=('guitar-part-shape' if guitar_chart is not None and event_selected(selection) else row['voice_id'])
            center = choose_center(centers, lo, hi, band, policy['register_seed'],
                                   row['part_id'], voice_token, region['start_measure'])
            windows.append({'part_id': row['part_id'], 'voice_id': row['voice_id'],
                'start_measure': region['start_measure'], 'end_measure': region['end_measure'],
                'written_min': center - width // 2, 'written_max': center + width // 2,
                'sounding_min': center - width // 2 + offset, 'sounding_max': center + width // 2 + offset,
                'center_midi': center})
    if joint_context is not None:
        from .register_feasibility import connect_registers, prefer_support_pairs
        prefer_support_pairs(windows, support_centers, guides)
        connect_registers(joint_context, windows, support_centers, melody_centers, tracks)
        order = {r['voice_id']: i for i, r in enumerate(policy['voices'])}
        windows.sort(key=lambda w: (order[w['voice_id']], w['start_measure']))
    result = {'policy': policy, 'windows': windows}
    if joint_context is not None:
        result['joint_context'] = deepcopy(joint_context['context'])
    if obligations is not None:
        # A single declared candidate is within the maximum of eight. There is
        # no search-cap retry, hidden fallback, or claim of joint optimality.
        result['candidate_selection'] = {'algorithm': OBLIGATION_ALGORITHM,
            'candidate_count': 1, 'selected_index': 0}
    return result


def _guitar_centers(centers,width,lo,hi,offset,region,context,total_states):
    from .guitar_voicing import candidates, PROCEDURAL_POLICY, PROCEDURAL_GRAPH_STATES
    selection=context['selection']
    harmonies=[h for h in context['harmonies'] if
        region['start_measure']<=h['anchor']['measure_index']<=region['end_measure']]
    require(harmonies,'GUITAR_REGION_HARMONY')
    for harmony in harmonies:
        domain=candidates(harmony,context['setup'],optional_fifth=selection['optional_fifth'],
            sounding_range=(lo+offset,hi+offset),algorithm=PROCEDURAL_POLICY)
        total_states+=len(domain)
        require(total_states<=PROCEDURAL_GRAPH_STATES,'GUITAR_DOMAIN_STATE_BUDGET_EXHAUSTED')
        if domain==(None,):continue
        spans=[(min(p for p in row.sounding_midi if p is not None)-offset,
            max(p for p in row.sounding_midi if p is not None)-offset) for row in domain]
        centers=[c for c in centers if any(c-width//2<=a and b<=c+width//2 for a,b in spans)]
        if not centers:
            error=ValueError('REGISTER_PLAN_GUITAR_HARMONY_WINDOW_EMPTY')
            error.add_note('harmony='+str(harmony['harmony_id'])+
                '; written_range='+str((lo,hi))+'; width='+str(width))
            raise error
    return centers,total_states


def window_for(plan, voice_id, measure):
    if plan is None:
        return None
    matches = [w for w in plan['windows'] if w['voice_id'] == voice_id
        and w['start_measure'] <= measure <= w['end_measure']]
    require(len(matches) == 1, 'WINDOW_MEMBERSHIP')
    return matches[0]
