"""Optional print projections; source identity, topology and tempo stay intact."""
from dataclasses import asdict, dataclass
from fractions import Fraction
import re
from score_data_generator.contracts import canonical_sha256

LABEL_POLICY = 'part-label-visibility-v1'
TEMPO_POLICY = 'initial-tempo-presentation-v1'
SYSTEM_TEMPO_POLICY = 'system-start-tempo-presentation-v1'
BAR_TEMPO_POLICY = 'bar-anchored-tempo-presentation-v1'
ANCHORED_TEMPO_POLICY = 'anchored-tempo-presentation-v1'
CURVE_PRESENTATION_POLICY = 'source-tempo-curve-presentation-v1'
CURVE_POLICY = 'anchored-tempo-curve-v1'
TEMPO_CONTENTS = {'text_and_metronome','metronome_only','text_only'}
MARKER = 'document-presentation-v1'
SELECTORS = ('part_label_display', 'tempo_presentation', 'tempo_curve_presentation')
PROFILES = {
    'P0': ('full','abbreviated','text_and_metronome'),
    'P1': ('none','none','text_and_metronome'),
    'P2': ('full','abbreviated','metronome_only'),
    'P3': ('full','abbreviated','text_only'),
    'P4': ('full','none','text_and_metronome'),
    'P5': ('abbreviated','abbreviated','text_and_metronome'),
}

def profile_projection(name, *, include_tempo=True):
    if type(name) is not str or name not in PROFILES or type(include_tempo) is not bool:
        raise ValueError('DOCUMENT_PRESENTATION_PROFILE')
    first,later,content=PROFILES[name]
    result={'part_label_display':PartLabelDisplay(LABEL_POLICY,first,later).as_mapping()}
    if include_tempo:
        result['tempo_presentation']=TempoPresentation(TEMPO_POLICY,content,'staff_start').as_mapping()
    return result

def _label_domain(score):
    """Whole-document choices, resolved against actual original part order."""
    instruments = tuple(part.instrument_id for part in score.parts)
    named = ('full', 'abbreviated')
    opening = ('full', 'none')
    if score.ensemble_context is not None:
        return 'changing_ensemble', (named,), (1,)
    if score.view_projection is not None:
        return 'projected_view', (named,), (1,)
    if len(instruments) == 1:
        return 'solo', (('none', 'none'), opening), (4, 1)
    if instruments == ('violin', 'violin', 'viola', 'cello'):
        return 'standard_quartet', (named, opening), (4, 1)
    # Including unusual string order, repeated instruments, mixed forces
    # and vocal accompaniment. Never identify a staff by its position alone.
    return 'ensemble', (named,), (1,)


def _automatic_presentation(score, seed, auto_labels, auto_tempo):
    from .rule_sampling import choose

    context, pairs, weights = _label_domain(score)
    address = ['document-style', seed, score.seed, context]
    components, decisions = {}, {}
    if auto_labels:
        pair = choose([*address, 'labels'], pairs, weights=weights)
        components['part_label_display'] = PartLabelDisplay(LABEL_POLICY, *pair).as_mapping()
        decisions['labels'] = dict(domain=[list(p) for p in pairs], weights=list(weights),
                                   selected=list(pair))
    if auto_tempo:
        # A bar timeline has its own mandatory placement and overrides.
        # Do not convert a technique direction or an unworded tempo into
        # a second tempo, or synthesize words the caller never selected.
        controls = score.time_controls
        if (len(controls) == 1 and controls[0].kind == 'tempo'
                and getattr(controls[0], 'scope', None) == 'global'
                and controls[0].text and controls[0].text.strip()
                and getattr(controls[0], 'metronome_bpm', None) is not None
                and not (score.musical and score.musical.tempo_timeline)):
            contents = ('text_and_metronome',)
            if context == 'solo':
                contents += ('text_only', 'metronome_only')
            content = choose([*address, 'tempo'], contents)
            components['tempo_presentation'] = TempoPresentation(
                TEMPO_POLICY, content, 'staff_start').as_mapping()
            decisions['tempo'] = dict(domain=list(contents), selected=content)
        else:
            decisions['tempo'] = dict(origin='source_controls')
    return dict(identity=dict(source_semantic_sha256=score.semantic_sha256,
                              presentation_seed=seed, address=address),
                label_context=context, decisions=decisions,
                concrete_page_components=components,
                music_rng_consumed=False, distribution='NOT_COMPUTED')


