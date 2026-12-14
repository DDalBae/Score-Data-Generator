"""Versioned phrase roles and texture intent on the shared component plan.

No events, producer state or I/O. Existing form, harmony, metric cells and
voicing owners consume these rows; the portable reader reconstructs them.
"""
from copy import deepcopy
from fractions import Fraction

PIANO_POLICY = 'planned-piano-textures-v3'
PALETTE = ('offbeat_chords', 'voiced_arpeggio', 'sustained_chords')
ORDERS = ('ascending', 'descending', 'pendulum', 'alberti')


def selected(value):
    from .musical_variety import phrase_selected
    return phrase_selected(value)


def normalize(value, *, role_policy=False):
    from .musical_variety import normalize as legacy, POLICY
    fields = {'development', 'expression', 'accompaniment', 'repetition_windows',
              'texture_palette', 'piano_inner_voice'}
    if type(value) is dict and 'selection_mode' in value:
        from .selection_law import normalize_mode
        normalize_mode(value['selection_mode'])
        fields.add('selection_mode')
    if type(value) is dict and 'phrase_interaction' in value:
        from .functional_dialogue import MODES
        if (not role_policy or not value['development'] or value.get('selection_mode') is None
                or value['phrase_interaction'] not in MODES or value['accompaniment'] != 'auto'
                or value['repetition_windows']):
            raise ValueError('FUNCTIONAL_DIALOGUE_SELECTION')
        fields.add('phrase_interaction')
    if role_policy:
        from .role_motion import FORMS
        fields.add('phrase_form')
        if value.get('phrase_form') not in (*FORMS,'unselected') or (value.get('phrase_form')=='unselected') == bool(value.get('development')):
            raise ValueError('ROLE_FORM_DEVELOPMENT_AUTHORITY')
    if type(value) is not dict or set(value) != fields:
        raise ValueError('PHRASE_TEXTURE_SELECTION_FIELDS')
    old = {k: deepcopy(value[k]) for k in fields - {'texture_palette', 'piano_inner_voice', 'phrase_form', 'selection_mode', 'phrase_interaction'}}
    # Retain the established target/range/overlap validation. New declarations
    # must also name a material section and a distinct contextual voice.
    windows = old['repetition_windows']
    if type(windows) is not list:raise ValueError('PHRASE_REPETITION_WINDOWS')
    for w in windows:
        if (type(w) is not dict or set(w) != {'voice_id','start_measure','end_measure','intent',
                'material_section','context_voice_id'}
                or type(w['material_section']) is not str or not w['material_section'].startswith('s')
                or type(w['context_voice_id']) is not str or not w['context_voice_id']
                or w['context_voice_id'] == w['voice_id']):
            raise ValueError('PHRASE_REPETITION_CONTEXT_REQUIRED')
    old['repetition_windows']=[{k:v for k,v in w.items() if k not in {'material_section','context_voice_id'}} for w in windows]
    legacy(old, policy=POLICY)
    palette=value['texture_palette']
    if (type(palette) is not list or not 1 <= len(palette) <= 3 or len(set(palette)) != len(palette)
            or any(type(p) is not str or p not in PALETTE for p in palette)
            or type(value['piano_inner_voice']) is not bool):
        raise ValueError('PHRASE_TEXTURE_PALETTE_OR_TOPOLOGY')
    fixed=value['accompaniment']
    if fixed != 'auto' and (fixed if fixed in PALETTE else 'voiced_arpeggio') not in palette:
        raise ValueError('PHRASE_TEXTURE_EXPLICIT_PALETTE_CONFLICT')
    return deepcopy(value)


def choose_texture(selection, voice, section, legal, previous):
    from .rule_sampling import address, choose
    from .musical_variety import options
    opts=options(selection);fixed=opts['accompaniment']
    domain=tuple(p for p in opts['texture_palette'] if p in legal)
    if fixed != 'auto':
        desired=fixed if fixed in PALETTE else 'voiced_arpeggio'
        if desired not in domain:raise ValueError('NO_FEASIBLE_DOMAIN:phrase_explicit_texture')
        return desired
    # Contrast is a phrase decision, never a replacement of completed notes.
    from .selection_law import mode_for, laws_for, draw
    mode = mode_for(selection)
    if mode is not None:
        law = laws_for(mode, selection.get('policy', selection)['root_seed'],
            ['texture', voice], [section['section_id']])[0]
        return draw(law, address(selection,'texture',voice,section['section_id'],'phrase_pattern'),
            domain, costs=[2 if p == previous else 0 for p in domain])
    contrasting=tuple(p for p in domain if p != previous)
    return choose(address(selection,'texture',voice,section['section_id'],'phrase_pattern'),contrasting or domain)


