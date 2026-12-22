"""Closed advanced functional productions, before any musical event exists.

The recipes retain diatonic spelling. A target is a timed harmonic authority,
not a pitch-class label. This portable owner has no composer, renderer or I/O.
Historical tonal/MC1 policies never select these rules implicitly.
"""
from copy import deepcopy
from fractions import Fraction

SAMPLER = 'rule-sampled-advanced-tonal-music-v1'
POLICY = 'advanced-contextual-tonal-grammar-v1'
VOCABULARY = 'advanced-functional-vocabulary-v1'
STYLES = ('chromatic-instrumental-v1', 'strict-four-part-v1', 'modal-extended-v1')
PRODUCTIONS = ('applied_V', 'applied_V7', 'applied_vii_dim',
    'applied_vii_dim7', 'applied_vii_halfdim7', 'borrowed_iv', 'borrowed_bVI',
    'neapolitan6', 'italian_aug6', 'french_aug6', 'german_aug6',
    'augmented_dominant', 'augmented_dominant7', 'dominant_flat9',
    'extended11', 'extended13', 'suspended4', 'added9')
NONCHORDS = ('appoggiatura', 'escape', 'pedal', 'retardation')
MODULATIONS = ('none', 'common_chord_pivot', 'chromatic_pivot', 'direct',
    'enharmonic_diminished_seventh', 'enharmonic_dominant_augmented_sixth')
MOVABLE_PRODUCTIONS = frozenset(('applied_V', 'applied_V7', 'borrowed_iv', 'borrowed_bVI'))
PIVOT_FIFTHS = {'common_chord_pivot': 1, 'chromatic_pivot': -3}
MOVABLE_PIVOTS = tuple(PIVOT_FIFTHS)


def eligible_pivots(*, family, fifths, mode, productions, parts=None):
    """Static domain before harmonic rhythm and the actual pivot are drawn.

    The change belongs to concert time. Both keys must be spellable by each
    actual player, including a substituted transposing wind in a trio.
    """
    from .capability_routing import policy_for, resolve
    if (family not in ('grouped_piano', 'wind_string_trio', 'string_quartet')
            or mode != 'major' or not set(productions) <= MOVABLE_PRODUCTIONS):
        return ()
    request = dict(policy_id=policy_for(family), logical_family=family)
    if parts is not None:
        request['parts'] = parts
    players = resolve(request).parts
    offsets = {0, *(7*p.chromatic_transposition - 12*p.diatonic_transposition for p in players)}
    return tuple(kind for kind, delta in PIVOT_FIFTHS.items()
                 if all(-7 <= key-offset <= 7 for key in (fifths, fifths+delta)
                        for offset in offsets))


def selected(value):
    if not isinstance(value, dict):return False
    s=value.get('policy',value)
    return s.get('policy_id') == SAMPLER or (s.get('policy_id') in ('rule-sampled-varied-tonal-music-v1','rule-sampled-varied-tonal-music-v2','rule-sampled-varied-tonal-music-v3','rule-sampled-varied-tonal-music-v4')
        and s.get('sampling',s).get('advanced_harmony') is not None)


def normalize(value, style):
    fields = {'policy_id', 'productions', 'nonchords', 'modulation', 'development', 'modal_collection'}
    if (type(value) is not dict or set(value) != fields or value['policy_id'] != VOCABULARY
            or style not in STYLES or type(value['development']) is not bool
            or value['modulation'] not in MODULATIONS
            or value['modal_collection'] not in ('none', 'dorian', 'mixolydian')):
        raise ValueError('ADVANCED_VOCABULARY_FIELDS')
    for field, allowed in (('productions', PRODUCTIONS), ('nonchords', NONCHORDS)):
        seq = value[field]
        if type(seq) is not list or len(seq) != len(set(seq)) or any(v not in allowed for v in seq):
            raise ValueError('ADVANCED_VOCABULARY_DOMAIN')
    if value['modal_collection'] != 'none' and style != 'modal-extended-v1':
        raise ValueError('ADVANCED_MODAL_EXPLICIT_STYLE')
    modern = set(PRODUCTIONS[-4:])
    if modern & set(value['productions']) and style != 'modal-extended-v1':
        raise ValueError('ADVANCED_EXTENDED_EXPLICIT_STYLE')
    if style == 'modal-extended-v1' and value['modulation'] != 'none':
        raise ValueError('ADVANCED_MODAL_MODULATION_NOT_SELECTED')
    if style=='strict-four-part-v1' and (value['productions'] or value['nonchords']
            or value['modulation']!='none' or value['development']):
        raise ValueError('STRICT_FOUR_PART_DIATONIC_SCOPE')
    return deepcopy(value)