def sample_presentation(score, presentation_seed, *, profile_names=None,
                        auto_labels=True, auto_tempo=True):
    """Select by document context, or draw from an explicitly named style pool."""
    from score_data_generator.core.score import Score
    if type(score) is not Score or type(presentation_seed) is not int or not 0<=presentation_seed<2**63:
        raise ValueError('DOCUMENT_PRESENTATION_SAMPLER_SOURCE_OR_SEED')
    score.validate()
    if type(auto_labels) is not bool or type(auto_tempo) is not bool:
        raise ValueError('DOCUMENT_PRESENTATION_SAMPLER_AXES')
    if profile_names is None:
        return _automatic_presentation(score, presentation_seed, auto_labels, auto_tempo)
    if not auto_labels or not auto_tempo:
        raise ValueError('DOCUMENT_PRESENTATION_SAMPLER_DUAL_AUTHORITY')
    pool=profile_names
    if (type(pool) not in (tuple,list) or not pool or len(set(pool))!=len(pool)
            or any(type(name) is not str or name not in PROFILES for name in pool)
            ):
        raise ValueError('DOCUMENT_PRESENTATION_SAMPLER_POOL')
    ordered=sorted(pool)
    identity={'source_semantic_sha256':score.semantic_sha256,'presentation_seed':presentation_seed,'profiles':ordered}
    index=int(canonical_sha256(identity),16)%len(ordered)
    name=ordered[index]
    return {'selection_index':index,'profile':name,'profile_pool':ordered,'identity':identity,
        'concrete_page_components':profile_projection(name,include_tempo=len(score.parts)==1),
        'distribution':'NOT_COMPUTED','music_rng_consumed':False}

@dataclass(frozen=True, slots=True)
class PartLabelDisplay:
    policy_id: str
    first_system: str
    subsequent_systems: str

    def validate(self):
        if (self.policy_id != LABEL_POLICY or type(self.policy_id) is not str
                or any(type(value) is not str or value not in {'full','abbreviated','none'}
                       for value in (self.first_system,self.subsequent_systems))):
            raise ValueError('PART_LABEL_DISPLAY_POLICY')

    def as_mapping(self):
        self.validate(); return asdict(self)

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != set(cls.__dataclass_fields__):
            raise ValueError('PART_LABEL_DISPLAY_FIELDS')
        result=cls(**value);result.validate();return result

    def kind(self, first):
        self.validate(); return self.first_system if first else self.subsequent_systems

@dataclass(frozen=True, slots=True)
class TempoContentOverride:
    measure_index: int
    content: str

    def validate(self):
        if (type(self.measure_index) is not int or not 1<=self.measure_index<=8
                or type(self.content) is not str or self.content not in TEMPO_CONTENTS):
            raise ValueError('TEMPO_PRESENTATION_OVERRIDE')

@dataclass(frozen=True, slots=True)
class TempoControlContentOverride:
    control_id: str
    content: str

    def validate(self):
        if (type(self.control_id) is not str or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]{0,63}',self.control_id)
                or type(self.content) is not str or self.content not in TEMPO_CONTENTS):
            raise ValueError('TEMPO_PRESENTATION_CONTROL_OVERRIDE')

@dataclass(frozen=True, slots=True)
class TempoCurvePresentation:
    policy_id: str = CURVE_PRESENTATION_POLICY
    content: str = 'text_and_extender'

    def validate(self):
        if (type(self.policy_id) is not str or self.policy_id!=CURVE_PRESENTATION_POLICY
                or type(self.content) is not str or self.content not in {'text_and_extender','text_only'}):
            raise ValueError('TEMPO_CURVE_PRESENTATION_POLICY')

    def as_mapping(self):
        self.validate();return asdict(self)

    @classmethod
    def from_mapping(cls,value):
        if type(value) is not dict or set(value)!={'policy_id','content'}:
            raise ValueError('TEMPO_CURVE_PRESENTATION_FIELDS')
        result=cls(**value);result.validate();return result

