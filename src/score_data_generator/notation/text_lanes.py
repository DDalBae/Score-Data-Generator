"""Explicit initial tempo/harmony style, independent of music and native engines."""
from dataclasses import asdict, dataclass
from .ossia import complete_piano_view

POLICY = "tempo-above-harmony-v1"
COMPACT_POLICY = "compact-tempo-harmony-v1"
COMPACT_V2_POLICY = "compact-tempo-harmony-v2"
COMPACT_POLICIES = (COMPACT_POLICY, COMPACT_V2_POLICY)
ACTUAL_INPUT_CAPACITY = "actual-input-minimum-capacity-v1"


def presentation_staff_lines(source, staff_id):
    """Bind the tempo staff to its declared surface, including routed TAB."""
    if source is None:
        return 5
    strategy = (source.get('composition_strategy') or {}).get('selection', {})
    if (strategy.get('policy_id') in ('instrumental-section-strategy-v1',)
            and (source.get('tablature') or {}).get('view_kind') == 'tablature'):
        # This route has no rule-sampled score_variation. Reuse its exact
        # sole-guitar source/view join, not the functional chart topology.
        # The inverse binds original owners, events, setup and print tokens;
        # full musical validation remains at the existing source boundary.
        from score_data_generator.dataset.composition_strategy import _single_fretted_tab_source
        _single_fretted_tab_source(source, strategy)
        staff = next((s for s in source['staves'] if s['staff_id'] == staff_id), None)
        if (staff is None or staff['coordinate_policy'] != 'tablature_string_lines'
                or staff['line_count'] != 6):
            raise ValueError('TEXT_LANES_TAB_STAFF_BINDING')
        return staff['line_count']
    from .instrument_resources import selected as shared_selected
    mixed_parts = ((source.get('composition_strategy') or {}).get('topology', {}).get('parts', ())
        if shared_selected(strategy) else source.get('parts', ()))
    if (strategy.get('policy_id') in ('instrumental-section-strategy-v1',)
            and any(p.get('sound_kind') == 'unpitched' for p in mixed_parts)):
        # Nonfunctional v3 owns topology without rule_music variation. Keep
        # measured-reference one-line geometry; do not infer a unit from ink.
        return _strategy_mixed_staff_lines(source, staff_id, strategy)
    from .rule_music import instrumental_route
    route = instrumental_route(source, source.get('family'))
    if route is not None and route.policy_id == 'mixed-ensemble-capability-v1':
        from .part_rhythm import validate_topology
        validate_topology(source)
        staff = next((s for s in source['staves'] if s['staff_id'] == staff_id), None)
        if staff is None:
            raise ValueError('TEXT_LANES_MIXED_STAFF_BINDING')
        return staff['line_count']
    if (route is not None and route.logical_family == 'fretted_guitar'
            and (source.get('tablature') or {}).get('view_kind') == 'tablature'):
        from .part_rhythm import validate_topology
        validate_topology(source)
        staff = next((s for s in source['staves'] if s['staff_id'] == staff_id), None)
        if staff is None or staff['coordinate_policy'] != 'tablature_string_lines':
            raise ValueError('TEXT_LANES_TAB_STAFF_BINDING')
        return staff['line_count']
    return 5