def strict(theory):
    return theory is not None and theory.get('style')=='strict-four-part-v1'


def options(selection):
    return selection.get('policy', selection)['sampling']['advanced_harmony']


def surface_windows(selection, sections, voices):
    """Reserve held harmonic spans before the metric grid and pitch graph."""
    from .rule_sampling import address,choose
    if not selected(selection):return []
    requested=options(selection)['nonchords'];result=[];used=set()
    primary=next((v for v,r in voices if r=='melody'),None)
    for kind,size in (('pedal',3),('retardation',2)):
        if kind not in requested:continue
        legal=[bar for s in sections for bar in range(s['start_measure'],s['start_measure']+s['measure_count']-size)
            if not set(range(bar-1,bar+size+1))&used]
        if not legal or primary is None:raise ValueError('NO_FEASIBLE_DOMAIN:advanced_surface_window:'+kind)
        bar=choose(address(selection,'harmony','held_surface',kind),legal)
        result.append(dict(kind=kind,start_measure=bar,voice_id=primary));used.update(range(bar,bar+size))
    return result


def _applied_root(production, target_degree):
    distance = 4 if production in ('applied_V', 'applied_V7') else 6
    return (target_degree + distance - 1) % 7 + 1


def _production_edges(theory, production, reserved, used, adaptive, ordered_upper=False):
    rows = theory['intervals']
    legal = []
    for i, (row, target) in enumerate(zip(rows, rows[1:])):
        if row['harmony_ref'] in reserved or i in used or i+1 in used:
            continue
        if adaptive and i and (rows[i-1]['seventh'] or rows[i-1]['degree']==7):
            # A chromatic turn must not redirect an earlier tendency tone.
            continue
        if production.startswith('applied_'):
            if target['degree'] not in (2, 3, 4, 5, 6): continue
            if (ordered_upper and i and production in ('applied_V', 'applied_V7')
                    and rows[i-1]['degree'] == 5 and rows[i-1]['function'] == 'dominant'):
                # A broken-chord V has a mandatory third. Its lane must reach
                # the tonic letter at departure, not in the following chord.
                # In an applied seventh the upper fifth is not played.
                root = _applied_root(production, target['degree'])
                if not any((root + d - 2) % 7 == 0 for d in _upper_triad(production == 'applied_V7')):
                    continue
            if production.startswith('applied_vii') and target['harmony_ref'] in {
                    c['to_harmony'] for c in theory['cadences']}:continue
        elif production in ('neapolitan6', 'italian_aug6', 'french_aug6', 'german_aug6'):
            if target['degree'] != 5: continue
            if production.endswith('aug6') and target['seventh']:continue
        elif production.startswith('augmented_dominant') or production == 'dominant_flat9':
            if target['degree'] != 1: continue
        elif production in ('borrowed_iv', 'borrowed_bVI'):
            if target['degree'] not in (1, 2, 5): continue
        legal.append(i)
    return legal


def _fits_turns(domains, occupied):
    """Can the remaining two-interval turns fit without sharing a target?

    At most four movable productions. For each subset the earliest finish
    dominates later finishes for feasibility only, never for musical choice.
    """
    from bisect import bisect_left
    finish = {0: 0}
    for mask in range(1 << len(domains)):
        if mask not in finish:
            continue
        for j, edges in enumerate(domains):
            if mask & (1 << j):
                continue
            index = bisect_left(edges, finish[mask])
            while index < len(edges) and (edges[index] in occupied or edges[index]+1 in occupied):
                index += 1
            if index < len(edges):
                child = mask | (1 << j)
                end = edges[index]+2
                finish[child] = min(finish.get(child, end), end)
    return (1 << len(domains))-1 in finish