def curve_selected(source):
    source=source.as_mapping() if hasattr(source,'as_mapping') else source
    return type(source.get('tempo_timeline')) is dict and source['tempo_timeline'].get('policy_id')in {CURVE_POLICY,'anchored-tempo-curve-v2'}

def curve_presentation(source,page_policy):
    """Only a selected curve defaults to text plus extender; old omission stays absent."""
    value=(page_policy or {}).get('tempo_curve_presentation')
    if not curve_selected(source):
        if value is not None:raise ValueError('TEMPO_CURVE_PRESENTATION_SOURCE_REQUIRED')
        return None
    return TempoCurvePresentation().as_mapping() if value is None else TempoCurvePresentation.from_mapping(value).as_mapping()

@dataclass(frozen=True, slots=True)
class TempoPresentation:
    policy_id: str
    content: str
    horizontal_anchor: str
    overrides: tuple[TempoContentOverride | TempoControlContentOverride, ...] = ()

    def validate(self):
        if (type(self.policy_id) is not str or self.policy_id not in {TEMPO_POLICY,SYSTEM_TEMPO_POLICY,BAR_TEMPO_POLICY,ANCHORED_TEMPO_POLICY}
                or type(self.content) is not str or self.content not in TEMPO_CONTENTS
                or type(self.horizontal_anchor) is not str or self.horizontal_anchor not in
                    ({'native_time_anchor'} if self.policy_id==ANCHORED_TEMPO_POLICY else {'bar_start_or_staff_start'} if self.policy_id==BAR_TEMPO_POLICY else
                     {'staff_start','initial_meter_or_music'})
                or self.policy_id==SYSTEM_TEMPO_POLICY and self.horizontal_anchor!='staff_start'
                or type(self.overrides) is not tuple
                or self.policy_id not in {BAR_TEMPO_POLICY,ANCHORED_TEMPO_POLICY} and self.overrides):
            raise ValueError('TEMPO_PRESENTATION_POLICY')
        if self.policy_id==ANCHORED_TEMPO_POLICY:
            seen=set()
            for item in self.overrides:
                if type(item) is not TempoControlContentOverride:raise ValueError('TEMPO_PRESENTATION_CONTROL_OVERRIDE')
                item.validate()
                if item.control_id in seen:raise ValueError('TEMPO_PRESENTATION_CONTROL_OVERRIDE_DUPLICATE')
                seen.add(item.control_id)
            return
        previous=0
        for item in self.overrides:
            if type(item) is not TempoContentOverride:
                raise ValueError('TEMPO_PRESENTATION_OVERRIDE')
            item.validate()
            if item.measure_index<=previous:raise ValueError('TEMPO_PRESENTATION_OVERRIDE_ORDER')
            previous=item.measure_index

    def as_mapping(self):
        self.validate()
        result=asdict(self)
        if self.policy_id in {BAR_TEMPO_POLICY,ANCHORED_TEMPO_POLICY}:result['overrides']=[asdict(item) for item in self.overrides]
        else:result.pop('overrides')
        return result

    @classmethod
    def from_mapping(cls, value):
        fields={'policy_id','content','horizontal_anchor'}
        if type(value) is dict and value.get('policy_id') in {BAR_TEMPO_POLICY,ANCHORED_TEMPO_POLICY}:fields.add('overrides')
        if type(value) is not dict or set(value) != fields:
            raise ValueError('TEMPO_PRESENTATION_FIELDS')
        row=dict(value)
        if 'overrides' in row:
            kind=TempoControlContentOverride if row['policy_id']==ANCHORED_TEMPO_POLICY else TempoContentOverride
            if type(row['overrides']) is not list or any(type(item) is not dict or
                    set(item)!=set(kind.__dataclass_fields__) for item in row['overrides']):
                raise ValueError('TEMPO_PRESENTATION_OVERRIDE_FIELDS')
            row['overrides']=tuple(kind(**item) for item in row['overrides'])
        result=cls(**row);result.validate();return result

    def content_for(self, measure_index, control_id=None):
        self.validate()
        if self.policy_id==ANCHORED_TEMPO_POLICY:
            return next((item.content for item in self.overrides if item.control_id==control_id),self.content)
        return next((item.content for item in self.overrides if item.measure_index==measure_index),self.content)