def _strategy_mixed_staff_lines(source, staff_id, strategy):
    from .composition_strategy import normalize
    from .instrumentation import normalize_declaration
    normalize(strategy)
    declaration = normalize_declaration(source.get('instrumentation'))
    rows = declaration['parts']
    parts, staves, voices = source['parts'], source['staves'], source['voices']
    from .instrument_resources import selected as shared_selected, validate_parts
    shared = shared_selected(strategy)
    if shared:
        validate_parts(rows)
        if source.get('view_projection') is not None:
            view = source['view_projection']
            if (view.get('kind') != 'part_view' or view.get('selected_part_ids') != [p['part_id'] for p in parts]):
                raise ValueError('TEXT_LANES_STRATEGY_MIXED_TOPOLOGY')
            rows = [r for r in rows if r['part_id'] in view['selected_part_ids']]
    if (source.get('family') != 'ensemble_score_bounded'
            or not shared and source.get('view_projection') is not None
            or declaration != source['instrumentation']
            or not shared and [r['instrument_id'] for r in rows] !=
                ['flute', 'horn_f', 'violin', 'viola', 'cello', 'snare']
            or len(staves) != sum(2 if shared and r['instrument_id']=='piano' else 1 for r in rows)
            or len(voices) != len(staves)
            or [p['part_id'] for p in parts] != [r['part_id'] for r in rows]
            or len({s['staff_id'] for s in staves}) != len(staves)
            or len({v['voice_id'] for v in voices}) != len(voices)):
        raise ValueError('TEXT_LANES_STRATEGY_MIXED_TOPOLOGY')
    for row, part in zip(rows, parts, strict=True):
        local = [s for s in staves if s['part_id'] == part['part_id']]
        lanes = [v for v in voices if v['part_id'] == part['part_id']]
        kind = 'unpitched' if row['staff_type'] == 'unpitched' else 'pitched'
        coordinate = 'unpitched_display_steps' if kind == 'unpitched' else 'clef_diatonic_display_steps'
        expected_roles = [row['role'], 'bass'] if shared and row['instrument_id']=='piano' else [row['role']]
        if (len(local) != len(expected_roles) or len(lanes) != len(expected_roles)
                or part['instrument_id'] != row['instrument_id']
                or part['sound_kind'] != kind or part['role'] != row['role']
                or any(s['line_count'] != row['line_count'] or s['sound_kind'] != kind
                    or s['coordinate_policy'] != coordinate for s in local)
                or [v['semantic_staff_id'] for v in lanes] != [s['staff_id'] for s in local]
                or [v['role'] for v in lanes] != expected_roles):
            raise ValueError('TEXT_LANES_STRATEGY_MIXED_STAFF_BINDING')
    selected = [s for s in staves if s['staff_id'] == staff_id]
    if len(selected) != 1:
        raise ValueError('TEXT_LANES_STRATEGY_MIXED_STAFF_BINDING')
    return selected[0]['line_count']


@dataclass(frozen=True, slots=True)
class TextLanes:
    policy_id: str = POLICY
    minimum_gap_per_mille: int = 750
    horizontal_anchor: str = "initial_meter_or_music"

    def validate(self):
        if (self.policy_id != POLICY or type(self.minimum_gap_per_mille) is not int
                or self.minimum_gap_per_mille != 750
                or self.horizontal_anchor != "initial_meter_or_music"):
            raise ValueError("TEXT_LANES_POLICY")

    def as_mapping(self):
        self.validate()
        return asdict(self)

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict:
            raise ValueError("TEXT_LANES_FIELDS")
        if "policy_id" not in value:
            raise ValueError("TEXT_LANES_EXPLICIT_POLICY_REQUIRED")
        if value["policy_id"] in COMPACT_POLICIES:
            return CompactTextLanes.from_mapping(value)
        if not set(value) <= set(cls.__dataclass_fields__):
            raise ValueError("TEXT_LANES_FIELDS")
        result = cls(**value)
        result.validate()
        return result


@dataclass(frozen=True, slots=True)
class CompactTextLanes:
    """Closed, opt-in per-mille staff-space constraints for compact text rows.

    This is deliberately separate from TextLanes: its normalization must not
    change the historical tempo-above-harmony-v1 mapping or omitted requests.
    """

    policy_id: str = COMPACT_POLICY
    nominal_staff_gap_per_mille: int = 2000
    minimum_music_gap_per_mille: int = 750
    minimum_tempo_gap_per_mille: int = 750
    obstacle_horizontal_padding_per_mille: int = 500
    max_harmony_shift_spaces: int = 8
    max_tempo_shift_spaces: int = 12
    horizontal_anchor: str = "initial_meter_or_music"

    def validate(self):
        if (self.policy_id not in COMPACT_POLICIES or self.horizontal_anchor != "initial_meter_or_music"
                or any(type(getattr(self, key)) is not int or getattr(self, key) != expected
                    for key, expected in (("nominal_staff_gap_per_mille", 2000),
                        ("minimum_music_gap_per_mille", 750),
                        ("minimum_tempo_gap_per_mille", 750),
                        ("obstacle_horizontal_padding_per_mille", 500),
                        ("max_harmony_shift_spaces", 8),
                        ("max_tempo_shift_spaces", 12)))):
            raise ValueError("TEXT_LANES_POLICY")

    def as_mapping(self):
        self.validate()
        return asdict(self)

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or not set(value) <= set(cls.__dataclass_fields__):
            raise ValueError("TEXT_LANES_FIELDS")
        if "policy_id" not in value:
            raise ValueError("TEXT_LANES_EXPLICIT_POLICY_REQUIRED")
        result = cls(**value)
        result.validate()
        return result