def plan(selection, base, *, surface=()):
    """Expand eligible grammar edges, never alter an already emitted pitch.

    Requested productions are vocabulary obligations. Their locations and
    eligible destinations are selected on stable harmony addresses. A short
    excerpt without a legal edge rejects; it does not silently drop a rule.
    """
    from .rule_sampling import address, choose
    result = deepcopy(base)
    result.update(policy_id=POLICY, style=selection['sampling']['music_style'])
    requested = options(selection)
    rows = result['intervals']
    from .music_development import evolving
    adaptive = evolving(selection)
    if requested['modal_collection']!='none':
        for row in rows:row['collection']=requested['modal_collection']
        for cadence in result['cadences']:cadence['kind']='modal_'+cadence['kind']
    if requested['modulation']!='none':
        _modulation_intent(selection, result, adaptive=adaptive)
    reserved = {c[k] for c in result['cadences'] for k in ('from_harmony', 'to_harmony')}
    used = {i for i,r in enumerate(rows) if r.get('production','').startswith('modulation_')}
    for item in surface:
        start=item['start_measure']
        if item['kind']=='pedal':
            selected_rows=[r for r in rows if start<=r['measure_index']<start+3]
            if len(selected_rows)!=3 or any(r['harmony_ref'] in reserved for r in selected_rows):
                raise ValueError('NO_FEASIBLE_DOMAIN:pedal_harmonic_window')
            for row,degree in zip(selected_rows,(1,2,1),strict=True):
                row.update(degree=degree,seventh=False,function='tonic' if degree==1 else 'predominant',production='prepared_pedal')
                used.add(rows.index(row))
            result.setdefault('pedals',[]).append(dict(voice_id=item['voice_id'],start_measure=start,
                harmonies=[r['harmony_ref'] for r in selected_rows]))
        else:
            a=next(r for r in reversed(rows) if r['measure_index']==start)
            b=next(r for r in rows if r['measure_index']==start+1)
            if any(r['harmony_ref'] in reserved for r in (a,b)):
                raise ValueError('NO_FEASIBLE_DOMAIN:retardation_harmonic_window')
            a.update(degree=5,seventh=False,function='dominant',production='retardation_preparation')
            b.update(degree=1,seventh=False,function='tonic',production='retardation_resolution')
            used.update((rows.index(a),rows.index(b)))
            result['suspensions'].append(dict(voice_id=item['voice_id'],from_measure=start,
                from_harmony=a['harmony_ref'],to_harmony=b['harmony_ref'],kind='retardation'))
    ordered_upper = selection['sampling'].get('logical_family') == 'grouped_piano'
    for pos, production in enumerate(requested['productions']):
        legal = _production_edges(result, production, reserved, used, adaptive, ordered_upper)
        if adaptive and pos+1 < len(requested['productions']):
            remaining = [_production_edges(result, p, reserved, used, True, ordered_upper)
                         for p in requested['productions'][pos+1:]]
            legal = [i for i in legal if _fits_turns(remaining, {i, i+1})]
        if not legal:
            raise ValueError('NO_FEASIBLE_DOMAIN:advanced_production_edge:'+production)
        key = address(selection, 'harmony', 'advanced_production', production)
        if adaptive:
            from .selection_law import laws_for, mode_for, draw
            law, = laws_for(mode_for(selection),selection['root_seed'],'chromatic_target',(production,))
            # One vote per legal placement, regardless of voicing count.
            # Prefer enough time to sound the defining tones and to resolve.
            i = draw(law, key, legal, costs=[
                3*sum(Fraction(*x['duration']) < Fraction(1,2) for x in rows[k:k+2])
                + 2*int(rows[k+1]['seventh']) for k in legal])
        else:
            i = choose(key, legal)
        row, target = rows[i], rows[i+1]
        if production.startswith('applied_'):
            degree = _applied_root(production, target['degree'])
            function = 'applied_dominant'
        elif production in ('neapolitan6',): degree, function = 2, 'chromatic_predominant'
        elif production.endswith('aug6'): degree, function = 6, 'augmented_sixth_predominant'
        elif production in ('borrowed_iv', 'borrowed_bVI'):
            degree, function = (4 if production == 'borrowed_iv' else 6), 'borrowed_predominant'
        elif production.startswith('augmented_dominant') or production == 'dominant_flat9':
            degree, function = 5, 'altered_dominant'
        else: degree, function = row['degree'], 'modal_extended'
        row.update(degree=degree, function=function, production=production,
            seventh=production in ('applied_V7', 'applied_vii_dim7', 'applied_vii_halfdim7',
                'augmented_dominant7', 'dominant_flat9', 'extended11', 'extended13'),
            advanced=dict(kind=production, target_harmony=target['harmony_ref'],
                target_degree=target['degree'], borrowed_from='parallel_minor' if production.startswith('borrowed_') else None))
        used.update((i, i+1))
    # T1's suspension was chosen from its original diatonic edge. Reconstruct
    # eligibility in the new spelling context separately; never keep a stale tie.
    affected = {r['harmony_ref'] for r in rows if r.get('advanced') or r['production'].startswith('modulation_')}
    result['suspensions'] = [s for s in result['suspensions'] if not affected & {s['from_harmony'], s['to_harmony']}]
    return result