def validate_tempo_request(page_policy, controls, tempo_timeline=None):
    """Bind the new display projection to selected values before rendering."""
    value=(page_policy or {}).get('tempo_presentation')
    if value is None:
        if tempo_timeline is not None and tempo_timeline.get('policy_id')=='bar-boundary-tempo-v2':
            raise ValueError('TEMPO_PRESENTATION_BAR_POLICY_REQUIRED')
        return
    policy=TempoPresentation.from_mapping(value)
    if policy.policy_id==ANCHORED_TEMPO_POLICY:
        if type(tempo_timeline) is not dict or tempo_timeline.get('policy_id')not in {CURVE_POLICY,'anchored-tempo-curve-v2'}:
            raise ValueError('TEMPO_PRESENTATION_CURVE_TIMELINE_REQUIRED')
        ids=[row['control_id'] for row in controls if row['kind']=='tempo']
        positions=[ids.index(item.control_id) if item.control_id in ids else -1 for item in policy.overrides]
        if any(n<0 for n in positions) or positions!=sorted(positions):
            raise ValueError('TEMPO_PRESENTATION_OVERRIDE_CONTROL_REQUIRED')
    elif policy.policy_id==BAR_TEMPO_POLICY:
        from .tempo_timeline import BAR_POLICY
        if tempo_timeline!={'policy_id':BAR_POLICY}:
            raise ValueError('TEMPO_PRESENTATION_BAR_TIMELINE_REQUIRED')
        measures={row['measure_index'] for row in controls}
        if any(item.measure_index not in measures for item in policy.overrides):
            raise ValueError('TEMPO_PRESENTATION_OVERRIDE_CONTROL_REQUIRED')
    elif tempo_timeline is not None and tempo_timeline.get('policy_id')=='bar-boundary-tempo-v2':
        raise ValueError('TEMPO_PRESENTATION_BAR_POLICY_REQUIRED')

def page(value):
    if hasattr(value,'as_mapping'):value=value.as_mapping()
    return (value or {}).get('page_layout',{})

def selected(value):
    return any(key in page(value) for key in SELECTORS)

def label_kind(policy, first):
    if policy is None:return 'full' if first else 'abbreviated'
    return PartLabelDisplay.from_mapping(policy).kind(first)

def label_text(identity, kind):
    if kind == 'none':return ''
    return identity['label'] if kind == 'full' else identity['abbreviation']

def label_groups(source, page_policy):
    """Resolve original numbered identity before selecting its printed text."""
    source=source.as_mapping() if hasattr(source,'as_mapping') else source
    resolved={}
    if 'part_labels' in page_policy:
        from .part_labels import resolve_part_labels
        resolved={row['group_id']:row for row in resolve_part_labels(page_policy['part_labels'],source).values()}
    from .score_display import compact_staff_labels
    if page_policy.get('part_label_display') is not None:
        pairs = compact_staff_labels(source)
        if pairs:
            return {key: {'group_id': key, 'compact_label_owners': row['owners'],
                          'label': row['label'], 'abbreviation': row['abbreviation'], 'ordinal': None}
                    for key, row in pairs.items()}
    parts={s['staff_id']:s['part_id'] for s in source.get('staves',())}
    result={}
    groups = source.get('staff_groups', ())
    if source.get('percussion_groove') is not None and page_policy.get('part_label_display') is not None:
        from .score_display import display_groups
        groups = display_groups(source, part_label_display=page_policy['part_label_display'])
    for group in groups:
        if not group['staff_ids'] or group['child_group_ids']:continue
        owners={parts[s] for s in group['staff_ids']}
        if len(owners)!=1:raise ValueError('PART_LABEL_DISPLAY_LEAF_OWNER')
        part_id=next(iter(owners));identity=resolved.get(group['group_id'],group)
        result[group['group_id']]={'part_id':part_id,'group_id':group['group_id'],
            'label':identity['label'],'abbreviation':identity['abbreviation'],
            'ordinal':identity.get('ordinal'),**({'display_identity':identity} if group['group_id'] in resolved else {})}
    return result