def source_control(source, *, policy_id=None):
    """Bounded style eligibility; existing unstyled sources never call this."""
    from .music_features import presentation_for
    presentation = presentation_for(source)
    if presentation is not None:
        return _composable_source_control(source, presentation)
    if policy_id is not None and ("measure_repeats" in source
            or "beat_repeats" in source and policy_id != COMPACT_V2_POLICY):
        raise ValueError("TEXT_LANES_REPEAT_SCOPE")
    controls = source.get("time_controls", [])
    if (source.get("family") not in {"lead_sheet", "piano_grand_staff"}
            or not 4 <= len(source.get("measures", [])) <= 8
            or len(source.get("parts", [])) != 1
            or len(source.get("staves", [])) != (1 if source["family"] == "lead_sheet" else 2)
            or source.get("view_projection") is not None
            or len(controls) != 1 or not source.get("harmonies")):
        raise ValueError("TEXT_LANES_SOURCE_SCOPE")
    control = controls[0]
    anchor = control["anchor"]
    if (control["kind"] != "tempo" or control["scope"] != "global"
            or control["placement"] != "above" or not control["text"].strip()
            or control["metronome_bpm"] is None or anchor["measure_index"] != 1
            or anchor["onset"] != {"numerator": 0, "denominator": 1}
            or anchor["staff_id"] != source["staves"][0]["staff_id"]
            or anchor["part_id"] != source["parts"][0]["part_id"]):
        raise ValueError("TEXT_LANES_INITIAL_GLOBAL_TEMPO_REQUIRED")
    return control


def source_controls(source, *, policy_id=None):
    """Ordered selected controls; historical callers retain the first control."""
    first=source_control(source,policy_id=policy_id)
    from score_data_generator.core.navigation_plan import selected as navigation_selected
    if navigation_selected(source.get('navigation')):
        return [c for c in source['time_controls'] if c['kind'] == 'tempo']
    from .document_presentation import curve_selected
    if curve_selected(source):
        from .tempo_timeline import tempo_controls
        return tempo_controls(source)
    from .part_silence import selection,tempo_controls
    if selection(source) is not None:
        return tempo_controls(source)
    from .tempo_timeline import selected,validate_source
    if selected(source):
        validate_source(source)
        return list(source['time_controls'])
    return [first]


def section_owned_harmony_rows(source):
    """A mixed lead can print exact functional intervals and have silent chord rows."""
    strategy = source.get('composition_strategy') or {}
    authorities = {section['pitch_authority'] for section in strategy.get('sections', ())}
    return (source.get('family') == 'lead_sheet' and 'functional' in authorities
        and bool(authorities - {'functional'}))