def held_measure(theory,voice,measure):
    return any(d['voice_id']==voice and measure in (d['start_measure'],d['start_measure']+1)
        for d in (theory or {}).get('pedals',()))


def _modulation_intent(selection, theory, *, adaptive=False):
    """One finite source-bound transition inside the whole-piece plan.

    The departure is a transition, not a falsely labelled authentic cadence.
    Actual new key values are compiled once into grammar.key_changes below.
    """
    from .rule_sampling import address,choose
    rows=theory['intervals']; kind=options(selection)['modulation']
    count=selection['sampling']['body_measures']
    departure_degree=6 if kind=='common_chord_pivot' else 4 if kind=='chromatic_pivot' else 1 if kind=='direct' else 7 if kind=='enharmonic_diminished_seventh' else 5
    legal=[i for i,r in enumerate(rows) if i and i+(3 if kind=='enharmonic_diminished_seventh' else 2)<len(rows) and r['onset']==[0,1]
        and count//3<=r['measure_index']<=2*count//3
        and rows[i-1]['measure_index']<r['measure_index']
        and (i<2 or _entry_degree_compatible(rows[i-2],departure_degree,kind.startswith('enharmonic')))]
    key = address(selection,'harmony','modulation_boundary',kind)
    if adaptive:
        from .selection_law import laws_for, mode_for, draw
        # One pivot, one new-key dominant, one tonic. Reserve the final
        # cadence and test every other requested turn before choosing a key
        # change. Replaced interior cadences no longer claim their edges.
        pairs = [{c['from_harmony'], c['to_harmony']} for c in theory['cadences']]
        terminal = {r['harmony_ref'] for r in rows[-2:]}
        candidates, costs = [], []
        for i in legal:
            window = rows[i-1:i+2]
            refs = {r['harmony_ref'] for r in window}
            if refs & terminal:
                continue
            preserved = [pair for pair in pairs if not refs & pair]
            reserved = set().union(*preserved)
            # The first possible following turn leaves the new tonic, even
            # when the interval being replaced had an unresolved tendency.
            ordered_upper = selection['sampling'].get('logical_family') == 'grouped_piano'
            projected = list(rows)
            if ordered_upper:
                projected[i+1] = dict(rows[i+1], degree=1, seventh=False, function='tonic')
            domains = [_production_edges(dict(theory, intervals=projected), p, reserved, set(), True, ordered_upper)
                       for p in options(selection)['productions']]
            if _fits_turns(domains, {i-1, i, i+1}):
                candidates.append(i)
                costs.append(4*(len(pairs)-len(preserved)) +
                             sum(Fraction(*h['duration']) < Fraction(1, 2) for h in window))
        if not candidates:raise ValueError('NO_FEASIBLE_DOMAIN:advanced_modulation_window')
        law, = laws_for(mode_for(selection), selection['root_seed'], 'modulation_boundary', (kind,))
        at = draw(law, key, candidates, costs=costs)
    else:
        if not legal:raise ValueError('NO_FEASIBLE_DOMAIN:advanced_modulation_window')
        at=choose(key,legal)
    before,after,dominant,tonic=rows[at-1:at+3]
    resolution=None
    if kind=='enharmonic_diminished_seventh':
        resolution,dominant,tonic=dominant,tonic,rows[at+3]
        resolution.update(degree=1,seventh=False,function='tonic',production='modulation_destination_resolution')
    if kind=='common_chord_pivot': old_degree, new_degree=6,2
    elif kind=='chromatic_pivot':old_degree,new_degree=4,2
    elif kind=='direct':old_degree,new_degree=1,1
    elif kind=='enharmonic_diminished_seventh':old_degree,new_degree=7,7
    else:old_degree,new_degree=5,6
    before.update(degree=old_degree,seventh=kind.startswith('enharmonic'),
        function='modulatory_departure',production='modulation_departure')
    if kind=='chromatic_pivot':
        before['advanced']=dict(kind='borrowed_iv',target_harmony=after['harmony_ref'],target_degree=5,borrowed_from='parallel_minor')
    elif kind=='enharmonic_dominant_augmented_sixth':
        before['function']='dominant'
    elif kind=='enharmonic_diminished_seventh':before['function']='dominant'
    if kind in ('common_chord_pivot','chromatic_pivot'):
        # The pivot has one source event; the destination's V7 starts the new key.
        dominant,tonic=after,dominant
        reference=before['harmony_ref']
    else:
        after.update(degree=new_degree,seventh=kind.startswith('enharmonic'),
            function='dominant' if kind=='enharmonic_diminished_seventh' else 'tonic',production='modulation_rearticulation')
        if kind=='enharmonic_dominant_augmented_sixth':
            after['advanced']=dict(kind='german_aug6',target_harmony=dominant['harmony_ref'],target_degree=5,borrowed_from=None)
        reference=after['harmony_ref']
    dominant.update(degree=5,seventh=kind!='enharmonic_dominant_augmented_sixth',function='dominant',production='modulation_destination_dominant')
    tonic.update(degree=1,seventh=False,function='tonic',production='modulation_destination_tonic')
    affected={r['harmony_ref'] for r in (before,after,dominant,tonic)}
    if resolution is not None:affected.add(resolution['harmony_ref'])
    theory['cadences']=[c for c in theory['cadences'] if not affected & {c['from_harmony'],c['to_harmony']}]
    theory['cadences'].append(dict(section_ref=tonic['section_ref'],kind='IAC',
        from_harmony=dominant['harmony_ref'],to_harmony=tonic['harmony_ref']))
    theory['suspensions']=[s for s in theory['suspensions'] if not affected & {s['from_harmony'],s['to_harmony']}]
    theory['modulation']=dict(kind=kind,key_change_measure=after['measure_index'],
        before_harmony=before['harmony_ref'],after_harmony=reference,
        cadence=[dominant['harmony_ref'],tonic['harmony_ref']])


