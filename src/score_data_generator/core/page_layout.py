"""Explicit printable-page policy; historical engraving omits this component."""
from dataclasses import asdict, dataclass
from score_data_generator.notation.text_lanes import CompactTextLanes, TextLanes
from score_data_generator.notation.part_labels import PartLabels
from score_data_generator.notation.document_presentation import PartLabelDisplay, TempoPresentation, TempoCurvePresentation
from score_data_generator.notation.page_fit_policy import FitPolicy
from score_data_generator.notation.technique_presentation import TechniqueText
from score_data_generator.notation.document_context import DocumentContext
from score_data_generator.notation.repeat_display import RepeatDisplay
from score_data_generator.notation.piano_hand_presentation import PianoHandLabels
from score_data_generator.notation.fingering_presentation import FingeringDisplay
from score_data_generator.notation.piano_engraving import PianoEngraving
from score_data_generator.notation.adaptive_staff_gap import AdaptiveStaffGap
from .piano_display import PianoDisplaySelection
from score_data_generator.notation.ossia import OssiaDisplay
from score_data_generator.notation.tab_presentation import TabPresentation
from score_data_generator.notation.slur_placement import SlurPlacement
from score_data_generator.notation.tab_harmonic_placement import TabHarmonicPlacement
from score_data_generator.notation.tab_tie_placement import TabTiePlacement
from score_data_generator.notation.tab_rest_placement import TabRestPlacement
from score_data_generator.notation.sustain_carriers import SustainNotation


POLICY = "printable-score-page-v1"
FORMATS = {"A4_portrait": (2100, 2970), "A3_portrait": (2970, 4200)}


def body_system_estimate(staves, *, page_format="A4_portrait", vocal=False, tablature=False, string_score=False, sticking=False, polyphony=False, harmony=False):
    """Conservative planning estimate; only final geometry can establish fill."""
    count = {1: 10, 2: 6, 3: 4, 4: 3}.get(staves, 2)
    if staves == 1 and (vocal or string_score or sticking or harmony):
        count = 8
    if staves == 1 and tablature:
        count = 6
    if polyphony:
        # Independent stem/rest lanes, sustained upper melody and phrase slurs
        # enlarge real system height; ordinary six-system piano clipped in the
        # first saved full-page probe. Do not shrink staff units to hide it.
        count = {2: 5, 3: 3}.get(staves, count)
    return min(16, int(count * (1.4 if page_format == "A3_portrait" else 1)))