def tempo_projection(control, page_policy):
    """None means old behavior; a selected projection never edits the control."""
    policy=page_policy.get('tempo_presentation')
    if policy is None:return None
    policy=TempoPresentation.from_mapping(policy)
    value=asdict(control) if hasattr(control,'__dataclass_fields__') else control
    # A technique/rehearsal expression is not a tempo projection. Public
    # context validation below still retains historical single-control gates.
    if value.get('kind')!='tempo':return None
    anchor=value.get('anchor',{})
    anchored=policy.policy_id==ANCHORED_TEMPO_POLICY
    if (value.get('kind')!='tempo' or value.get('scope')!='global' or value.get('placement')!='above'
            or type(value.get('text')) is not str or not anchored and not value['text'].strip()
            or type(value.get('metronome_bpm')) is not int or value['metronome_bpm']<=0
            or (anchor.get('measure_index')!=1 if policy.policy_id==TEMPO_POLICY else
                type(anchor.get('measure_index')) is not int or anchor['measure_index']<1)
            or not anchored and anchor.get('onset') not in
                ({'numerator':0,'denominator':1},0)):
        raise ValueError('TEMPO_PRESENTATION_INITIAL_SOURCE_REQUIRED')
    if anchored:
        onset=anchor.get('onset')
        if type(onset) is Fraction:
            onset={'numerator':onset.numerator,'denominator':onset.denominator}
        if (type(onset) is not dict or set(onset)!={'numerator','denominator'}
                or any(type(v) is not int for v in onset.values()) or onset['denominator']<=0
                or onset['denominator']>(2**20 if value.get('timeline_policy')=='anchored-tempo-curve-v2' else 96) or onset['numerator']<0
                or Fraction(onset['numerator'],onset['denominator']).denominator!=onset['denominator']):
            raise ValueError('TEMPO_PRESENTATION_NATIVE_TIME_ANCHOR')
    from .metronome import all_glyphs_for as glyphs_for,quarter_equivalent,metric_relation
    glyphs=glyphs_for(value);q=quarter_equivalent(value['beat_unit'],value['beat_dots'],value['metronome_bpm'])
    content=policy.content_for(anchor['measure_index'],value['control_id'])
    word=content!='metronome_only';beat=content!='text_only'
    if word and not value['text'].strip():raise ValueError('TEMPO_PRESENTATION_WORD_REQUIRED')
    return {'policy':policy.as_mapping(),'control_id':value['control_id'],
        'word_printed':word,'metronome_printed':beat,
        'word_state':'PRINTED' if word else 'SOURCE_ONLY_NOT_PRINTED',
        'bpm_state':'PRINTED' if beat else 'SOURCE_ONLY_NOT_PRINTED',
        'expected_texts':([value['text']] if word else [])+(['= '+str(value['metronome_bpm'])+(' ;' if metric_relation(value) else '')]+(['='] if metric_relation(value) else []) if beat else []),
        'expected_glyphs':list(glyphs) if beat else [],
        'quarter_equivalent_bpm':{'numerator':q.numerator,'denominator':q.denominator}}

def printed_time_text(control, page_policy):
    projection=tempo_projection(control,page_policy)
    if projection is None:
        value=asdict(control) if hasattr(control,'__dataclass_fields__') else control
        if 'metronome_bpm' in value:
            text=value['text']+(f" = {value['metronome_bpm']}" if value['metronome_bpm'] is not None else '')
            if value.get("metric_relation"):
                return ' '.join((text + " ; =").split())
            return text
        return value['text']+(f" quarter = {value['metronome_quarter_bpm']}" if value['metronome_quarter_bpm'] is not None else '')
    return ' '.join(projection['expected_texts'])