def _entry_degree_compatible(before, degree, seventh):
    """Necessary spelled-letter reachability before inserting a modulation.

    This filters an impossible harmonic edge before pitch generation. Actual
    chromatic steps, lane ordering and finite graph feasibility still follow.
    """
    if before['degree']==degree and (before['seventh']==seventh or degree==5 and seventh):return True
    tones={(degree+d-1)%7+1 for d in ((0,2,4,6) if seventh else (0,2,4))}
    if before['seventh'] and (before['degree']+4)%7+1 not in tones:return False
    if before['degree'] in (5,7) and 1 not in tones:return False
    return True


def tendency_arrival(theory, harmony_ref):
    arrivals=[r['advanced']['kind'] for r in theory['intervals'] if
        r.get('advanced',{}).get('target_harmony')==harmony_ref
        and (r['advanced']['kind'].startswith(('applied_vii','augmented_dominant'))
            or r['advanced']['kind']=='dominant_flat9')]
    if len(arrivals)>1:raise ValueError('ADVANCED_DUPLICATE_TENDENCY_ARRIVAL')
    return arrivals[0] if arrivals else None


def key_context(theory, music):
    """Compile a sole public key_changes value authority from modulation intent."""
    g=music.get('grammar',{});fifths=music.get('concert_fifths',[0])
    fifths=fifths[0] if type(fifths) is list else fifths
    mode,minor=g.get('mode','major'),g.get('minor_policy','natural')
    declaration=theory.get('modulation')
    changes=[]
    if declaration:
        kind=declaration['kind']
        if kind=='enharmonic_diminished_seventh':
            if (mode,minor)!=('minor','harmonic'):raise ValueError('ADVANCED_DIM7_MODULATION_REQUIRES_HARMONIC_MINOR')
            new_fifths,new_mode,new_minor=fifths+3,'minor','harmonic'
        else:
            if mode!='major':raise ValueError('ADVANCED_MODULATION_REQUIRES_MAJOR_CONTEXT')
            if kind in PIVOT_FIFTHS:new_fifths,new_mode,new_minor=fifths+PIVOT_FIFTHS[kind],'major','natural'
            elif kind=='direct':new_fifths,new_mode,new_minor=fifths-3,'minor','harmonic'
            else:new_fifths,new_mode,new_minor=fifths+5,'major','natural'
        if not -7<=new_fifths<=7:raise ValueError('ADVANCED_DESTINATION_KEY_BOUND')
        changes=[dict(measure_index=declaration['key_change_measure'],concert_fifths=new_fifths,
            mode=new_mode,minor_policy=new_minor)]
    # A canonical compiled request is accepted only at exact equality. Raw
    # conflicting key values never get replaced by an automatic suggestion.
    if g.get('key_changes') and g['key_changes']!=changes:
        raise ValueError('ADVANCED_KEY_CHANGES_DUPLICATE_AUTHORITY')
    return (fifths,mode,minor),changes