def _composable_source_control(source, presentation):
    """The selected common presentation consumes an unchanged musical source."""
    strategy = source.get('composition_strategy') is not None
    if strategy:
        from score_data_generator.dataset.composition_strategy import validate_source
        validate_source(source)
        if presentation['harmony_display'] is not False:
            intervals = source['composition_strategy'].get('harmonic_intervals', ())
            harmonies = source.get('harmonies', ())
            if (source['family'] != 'lead_sheet' or not intervals or len(intervals) != len(harmonies)
                or not all(h['display'] is True for h in harmonies)):
                raise ValueError('STRATEGY_PRESENTATION_NO_HARMONY')
    from .meter_timeline import selected as grouped_meter_selected
    from .part_rhythm import selected as part_selected, validate_topology
    from .metric_rhythm import selected as metric_selected, rational_pickup
    metric = metric_selected(source)
    from .sectional_form import selected as form_selected, selected_v2 as form_v2
    form = form_selected(source)
    instrumental = part_selected(source) or metric and source.get('family') == 'ensemble_score_bounded'
    repeat_v2 = instrumental and source.get('measure_repeats',{}).get('policy',{}).get('policy_id') == 'previous-measure-repeat-v2'
    beat_v2 = source.get('beat_repeats',{}).get('policy',{}).get('policy_id') == 'previous-beat-repeat-v2'
    grouped = grouped_meter_selected(source) or instrumental
    family = source.get("family")
    topology = {"lead_sheet": (1, 1), "piano_vocal": (2, 3), "piano_grand_staff": (1, 2)}
    projected_hidden = False
    if instrumental:
        validate_topology(source)
        timed_harmony = (source.get('structured_harmony', {}).get('policy', {}).get('policy_id')
            == 'structured-harmony-timeline-v1')
        if presentation["harmony_display"] is not False and not timed_harmony:
            raise ValueError("COMPOSABLE_PART_PRESENTATION_HIDDEN_HARMONY_REQUIRED")
        projected_hidden = (timed_harmony
            and (source.get('view_projection') or {}).get('harmony_policy') == 'concert_symbols_hidden_on_transposing_written_part'
            and len(source['parts']) == 1 and source['parts'][0]['transposition_semitones'] != 0)
        # validate_topology has bound each selected subgroup to one source
        # staff/voice. A section's original part may therefore own two staves.
        topology["ensemble_score_bounded"] = (len(source["parts"]), len(source["staves"]))
    if not strategy and (family not in topology or not (9 <= len(source.get('measures', ())) <= 32 if rational_pickup(source)
                else 4 <= len(source.get('measures', ())) <= 128 if form_v2(source) else len(source.get("measures", ())) in {8,16,32}
                if form else 4 <= len(source.get("measures", ())) <= (32 if beat_v2 else 8))
            or (len(source.get("parts", ())), len(source.get("staves", ()))) != topology[family]
                or source.get("view_projection") is not None and not instrumental and not complete_piano_view(source)
            or 'measure_repeats' in source and not repeat_v2
            or 'beat_repeats' in source and not beat_v2 or 'meter_timeline' in source
            or not source.get("harmonies")
            or any(type(h.get("display")) is not bool or h["display"] != (False if projected_hidden else presentation["harmony_display"])
                for h in source["harmonies"])):
        raise ValueError("COMPOSABLE_PRESENTATION_SOURCE_SCOPE")
    if (presentation["harmony_display"] is False
            and presentation["harmony_display_selection"] != "explicit"):
        raise ValueError("COMPOSABLE_PRESENTATION_EXPLICIT_DISPLAY_OFF_REQUIRED")
    controls = source.get("time_controls", ())
    from .pedal_policy import POLICY_V2 as PEDAL_AXES, label_for as pedal_label
    pedal = source.get('pedal_timeline')
    if pedal is not None and pedal.get('policy_id') == PEDAL_AXES:
        # These source-owned directions are printed below the piano. They are
        # not extra global tempo authorities, and arbitrary expressions must
        # not be filtered along with them.
        labels = {a['control_id'] + '_label': a for a in pedal['actions']}
        carriers = [c for c in controls if c['control_id'] in labels]
        if len(carriers) != len(labels) or len({c['control_id'] for c in carriers}) != len(labels):
            raise ValueError('COMPOSABLE_PRESENTATION_PEDAL_CARRIER')
        for c in carriers:
            a = labels[c['control_id']]
            if (c['kind'] != 'expression' or c['scope'] != 'part' or c['placement'] != 'below'
                    or c['anchor'] != a['anchor'] or c['text'] != pedal_label(a)
                    or c['metronome_bpm'] is not None):
                raise ValueError('COMPOSABLE_PRESENTATION_PEDAL_CARRIER')
        controls = [c for c in controls if c['control_id'] not in labels]
    if (instrumental or strategy) and source.get('ensemble_context') is not None:
        from score_data_generator.dataset.ensemble_context import validate_source
        from .ensemble_context import context_labels
        validate_source(source)
        label_ids = {r['control_id'] for r in context_labels(source['ensemble_context'], source['staves'])}
        controls = [c for c in controls if c['control_id'] not in label_ids]
    shared_states = strategy and source['composition_strategy']['selection'].get('technique_state_plan') is not None
    if (instrumental or shared_states) and source.get("instrument_techniques") is not None:
        from .instrument_techniques import POLICY, POLICY_V2, state_text
        feature = source["instrument_techniques"]
        from .rule_music import instrumental_route
        route = instrumental_route(source, family)
        if feature.get("policy_id") not in ({POLICY, POLICY_V2} if route is not None else {POLICY}):
            raise ValueError("COMPOSABLE_PRESENTATION_TECHNIQUE_POLICY")
        if feature['policy_id'] == POLICY_V2:
            from score_data_generator.dataset.instrument_techniques import validate_technique_source
            validate_technique_source(source)
        vocabulary = state_text(feature['policy_id'])
        states = {s["control_id"]: s for s in feature["states"]}
        carriers = [c for c in controls if c["control_id"] in states]
        if len(carriers) != len(states):
            raise ValueError("COMPOSABLE_PRESENTATION_TECHNIQUE_CARRIER")
        for carrier in carriers:
            state = states[carrier["control_id"]]
            if (carrier["kind"] != "expression" or carrier["scope"] != "part"
                    or carrier["anchor"] != state["anchor"] or carrier["metronome_bpm"] is not None
                    or carrier["text"] != vocabulary.get((state["axis"], state["value"]))):
                raise ValueError("COMPOSABLE_PRESENTATION_TECHNIQUE_CARRIER")
        controls = [c for c in controls if c["control_id"] not in states]
    from score_data_generator.core.navigation_plan import selected as navigation_selected
    if navigation_selected(source.get('navigation')):
        from .metrical_visits import clock
        clock(source, [])  # Validate the explicit point-clock authority, without rendering.
        return next(c for c in controls if c['kind'] == 'tempo')
    from .tempo_timeline import selected,validate_source
    if selected(source):
        validate_source(source)
        from .document_presentation import curve_selected
        if curve_selected(source):
            from .tempo_timeline import tempo_controls
            return tempo_controls(source)[0]
        return controls[0]
    from .part_silence import selection,tempo_controls
    if instrumental and selection(source) is not None:
        controls=tempo_controls(source)[:1]
    if len(controls) != 1:
        raise ValueError("COMPOSABLE_PRESENTATION_INITIAL_GLOBAL_TEMPO_REQUIRED")
    control, staff = controls[0], source["staves"][0]
    anchor = control.get("anchor", {})
    if (control.get("kind") != "tempo" or control.get("scope") != "global"
            or control.get("placement") != "above" or type(control.get("text")) is not str
            or not control["text"].strip() or type(control.get("metronome_bpm")) is not int
            or control["metronome_bpm"] <= 0
            or type(control.get("beat_unit")) is not int or type(control.get("beat_dots")) is not int
            or (control["beat_unit"], control["beat_dots"]) not in ({(4, 0), (8, 0), (4, 1)} if grouped else {(4, 0)})
            or anchor.get("measure_index") != 1
            or anchor.get("onset") != {"numerator": 0, "denominator": 1}
            or anchor.get("staff_id") != staff["staff_id"]
            or anchor.get("part_id") != staff["part_id"]
            or staff["part_id"] != source["parts"][0]["part_id"] or staff.get("number") != 1):
        raise ValueError("COMPOSABLE_PRESENTATION_INITIAL_GLOBAL_TEMPO_REQUIRED")
    return control