def print_required_targets(targets, page_policy, controls=None):
    """Keep source intent intact while selecting required printed features."""
    result=list(targets)
    from .repeat_display import print_expanded
    if print_expanded({'page_layout': page_policy or {}}):
        result=[target for target in result if target!='repeat:previous_beat']
    value=(page_policy or {}).get('tempo_presentation')
    if value is not None:
        policy=TempoPresentation.from_mapping(value)
        if policy.policy_id in {BAR_TEMPO_POLICY,ANCHORED_TEMPO_POLICY} and controls is not None:
            contents=[]
            for control in controls:
                control=asdict(control) if hasattr(control,'__dataclass_fields__') else control
                measure=control.get('measure_index',control.get('anchor',{}).get('measure_index'))
                contents.append(policy.content_for(measure,control.get('control_id')))
        else:
            contents=[policy.content,*[item.content for item in policy.overrides]]
        if contents and all(content=='text_only' for content in contents):
            result=[target for target in result if target!='time:metronome_glyph']
    return result

def binding(source, engraving):
    source=source.as_mapping() if hasattr(source,'as_mapping') else source
    engraving=engraving.as_mapping() if hasattr(engraving,'as_mapping') else engraving
    policies={key:page(engraving)[key] for key in SELECTORS if key in page(engraving)}
    curve=curve_presentation(source,page(engraving))
    if curve is not None:policies['tempo_curve_presentation']=curve
    if not policies:return None
    if 'part_label_display' in policies:PartLabelDisplay.from_mapping(policies['part_label_display'])
    if 'tempo_presentation' in policies:
        controls=source.get('time_controls',())
        from .role_motion import selected as role_selected
        if role_selected(source.get('score_variation')):
            controls=[c for c in controls if c['kind']=='tempo']
        if policies['tempo_presentation']['policy_id']==ANCHORED_TEMPO_POLICY:
            from .tempo_timeline import validate_source
            validate_source(source)
            validate_tempo_request(page(engraving),controls,source['tempo_timeline'])
            starts=[m for row in engraving['systems'] for m in row['measure_numbers']]
            for control in controls:
                if control['kind']!='tempo':continue
                if starts.count(control['anchor']['measure_index'])!=1:raise ValueError('TEMPO_PRESENTATION_ACTUAL_BAR_REQUIRED')
                tempo_projection(control,page(engraving))
        elif policies['tempo_presentation']['policy_id'] in {SYSTEM_TEMPO_POLICY,BAR_TEMPO_POLICY}:
            from .tempo_timeline import selected,validate_source,POLICY
            if not selected(source):raise ValueError('TEMPO_PRESENTATION_EXPLICIT_TIMELINE_REQUIRED')
            validate_source(source)
            validate_tempo_request(page(engraving),
                [{'measure_index':row['anchor']['measure_index']} for row in controls],source['tempo_timeline'])
            bar=policies['tempo_presentation']['policy_id']==BAR_TEMPO_POLICY
            if not bar and (len(controls)!=2 or source['tempo_timeline']!={'policy_id':POLICY}):
                raise ValueError('TEMPO_PRESENTATION_TWO_CONTROLS')
            starts=([m for row in engraving['systems'] for m in row['measure_numbers']] if bar else
                [r['measure_numbers'][0] for r in engraving['systems']])
            for control in controls:
                if starts.count(control['anchor']['measure_index'])!=1:
                    raise ValueError('TEMPO_PRESENTATION_ACTUAL_BAR_REQUIRED' if bar else
                        'TEMPO_PRESENTATION_ACTUAL_SYSTEM_START_REQUIRED')
                tempo_projection(control,page(engraving))
        else:
            if len(controls)!=1:raise ValueError('TEMPO_PRESENTATION_SINGLE_CONTROL')
            tempo_projection(controls[0],page(engraving))
    return {'marker':MARKER,'policies':policies,'source_semantic_sha256':canonical_sha256(source),
        'engraving_sha256':canonical_sha256(engraving),'font_id':engraving['font_id'],
        'view_id':(source.get('view_projection') or {}).get('view_id','full_score')}
