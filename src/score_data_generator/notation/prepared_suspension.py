"""Opt-in preparation/resolution pitch feasibility before the common tie owner.

The plan is still a tonal plan. This helper neither constructs events nor widens
an instrument/window. It filters the existing suspension locations using the
same finite spelled domains and edges used by the eventual melody allocator.
"""
from copy import deepcopy
from fractions import Fraction

POLICY = 'register-feasible-prepared-suspension-v1'


def _music_context(value, selection):
    from .instrumentation import normalize_declaration
    if type(value) is not dict or value.get('instrumentation') is None:
        raise ValueError('PREPARED_SUSPENSION_ACTUAL_CONTEXT_REQUIRED')
    declaration = normalize_declaration(value['instrumentation'])
    if len(declaration['parts']) != 1 or declaration['parts'][0]['role'] != 'melody':
        raise ValueError('PREPARED_SUSPENSION_SOLO_MELODY_SCOPE')
    fifths = value.get('concert_fifths', [0])
    if type(fifths) is int: fifths = [fifths]
    if type(fifths) is not list or len(fifths) != 1 or type(fifths[0]) is not int:
        raise ValueError('PREPARED_SUSPENSION_KEY_CONTEXT')
    grammar = value.get('grammar', {})
    return dict(score_variation=selection, instrumentation=declaration,
        concert_fifths=fifths, grammar={k: grammar.get(k, default)
            for k,default in (('mode','major'),('minor_policy','natural'),('key_changes',[]))})


def _windows(resolved, music, harmony):
    from .rule_music import register_components
    from .register_plan import resolve
    policy, _, _ = register_components(music, 'ensemble_score_bounded', resolved, harmony)
    declared = music['instrumentation']['parts'][0]
    voice_id = resolved['bars'][0]['voice_id']
    part = dict(part_id=declared['part_id'], instrument_id=declared['instrument_id'],
        transposition_semitones=declared['chromatic_transposition'] + 12*declared['octave_transposition'],
        declared_range=dict(zip(('written_min','written_max','sounding_min','sounding_max'),
            (*declared['written_range'],*declared['sounding_range']))))
    voice = dict(voice_id=voice_id, part_id=part['part_id'], role='melody')
    phrases = [dict(voice_id=voice_id, start_measure=s['start_measure'],
        end_measure=s['start_measure']+s['measure_count']-1) for s in resolved['sections']]
    return resolve(policy,[part],[voice],phrases,resolved['measure_count']), voice_id, part['transposition_semitones']


def _harmonic_contexts(theory, harmony, music):
    from .tonal_grammar import scale_spell
    fifths = music['concert_fifths'][0]
    grammar = music['grammar']
    mode, minor = grammar['mode'], grammar['minor_policy']
    tonic = (4*fifths + (5 if mode == 'minor' else 0)) % 7
    result = {}
    for row, declared in zip(theory['intervals'],harmony['events'],strict=True):
        root = scale_spell(28+tonic+declared['root_degree']-1,fifths,mode,minor,True)
        result[row['harmony_ref']] = dict(row, harmony_id=row['harmony_ref'],
            root_step='cdefgab'[root[1]%7],root_alter=root[2]+declared['root_alter'],
            recipe=harmony['symbols'][declared['recipe_ref']],
            resolution_policy='functional-prolongation-v1')
    return result


def _pitch_triplet_feasible(pair, contexts, windows, voice_id, offset, state, theory):
    from .register_plan import window_for
    from .tonal_grammar import melody_domains, melody_edge
    a,b = pair
    rows = []
    for h in (a,b,b):
        window = window_for(windows, voice_id, h['measure_index'])
        rows.append(dict(harmony=contexts[h['harmony_ref']],state=state,
            low=window['sounding_min'],high=window['sounding_max'],
            center=window['center_midi']+offset,target=0,onset=Fraction(*h['onset'])))
    rows[1]['nonchord'] = 'suspension'
    # These are finite pitch-domain rows, not generated notes or fake rests.
    try:
        left, middle, right = melody_domains(rows,theory)
    except ValueError as error:
        if error.args and error.args[0] == 'TONAL_MELODY_EMPTY_DOMAIN': return False
        raise
    return any(melody_edge(x,y,rows[0],rows[1]) is not None
        and melody_edge(y,z,rows[1],rows[2],x) is not None
        for x in left for y in middle for z in right)


def condition_theory(resolved, value):
    from .tonal_grammar import harmony_policy, prepared_suspension_candidates, suspension_capacity
    from .rule_sampling import address, choose
    selection = resolved['policy']
    if selection.get('sampling', {}).get('prepared_suspension_policy') != POLICY:
        raise ValueError('PREPARED_SUSPENSION_SELECTION_REQUIRED')
    theory = resolved['theory']
    if theory['policy_id'] != 'contextual-tonal-grammar-v1' or theory['style'] != 'tonal-instrumental-v1':
        raise ValueError('PREPARED_SUSPENSION_THEORY_SCOPE')
    music = _music_context(value, selection)
    harmony = harmony_policy(theory,music,display=False,development='development' in resolved)
    windows, voice_id, offset = _windows(resolved,music,harmony)
    if not theory['suspensions']:
        return theory  # No structural suspension was requested by the old plan.
    if len(theory['suspensions']) != 1 or theory['suspensions'][0]['voice_id'] != voice_id:
        raise ValueError('PREPARED_SUSPENSION_SINGLE_INTENT_SCOPE')
    possible = prepared_suspension_candidates(theory['intervals'],theory['cadences'],
        development='development' in resolved)
    preferred = theory['suspensions'][0]
    chosen = next((p for p in possible if p[0]['harmony_ref'] == preferred['from_harmony']
        and p[1]['harmony_ref'] == preferred['to_harmony']), None)
    if chosen is None: raise ValueError('PREPARED_SUSPENSION_ORIGINAL_CANDIDATE_BINDING')
    contexts = _harmonic_contexts(theory,harmony,music)
    state = dict(concert_key_fifths=music['concert_fifths'][0],
        key_mode=music['grammar']['mode'],minor_policy=music['grammar']['minor_policy'])
    def legal(pair):
        return (suspension_capacity(selection, pair[1], theory['cadences'], resolved['meter'])
                and _pitch_triplet_feasible(pair,contexts,windows,voice_id,offset,state,theory))
    if legal(chosen): return theory  # Preserve every already legal preference.
    feasible = [pair for pair in possible if pair != chosen and legal(pair)]
    if not feasible: raise ValueError('NO_FEASIBLE_DOMAIN:prepared_suspension_register')
    a,b = choose(address(selection,'harmony','prepared_suspension'),feasible)
    result = deepcopy(theory)
    result['suspensions'] = [dict(voice_id=voice_id,from_measure=a['measure_index'],
        from_harmony=a['harmony_ref'],to_harmony=b['harmony_ref'])]
    return result