@dataclass(frozen=True, slots=True)
class PageLayout:
    policy_id: str = POLICY
    profile: str = "full_printable"
    length_mode: str = "auto_phrase"
    page_format: str = "A4_portrait"
    margin_mm: int = 15
    minimum_staff_space_px: int = 5
    minimum_notehead_height_px: int = 3
    min_vertical_per_mille: int = 750
    max_gap_per_mille: int = 180
    max_measures: int = 128
    allow_partial_last_page: bool = False
    systems_per_page: int = 0
    system_gap_spaces: tuple[int, int] = (6, 18)
    staff_gap_spaces: int | None = None
    raster_scale: int | None = None
    max_vertical_justification_per_mille: int | None = None
    exact_breaks: tuple[tuple[int, ...], ...] = ()
    text_lanes: TextLanes | CompactTextLanes | None = None
    part_labels: PartLabels | None = None
    part_label_display: PartLabelDisplay | None = None
    tempo_presentation: TempoPresentation | None = None
    fit_policy: FitPolicy | None = None
    technique_text: TechniqueText | None = None
    document_context: DocumentContext | None = None
    tempo_curve_presentation: TempoCurvePresentation | None = None
    repeat_display: RepeatDisplay | None = None
    piano_hands: PianoHandLabels | None = None
    fingering: FingeringDisplay | None = None
    piano_engraving: PianoEngraving | None = None
    piano_display: PianoDisplaySelection | None = None
    adaptive_staff_gap: AdaptiveStaffGap | None = None
    ossia: OssiaDisplay | None = None
    tab_presentation: TabPresentation | None = None
    slur_placement: SlurPlacement | None = None
    tab_harmonic_placement: TabHarmonicPlacement | None = None
    tab_tie_placement: TabTiePlacement | None = None
    tab_rest_placement: TabRestPlacement | None = None
    sustain_notation: SustainNotation | None = None
    staffed_chord_symbols: bool | None = None
    staff_clefs: str | None = None

    def validate(self):
        if self.staff_clefs is not None:
            from score_data_generator.notation.register_reading import STAFF_CLEFS
            if self.staff_clefs != STAFF_CLEFS:
                raise ValueError('STAFF_CLEF_POLICY')
        if self.staffed_chord_symbols is not None and self.staffed_chord_symbols is not True:
            raise ValueError("STAFFED_CHORD_SYMBOLS_SELECTION")
        if self.sustain_notation is not None:
            if type(self.sustain_notation) is not SustainNotation:
                raise ValueError('SUSTAIN_NOTATION_COMPONENT_TYPE')
            self.sustain_notation.validate()
        if self.tab_rest_placement is not None:
            if type(self.tab_rest_placement) is not TabRestPlacement:
                raise ValueError('TAB_REST_PLACEMENT_COMPONENT_TYPE')
            self.tab_rest_placement.validate()
            if (self.profile, self.length_mode, self.page_format) != ('standard', 'fixed', 'A4_portrait'):
                raise ValueError('TAB_REST_PLACEMENT_PAGE_SCOPE')
        if self.tab_tie_placement is not None:
            if type(self.tab_tie_placement) is not TabTiePlacement:
                raise ValueError('TAB_TIE_PLACEMENT_COMPONENT_TYPE')
            self.tab_tie_placement.validate()
            if (self.profile, self.length_mode, self.page_format) != ('standard', 'fixed', 'A4_portrait'):
                raise ValueError('TAB_TIE_PLACEMENT_PAGE_SCOPE')
        if self.tab_harmonic_placement is not None:
            if type(self.tab_harmonic_placement) is not TabHarmonicPlacement:
                raise ValueError('TAB_HARMONIC_PLACEMENT_COMPONENT_TYPE')
            self.tab_harmonic_placement.validate()
            if (self.profile, self.length_mode, self.page_format) != ('standard', 'fixed', 'A4_portrait'):
                raise ValueError('TAB_HARMONIC_PLACEMENT_PAGE_SCOPE')
        if self.slur_placement is not None:
            if type(self.slur_placement) is not SlurPlacement:
                raise ValueError("SLUR_PLACEMENT_COMPONENT_TYPE")
            self.slur_placement.validate()
            if (self.profile, self.length_mode, self.page_format) != ("standard", "fixed", "A4_portrait"):
                raise ValueError("SLUR_PLACEMENT_PAGE_SCOPE")
        if self.tab_presentation is not None:
            if type(self.tab_presentation) is not TabPresentation:
                raise ValueError('TAB_PRESENTATION_COMPONENT_TYPE')
            self.tab_presentation.validate()
            if (self.profile, self.length_mode, self.page_format) != ('standard', 'fixed', 'A4_portrait'):
                raise ValueError('TAB_PRESENTATION_PAGE_SCOPE')
        if self.ossia is not None:
            if type(self.ossia) is not OssiaDisplay:
                raise ValueError('OSSIA_DISPLAY_COMPONENT_TYPE')
            self.ossia.validate()
        if self.adaptive_staff_gap is not None:
            if type(self.adaptive_staff_gap) is not AdaptiveStaffGap:
                raise ValueError('ADAPTIVE_STAFF_GAP_COMPONENT_TYPE')
            self.adaptive_staff_gap.validate()
            if self.piano_engraving is None:
                raise ValueError('ADAPTIVE_STAFF_GAP_CLEARANCE_REQUIRED')
            if self.staff_gap_spaces is not None:
                raise ValueError('ADAPTIVE_STAFF_GAP_FIXED_GAP_CONFLICT')
        if self.piano_display is not None:
            if type(self.piano_display) is not PianoDisplaySelection or self.piano_engraving is None:
                raise ValueError('PIANO_DISPLAY_COMPONENT_OR_CLEARANCE')
            self.piano_display.validate()
        if self.piano_engraving is not None:
            if type(self.piano_engraving) is not PianoEngraving:
                raise ValueError('PIANO_ENGRAVING_COMPONENT_TYPE')
            self.piano_engraving.validate()
            if (self.profile, self.length_mode, self.page_format) != ('standard', 'fixed', 'A4_portrait'):
                raise ValueError('PIANO_ENGRAVING_PAGE_SCOPE')
        if self.fingering is not None:
            if type(self.fingering) is not FingeringDisplay:
                raise ValueError('FINGERING_PRINT_COMPONENT_TYPE')
            self.fingering.validate()
            if (self.profile, self.length_mode, self.page_format) != ('standard', 'fixed', 'A4_portrait'):
                raise ValueError('FINGERING_PRINT_PAGE_SCOPE')
        if self.piano_hands is not None:
            if type(self.piano_hands) is not PianoHandLabels:
                raise ValueError('PIANO_HAND_PRINT_COMPONENT_TYPE')
            self.piano_hands.validate()
            if (self.profile, self.length_mode, self.page_format) != ('standard', 'fixed', 'A4_portrait'):
                raise ValueError('PIANO_HAND_PRINT_PAGE_SCOPE')
        if self.repeat_display is not None:
            if type(self.repeat_display) is not RepeatDisplay:
                raise ValueError('REPEAT_DISPLAY_COMPONENT_TYPE')
            self.repeat_display.validate()
            if (self.length_mode, self.page_format) != ('fixed', 'A4_portrait'):
                raise ValueError('REPEAT_DISPLAY_PAGE_SCOPE')
        if self.document_context is not None:
            if type(self.document_context) is not DocumentContext:
                raise ValueError('DOCUMENT_CONTEXT_COMPONENT_TYPE')
            self.document_context.validate()
            if self.fit_policy is not None or self.systems_per_page or self.exact_breaks:
                raise ValueError('DOCUMENT_CONTEXT_DOUBLE_AUTHORITY')
            if (self.profile,self.length_mode,self.page_format)!=('standard','fixed','A4_portrait'):
                raise ValueError('DOCUMENT_CONTEXT_PAGE_SCOPE')
        if self.technique_text is not None:
            if type(self.technique_text) is not TechniqueText:
                raise ValueError('TECHNIQUE_TEXT_COMPONENT_TYPE')
            self.technique_text.validate()
            if (self.profile,self.length_mode,self.page_format)!=('standard','fixed','A4_portrait'):
                raise ValueError('TECHNIQUE_TEXT_PAGE_SCOPE')
        if self.fit_policy is not None:
            if type(self.fit_policy) is not FitPolicy:raise ValueError('PAGE_FIT_COMPONENT_TYPE')
            self.fit_policy.validate()
            if self.systems_per_page or self.exact_breaks:raise ValueError('PAGE_FIT_DOUBLE_AUTHORITY')
            if (self.profile,self.length_mode,self.page_format)!=('standard','fixed','A4_portrait'):
                raise ValueError('PAGE_FIT_PAGE_SCOPE')
        for name, kind in (("part_label_display",PartLabelDisplay),("tempo_presentation",TempoPresentation),("tempo_curve_presentation",TempoCurvePresentation)):
            value=getattr(self,name)
            if value is not None:
                if type(value) is not kind:raise ValueError("DOCUMENT_PRESENTATION_COMPONENT_TYPE")
                value.validate()
                if self.profile!="standard" or self.length_mode!="fixed" or self.page_format!="A4_portrait":
                    raise ValueError("DOCUMENT_PRESENTATION_PAGE_SCOPE")
        if self.part_labels is not None:
            if type(self.part_labels) is not PartLabels:
                raise ValueError("PART_LABELS_COMPONENT_TYPE")
            self.part_labels.validate()
            if (self.profile != "standard" or self.length_mode != "fixed"
                    or self.page_format != "A4_portrait" or self.text_lanes is not None):
                raise ValueError("PART_LABELS_PAGE_SCOPE")
        if self.text_lanes is not None:
            if type(self.text_lanes) not in (TextLanes, CompactTextLanes):
                raise ValueError("TEXT_LANES_COMPONENT_TYPE")
            self.text_lanes.validate()
            if self.profile != "standard" or self.length_mode != "fixed":
                raise ValueError("TEXT_LANES_STANDARD_EXCERPT_REQUIRED")
        if (self.policy_id != POLICY or self.profile not in {"full_printable", "standard", "sparse_excerpt"}
                or self.length_mode not in {"fixed", "auto_phrase"} or self.page_format not in FORMATS):
            raise ValueError("PAGE_LAYOUT_POLICY")
        for key, lo, hi in (("margin_mm", 8, 25), ("minimum_staff_space_px", 4, 12),
                ("minimum_notehead_height_px", 2, 8), ("min_vertical_per_mille", 500, 950),
                ("max_gap_per_mille", 50, 250), ("max_measures", 4, 128), ("systems_per_page", 0, 16)):
            value = getattr(self, key)
            if type(value) is not int or not lo <= value <= hi:
                raise ValueError("PAGE_LAYOUT_BOUND:" + key)
        if (type(self.allow_partial_last_page) is not bool or type(self.system_gap_spaces) is not tuple
                or len(self.system_gap_spaces) != 2 or any(type(v) is not int for v in self.system_gap_spaces)
                or not 3 <= self.system_gap_spaces[0] <= self.system_gap_spaces[1] <= 24):
            raise ValueError("PAGE_LAYOUT_GAP_OR_LAST_PAGE")
        if self.staff_gap_spaces is not None and (type(self.staff_gap_spaces) is not int
                or not 3 <= self.staff_gap_spaces <= 12):
            raise ValueError("PAGE_LAYOUT_STAFF_GAP")
        if self.raster_scale is not None and (type(self.raster_scale) is not int
                or self.raster_scale not in {40, 60, 80}):
            raise ValueError("PAGE_LAYOUT_RASTER_SCALE")
        if self.max_vertical_justification_per_mille is not None and (
                type(self.max_vertical_justification_per_mille) is not int
                or not 0 <= self.max_vertical_justification_per_mille <= 200):
            raise ValueError("PAGE_LAYOUT_VERTICAL_JUSTIFICATION")
        if (type(self.exact_breaks) is not tuple or len(self.exact_breaks) > 4
                or any(type(p) is not tuple or not p or len(p) > 16
                    or any(type(n) is not int or not 1 <= n <= 6 for n in p) for p in self.exact_breaks)
                or self.exact_breaks and self.length_mode != "fixed"):
            raise ValueError("PAGE_LAYOUT_EXACT_BREAKS")

    def native_options(self):
        self.validate()
        # Real systems with fixed music are justified; measured gap and musical
        # band gates reject sparse content stretched across an empty page.
        margin = self.margin_mm * 10
        options = {"pageMarginTop": margin, "pageMarginBottom": margin,
            "pageMarginLeft": margin, "pageMarginRight": margin,
            "unit": 9.0, "scale": self.raster_scale or 40, "spacingStaff": (self.staff_gap_spaces or 5) * 2,
            "spacingSystem": self.system_gap_spaces[0] * 2,
            "justifyVertically": self.profile == "full_printable",
            "justificationStaff": 0.0, "justificationBraceGroup": 0.0,
            "justificationBracketGroup": 0.0, "justificationSystem": 1.0}
        if self.max_vertical_justification_per_mille is not None:
            options["justificationMaxVertical"] = self.max_vertical_justification_per_mille / 1000
        return options

    def as_mapping(self):
        self.validate()
        value = asdict(self)
        if self.staff_clefs is None:
            value.pop('staff_clefs')
        if self.staffed_chord_symbols is None:
            value.pop('staffed_chord_symbols')
        if self.sustain_notation is None:value.pop('sustain_notation')
        else:value['sustain_notation']=self.sustain_notation.as_mapping()
        if self.tab_rest_placement is None:value.pop('tab_rest_placement')
        else:value['tab_rest_placement']=self.tab_rest_placement.as_mapping()
        if self.tab_tie_placement is None:value.pop('tab_tie_placement')
        else:value['tab_tie_placement']=self.tab_tie_placement.as_mapping()
        if self.tab_harmonic_placement is None:value.pop('tab_harmonic_placement')
        else:value['tab_harmonic_placement']=self.tab_harmonic_placement.as_mapping()
        if self.slur_placement is None:value.pop("slur_placement")
        else:value["slur_placement"]=self.slur_placement.as_mapping()
        if self.tab_presentation is None:value.pop('tab_presentation')
        else:value['tab_presentation']=self.tab_presentation.as_mapping()
        if self.ossia is None:value.pop('ossia')
        else:value['ossia']=self.ossia.as_mapping()
        if self.adaptive_staff_gap is None:value.pop('adaptive_staff_gap')
        else:value['adaptive_staff_gap']=self.adaptive_staff_gap.as_mapping()
        if self.piano_display is None:value.pop('piano_display')
        else:value['piano_display']=self.piano_display.as_mapping()
        if self.piano_engraving is None:value.pop('piano_engraving')
        else:value['piano_engraving']=self.piano_engraving.as_mapping()
        if self.fingering is None:value.pop('fingering')
        else:value['fingering']=self.fingering.as_mapping()
        if self.piano_hands is None:value.pop('piano_hands')
        else:value['piano_hands']=self.piano_hands.as_mapping()
        if self.repeat_display is None:value.pop('repeat_display')
        else:value['repeat_display']=self.repeat_display.as_mapping()
        if self.document_context is None:value.pop('document_context')
        else:value['document_context']=self.document_context.as_mapping()
        if self.technique_text is None:value.pop('technique_text')
        else:value['technique_text']=self.technique_text.as_mapping()
        if self.fit_policy is None:value.pop('fit_policy')
        else:value['fit_policy']=self.fit_policy.as_mapping()
        for name in ("part_label_display","tempo_presentation","tempo_curve_presentation"):
            selected=getattr(self,name)
            if selected is None:value.pop(name)
            else:value[name]=selected.as_mapping()
        if self.text_lanes is None:
            value.pop("text_lanes")
        else:
            value["text_lanes"] = self.text_lanes.as_mapping()
        if self.part_labels is None:
            value.pop("part_labels")
        else:
            value["part_labels"] = self.part_labels.as_mapping()
        if self.staff_gap_spaces is None:
            value.pop("staff_gap_spaces")
        if self.raster_scale is None:
            value.pop("raster_scale")
        if self.max_vertical_justification_per_mille is None:
            value.pop("max_vertical_justification_per_mille")
        value["system_gap_spaces"] = list(self.system_gap_spaces)
        value["exact_breaks"] = [list(p) for p in self.exact_breaks]
        return value

    @classmethod
    def from_mapping(cls, value):
        fields = set(cls.__dataclass_fields__)
        if type(value) is not dict or not set(value) <= fields:
            raise ValueError("PAGE_LAYOUT_FIELDS")
        row = dict(value)
        if 'sustain_notation' in row:row['sustain_notation']=SustainNotation.from_mapping(row['sustain_notation'])
        if 'tab_rest_placement' in row:row['tab_rest_placement']=TabRestPlacement.from_mapping(row['tab_rest_placement'])
        if 'tab_tie_placement' in row:row['tab_tie_placement']=TabTiePlacement.from_mapping(row['tab_tie_placement'])
        if 'tab_harmonic_placement' in row:row['tab_harmonic_placement']=TabHarmonicPlacement.from_mapping(row['tab_harmonic_placement'])
        if "slur_placement" in row:row["slur_placement"]=SlurPlacement.from_mapping(row["slur_placement"])
        if 'tab_presentation' in row:row['tab_presentation']=TabPresentation.from_mapping(row['tab_presentation'])
        if 'ossia' in row:row['ossia']=OssiaDisplay.from_mapping(row['ossia'])
        if 'adaptive_staff_gap' in row:
            if 'staff_gap_spaces' in row:
                raise ValueError('ADAPTIVE_STAFF_GAP_FIXED_GAP_CONFLICT')
            row['adaptive_staff_gap'] = AdaptiveStaffGap.from_mapping(row['adaptive_staff_gap'])
        if 'piano_display' in row:row['piano_display']=PianoDisplaySelection.from_mapping(row['piano_display'])
        if 'piano_engraving' in row:row['piano_engraving']=PianoEngraving.from_mapping(row['piano_engraving'])
        if 'fingering' in row:row['fingering']=FingeringDisplay.from_mapping(row['fingering'])
        if 'piano_hands' in row:row['piano_hands']=PianoHandLabels.from_mapping(row['piano_hands'])
        if 'repeat_display' in row:row['repeat_display']=RepeatDisplay.from_mapping(row['repeat_display'])
        if 'document_context' in row:row['document_context']=DocumentContext.from_mapping(row['document_context'])
        if 'technique_text' in row:row['technique_text']=TechniqueText.from_mapping(row['technique_text'])
        if 'fit_policy' in row:row['fit_policy']=FitPolicy.from_mapping(row['fit_policy'])
        for name, kind in (("part_label_display",PartLabelDisplay),("tempo_presentation",TempoPresentation),("tempo_curve_presentation",TempoCurvePresentation)):
            if name in row:row[name]=kind.from_mapping(row[name])
        if "text_lanes" in row:
            row["text_lanes"] = TextLanes.from_mapping(row["text_lanes"])
        if "part_labels" in row:
            row["part_labels"] = PartLabels.from_mapping(row["part_labels"])
        for key in ("system_gap_spaces", "exact_breaks"):
            if key in row and type(row[key]) is not list:
                raise ValueError("PAGE_LAYOUT_LIST:" + key)
        if "system_gap_spaces" in row:
            row["system_gap_spaces"] = tuple(row["system_gap_spaces"])
        if "exact_breaks" in row:
            if any(type(p) is not list for p in row["exact_breaks"]):
                raise ValueError("PAGE_LAYOUT_EXACT_BREAKS")
            row["exact_breaks"] = tuple(tuple(p) for p in row["exact_breaks"])
        result = cls(**row)
        result.validate()
        return result