def active_key(initial, changes, bar):
    value=initial
    for change in changes:
        if change['measure_index']>bar:break
        value=change['concert_fifths'],change['mode'],change['minor_policy']
    return value


def modulation_policy(theory, harmony, music):
    """Resolve function names from real recipes; do not store competing keys."""
    initial,changes=key_context(theory,music)
    rows={r['event_id']:r for r in harmony['events']}
    def functional(ref, key, degree):
        r=rows[ref];quality=harmony['symbols'][r['recipe_ref']]['quality']
        numeral=('I','II','III','IV','V','VI','VII')[degree-1]
        if quality in ('minor','minor7','diminished','diminished7','half_diminished7'):numeral=numeral.lower()
        if quality in ('diminished','diminished7'):numeral+='o'
        if quality in ('dominant7','major7','minor7','diminished7','half_diminished7'):numeral+='7'
        return numeral
    declaration=theory.get('modulation'); relations=[]
    if declaration:
        kind=declaration['kind'];before=rows[declaration['before_harmony']]
        old_degree=before['root_degree']
        new_degree=2 if kind in ('common_chord_pivot','chromatic_pivot') else rows[declaration['after_harmony']]['root_degree']
        old_function=functional(declaration['before_harmony'],initial,old_degree)
        new_function=functional(declaration['after_harmony'],active_key(initial,changes,128),new_degree)
        if kind=='enharmonic_dominant_augmented_sixth':new_function='Ger+6'
        relations=[dict(relation_id='automatic_modulation_1',**declaration,
            old_degree=old_degree,new_degree=new_degree,old_function=old_function,new_function=new_function)]
    return changes,dict(policy_id='tonal-sections-v3',modulations=relations)


def structural_bass_degree(row):
    """A Neapolitan sixth fixes its third in the bass even before spelling."""
    return 3 if row.get('advanced', {}).get('kind') == 'neapolitan6' else 1