def condition_rows(selection, rows, sections, voices, theory, development):
    from .rule_sampling import address, choose
    from .musical_variety import options
    roles=dict(voices);by_sec={s['section_id']:s for s in sections}
    plans={s['section_id']:s for s in (development or {}).get('sections',[])}
    protected={(d['voice_id'],m) for d in (theory or {}).get('suspensions',[])
        for m in (d['from_measure'],d['from_measure']+1)}
    from .advanced_tonality import held_measure
    for row in rows:
        voice=row['voice_id'];role=roles[voice];sec=by_sec[row['section_id']]
        local=row['measure_index']-sec['start_measure'];purpose=plans.get(sec['section_id'],{})
        row['tone_order']=choose(address(selection,'texture',voice,sec['section_id'],'event_order'),ORDERS)
        row['phrase_role']=('lead' if purpose.get('lead_voice')==voice or role=='melody' else
            'broken_chord' if role=='broken_chord' and row['texture']=='voiced_arpeggio' else
            'chordal_rhythm' if role=='broken_chord' else 'bass' if role=='bass' else
            'held_inner' if row['activity'] in ('sparse','release','silence') else 'moving_inner')
        if (role in ('support','bass') and purpose.get('lead_voice') != voice
                and not held_measure(theory,voice,row['measure_index'])
                and not row.get('development',{}).get('phrase_id')):
            # Independent role clocks: not all voices change at a shared
            # periodic bar boundary. Cadence and existing held duties win.
            offset=choose(address(selection,'activity',voice,sec['section_id'],'role_entry'),tuple(range(min(3,sec['measure_count']))))
            last=local==sec['measure_count']-1
            if not last and (voice,row['measure_index']) not in protected:
                if local==offset and sec['start_measure']>1 and role=='support':row['activity']='silence'
                elif local>offset:row['activity']='response'
            row['phrase_role']=('bass' if role=='bass' else 'held_inner'
                if row['activity'] in ('sparse','release','silence') else 'moving_inner')
        if 'development' in row and not row['development'].get('phrase_id'):
            # Preserve the material/reference owner; apply actual role activity
            # when the common exact group sampler realizes that material.
            row['development']['material_activity']=row['activity']
    from .role_motion import selected as role_selected, condition_roles
    if role_selected(selection):
        condition_roles(selection, rows, sections, voices, theory, development)
    from .music_development import bind_phrase_materials
    bind_phrase_materials(rows,development)
    for w in options(selection)['repetition_windows']:
        if (w['voice_id'] not in roles or w['context_voice_id'] not in roles
                or w['material_section'] not in by_sec
                or w['end_measure']>sum(s['measure_count'] for s in sections)):
            raise ValueError('PHRASE_REPETITION_CONTEXT_BINDING')
    return rows


def inner_cells(resolved, voice, measure, duration):
    """Held versus moving inner line; exact existing binary cells, no pitches."""
    from .binary_rhythm import split_binary
    row=next(b for b in resolved['bars'] if b['voice_id']==voice and b['measure_index']==measure)
    if (resolved['policy']['policy_id'] == 'rule-sampled-varied-tonal-music-v4'
            and row['phrase_role'] == 'moving_inner'):
        from .rule_sampling import packet
        from .tonal_grammar import metric_groups
        result = []
        for index, span in enumerate(metric_groups(resolved['meter'])):
            from .music_development import sentence_selected
            phrase=sentence_selected(resolved)
            values, rests, _ = packet(resolved['policy'], row, span, index,
                role='support', force_attacks=not phrase and row['activity'] != 'silence',
                min_atoms=1 if phrase else 2)
            result.extend((base, dots, i in rests) for i, (base, dots, _) in enumerate(values))
        return tuple(result)
    unit=(duration if row['activity'] in ('sparse','release','silence') else
          min(duration,Fraction(1,4) if tuple(resolved['meter'])!=(6,8) else Fraction(3,8)))
    spans=[];left=duration
    while left:
        part=min(left,unit);spans.extend(split_binary(part));left-=part
    return tuple((b,d,row['activity']=='silence') for b,d,_ in spans)