def recipe(row, *, fifths, mode, minor):
    """Return exact recipe, root delta from the active scale, and bass degree.

    Augmented-sixth recipes use actual compound alterations, not a dominant
    enharmonic synonym: Ab-C-(D/Eb)-F# in the C reference context.
    """
    from .tonal_grammar import scale_spell, diatonic_recipe
    from .voicing import pitch
    production = row.get('advanced', {}).get('kind')
    if production is None:
        if row.get('collection'):
            return collection_recipe(row['degree'],row['collection'],fifths,mode,minor,row['seventh'])
        r, delta = diatonic_recipe(row['degree'], fifths=fifths, mode=mode, minor=minor, seventh=row['seventh'])
        return r, delta, 1
    tonic_dia = 28 + (4*fifths+(5 if mode=='minor' else 0))%7
    tonic = scale_spell(tonic_dia, fifths, mode, minor)
    dia = tonic_dia + row['degree']-1
    nominal = scale_spell(dia, fifths, mode, minor)
    natural = pitch('cdefgab'[dia%7], dia//7, 0)
    degrees = []
    def operation(kind, degree, alter=0): return dict(operation=kind, degree=degree, alteration=alter)
    if production.startswith('applied_'):
        target_dia = tonic_dia+row['advanced']['target_degree']-1
        target = scale_spell(target_dia, fifths, mode, minor)
        root_midi = target[0] + (7 if production in ('applied_V','applied_V7') else 11)
        # The declared root degree may wrap one scale octave below the target.
        while root_midi-natural[0] > 6: root_midi -= 12
        while root_midi-natural[0] < -6: root_midi += 12
        quality = {'applied_V':'major', 'applied_V7':'dominant7', 'applied_vii_dim':'diminished',
            'applied_vii_dim7':'diminished7', 'applied_vii_halfdim7':'half_diminished7'}[production]
    elif production == 'neapolitan6':
        root_midi = tonic[0]+1; quality='major'
    elif production.endswith('aug6'):
        root_midi = tonic[0]+8; quality='major'
        degrees = [operation('add',13,1)]
        if production == 'italian_aug6': degrees.insert(0,operation('omit',5))
        if production == 'french_aug6':
            degrees = [operation('omit',5),operation('add',11,1),operation('add',13,1)]
    elif production.startswith('borrowed_'):
        if mode!='major':raise ValueError('ADVANCED_BORROWED_PARALLEL_MAJOR_ORIGIN_REQUIRED')
        root_midi=tonic[0]+(5 if production=='borrowed_iv' else 8)
        quality='minor' if production=='borrowed_iv' else 'major'
    elif production.startswith('augmented_dominant'):
        root_midi=tonic[0]+7
        quality='augmented' if production=='augmented_dominant' else 'dominant7'
        if production=='augmented_dominant7':degrees=[operation('alter',5,1)]
    elif production=='dominant_flat9':
        root_midi=tonic[0]+7;quality='dominant7';degrees=[operation('add',9,-1)]
    else:
        if row.get('collection'):
            original,delta,_=collection_recipe(row['degree'],row['collection'],fifths,mode,minor,False)
            root_midi=nominal[0]+delta
        else:
            root_midi=nominal[0]
            original,_=diatonic_recipe(row['degree'],fifths=fifths,mode=mode,minor=minor,seventh=False)
        quality=original['quality']
        if production in ('extended11','extended13'):
            quality='minor7' if quality=='minor' else 'dominant7' if row['degree']==5 else 'major7'
            degrees=[operation('add',int(production[-2:]))]
        elif production=='suspended4':quality='sus4'
        elif production=='added9':degrees=[operation('add',9)]
    while root_midi-natural[0] > 6: root_midi -= 12
    while root_midi-natural[0] < -6: root_midi += 12
    alteration=root_midi-natural[0]
    if not -2<=alteration<=2: raise ValueError('ADVANCED_ROOT_SPELLING_BOUND')
    return dict(kind='chord',quality=quality,degrees=degrees),alteration-nominal[2],structural_bass_degree(row)


def _upper_triad(seventh):
    return (1, 3, 7 if seventh else 5)


def upper_degrees(row, recipe_):
    """Three upper leaves plus actual bass must expose each defining tone."""
    from .structured_harmony import recipe_tones
    tones = dict(recipe_tones(recipe_,policy_id='structured-harmony-timeline-v1'))
    kind = row.get('advanced',{}).get('kind')
    if kind is None and row.get('production','').startswith('modulation_') and row['degree']==7 and row['seventh']:
        return (3,5,7)
    if kind == 'italian_aug6': return (3,13)
    if kind == 'french_aug6': return (3,11,13)
    if kind == 'german_aug6': return (3,5,13)
    if kind == 'augmented_dominant7': return (1,3,5)
    if kind == 'dominant_flat9': return (3,7,9)
    if kind in ('extended11','extended13'): return (3,7,int(kind[-2:]))
    if kind == 'suspended4': return (1,4,5)
    if kind == 'added9': return (3,5,9)
    if kind in ('applied_vii_dim7','applied_vii_halfdim7'):return (3,5,7)
    return _upper_triad(7 in tones)


def tendency(previous, current, before, after):
    """Return None for a legacy edge, otherwise the advanced edge verdict."""
    if before.get('reinterpret_to') is not None and before['reinterpret_to']==after.get('harmony_ref'):
        # The explicit reattack changes functional ownership. The independent
        # modulation reader checks PC set, new spelling, actual keys and attacks.
        return True
    if before.get('collection'):
        return True  # Declared modal color, not a classical leading-tone contract.
    if ((before.get('functional_scope')==POLICY or before.get('resolution_policy')=='functional-prolongation-v1') and before.get('advanced') is None
            and before['function']==after.get('function')=='dominant'
            and before['degree']==after.get('degree')==5
            and (before['root_step'],before['root_alter'])==(after.get('root_step'),after.get('root_alter'))
            and previous==current):
        # V -> V7 prolongs the same leading tone; it does not resolve it.
        # Only an unchanged surviving tone may carry. Its new V7 authority
        # remains in the lane state and must resolve at the actual departure.
        from .tonal_grammar import tone_map
        if (current[1]%7,current[2]) in tone_map(after):return True
    advanced = before.get('advanced')
    if advanced is None:
        if (before.get('functional_scope')==POLICY and before['harmony_id']!=after['harmony_id']
                and before['function']=='dominant' and before['degree']==7
                and before['recipe']['quality'] in ('diminished7','half_diminished7')):
            from .tonal_grammar import tone_map
            degree=tone_map(before).get((previous[1]%7,previous[2]))
            if degree==5 and not (current[1]-previous[1]==-1 and -2<=current[0]-previous[0]<=-1):
                return False
        return None
    if before['harmony_id'] == after['harmony_id']: return True
    from .tonal_grammar import tone_map
    degree = tone_map(before).get((previous[1]%7, previous[2]))
    kind=advanced['kind']; delta=current[1]-previous[1]; chromatic=current[0]-previous[0]
    up = delta==1 and 1<=chromatic<=2
    down = delta==-1 and -2<=chromatic<=-1
    if kind.startswith('applied_'):
        leading = 3 if kind in ('applied_V','applied_V7') else 1
        if degree==leading and not up:return False
        if degree==7 and not down:return False
        if kind.startswith('applied_vii') and degree==5 and not down:return False
    elif kind.endswith('aug6'):
        if degree==13 and not up:return False
        if degree==1 and not down:return False
        if degree==3 and not (down or kind=='italian_aug6' and up):return False
        if kind=='french_aug6' and degree==11 and current!=previous:return False
        if kind=='german_aug6' and degree==5 and not down:return False
    elif kind.startswith('augmented_dominant'):
        if degree in (3,5) and not up:return False
        if degree==7 and not down:return False
    elif kind=='dominant_flat9':
        if degree==3 and not up:return False
        if degree in (7,9) and not down:return False
    elif kind=='neapolitan6':
        if degree==1 and not (delta==-2 and chromatic==-2):return False
        if degree==5 and not down:return False
    # Modal/extended profile declares color tones without common-practice
    # seventh obligations. It still uses actual finite range/time/voice guards.
    return True


def collection_pitch(diatonic, collection, fifths, mode, minor):
    from .tonal_grammar import scale_spell
    from .voicing import pitch
    steps={'dorian':(0,2,3,5,7,9,10),'mixolydian':(0,2,4,5,7,9,10)}[collection]
    tonic_dia=28+(4*fifths+(5 if mode=='minor' else 0))%7
    tonic=scale_spell(tonic_dia,fifths,mode,minor)
    octave,degree=divmod(diatonic-tonic_dia,7)
    natural=pitch('cdefgab'[diatonic%7],diatonic//7,0)
    alter=tonic[0]+12*octave+steps[degree]-natural[0]
    if not -2<=alter<=2:raise ValueError('ADVANCED_MODAL_SPELLING_BOUND')
    return pitch('cdefgab'[diatonic%7],diatonic//7,alter)


def collection_recipe(degree, collection, fifths, mode, minor, seventh):
    from .tonal_grammar import scale_spell
    root_dia=28+(4*fifths+(5 if mode=='minor' else 0))%7+degree-1
    notes=[collection_pitch(root_dia+i,collection,fifths,mode,minor) for i in (0,2,4,6)[:4 if seventh else 3]]
    intervals=tuple(p[0]-notes[0][0] for p in notes)
    qualities={(0,4,7):'major',(0,3,7):'minor',(0,3,6):'diminished',
        (0,4,7,11):'major7',(0,4,7,10):'dominant7',(0,3,7,10):'minor7',
        (0,3,6,10):'half_diminished7'}
    if intervals not in qualities:raise ValueError('ADVANCED_MODAL_RECIPE_DOMAIN')
    nominal=scale_spell(root_dia,fifths,mode,minor)
    return dict(kind='chord',quality=qualities[intervals],degrees=[]),notes[0][2]-nominal[2],1
