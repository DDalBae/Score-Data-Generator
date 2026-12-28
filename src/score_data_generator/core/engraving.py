"""One typed engraving plan, independent of score serialization versions."""
from __future__ import annotations
from dataclasses import dataclass
from .score import Score
from .layout import LayoutFeatures, NativeReadability, SystemLayout
from .layout_candidates import NativeLayoutV1
from .local_layout import NativeLocalVisualV1
from .grouped_layout import GroupedTimeLayoutV1
from .state_display import StateDisplayPolicy
from .temporal import TemporalDocument


@dataclass(frozen=True, slots=True)
class EngravingPlan:
    score_id: str
    semantic_sha256: str
    font_id: str
    font_family: str
    systems: tuple[SystemLayout, ...]
    profile: str = "modern_full_score_core_v1"
    page_width: int = 2100
    page_height: int = 2970
    last_system_justification: str = "force_full_width"
    layout: LayoutFeatures | None = None
    state_display: StateDisplayPolicy | None = None
    temporal_document: TemporalDocument | None = None
    @property
    def page_count(self):
        if self.temporal_document is not None:
            return max(w.page_number for w in self.temporal_document.windows)
        return max(system.page_number for system in self.systems)
    def as_mapping(self):
        from .engraving_codec import encode_engraving
        return encode_engraving(self)

    @classmethod
    def from_mapping(cls, value, score=None):
        from .engraving_codec import decode_engraving
        return decode_engraving(value, score)
    def _validate_order(self) -> None:
        if self.last_system_justification != "force_full_width":
            raise ValueError("UNSUPPORTED_ENGRAVING_PROFILE")
        if not self.font_id or not self.font_family or self.page_width <= 0 or self.page_height <= 0:
            raise ValueError("INVALID_ENGRAVING_RESOURCE_OR_DIMENSION")
        if not self.systems or self.systems[0].page_number != 1:
            raise ValueError("ENGRAVING_PAGE_ORDER_MISMATCH")
        if len({system.system_id for system in self.systems}) != len(self.systems):
            raise ValueError("DUPLICATE_ENGRAVING_SYSTEM_ID")
        if any(not system.system_id or not system.measure_numbers for system in self.systems):
            raise ValueError("EMPTY_ENGRAVING_SYSTEM")
        if tuple(s.number for s in self.systems) != tuple(range(1, len(self.systems) + 1)):
            raise ValueError("ENGRAVING_SYSTEM_ORDER_MISMATCH")
        if any(b.page_number - a.page_number not in {0, 1} for a, b in zip(self.systems, self.systems[1:])):
            raise ValueError("ENGRAVING_PAGE_ORDER_MISMATCH")

    def _validate_layout(self) -> None:
        if self.state_display is not None:
            if type(self.state_display) is not StateDisplayPolicy or self.layout is None:
                raise ValueError('STATE_DISPLAY_REQUIRES_EXPANDED_ENGRAVING')
            self.state_display.validate()
        # Reuse the common order/identity/dimension checks without admitting
        # an old wire profile as a new algorithm version.
        if self.layout is None:
            if self.profile != "modern_full_score_core_v1":
                raise ValueError("UNSUPPORTED_ENGRAVING_PROFILE")
            self._validate_order()
            return
        if type(self.layout) is not LayoutFeatures:
            raise ValueError("INVALID_LAYOUT_FEATURE_COMPONENT")
        if self.profile != "modern_full_score_core_v2" or self.layout_policy != "bounded_register_density_encoded_v2":
            raise ValueError("UNSUPPORTED_ENGRAVING_PROFILE")
        if type(self.engraving_seed) is not int or not 0 <= self.engraving_seed < 2**63:
            raise ValueError("INVALID_ENGRAVING_SEED")
        if self.native_readability is not None:
            if not isinstance(self.native_readability, NativeReadability):
                raise ValueError("INVALID_NATIVE_READABILITY_POLICY_TYPE")
            self.native_readability.validate()
        if self.native_layout is not None:
            if not isinstance(self.native_layout, NativeLayoutV1):
                raise ValueError("INVALID_NATIVE_LAYOUT_TYPE")
            self.native_layout.validate()
        if self.local_visual is not None:
            if not isinstance(self.local_visual, NativeLocalVisualV1):
                raise ValueError("INVALID_LOCAL_VISUAL_TYPE")
            self.local_visual.validate()
            if (self.native_layout is None or self.native_layout.candidate_id != self.local_visual.candidate_id
                    or self.native_layout.as_mapping()["policy_id"] != self.local_visual.policy_id):
                raise ValueError("LOCAL_VISUAL_LAYOUT_POLICY_BINDING_MISMATCH")
        if self.time_control_layout is not None:
            if not isinstance(self.time_control_layout, GroupedTimeLayoutV1):
                raise ValueError("INVALID_TIME_CONTROL_LAYOUT_TYPE")
            self.time_control_layout.validate()
        if self.layout.page_layout is not None:
            from .page_layout import PageLayout, FORMATS
            if type(self.layout.page_layout) is not PageLayout:
                raise ValueError("PAGE_LAYOUT_COMPONENT_TYPE")
            self.layout.page_layout.validate()
            if FORMATS[self.layout.page_layout.page_format] != (self.page_width, self.page_height):
                raise ValueError("PAGE_LAYOUT_DIMENSIONS")
        if self.layout_decision is not None:
            decision = self.layout_decision
            if decision.rule != "aligned_onsets_written_envelope_controls_v2" or decision.requested_measures_per_system not in {1, 2, 3, 4}:
                raise ValueError("UNSUPPORTED_LAYOUT_DECISION")
            if type(decision.selected_measures_per_system) is not int or not 1 <= decision.selected_measures_per_system <= decision.requested_measures_per_system:
                raise ValueError("INVALID_SEEDED_PACKING_CHOICE")
            dimensions = {"A4_portrait": (2100, 2970), "A3_portrait": (2970, 4200)}
            if dimensions.get(decision.page_format) != (self.page_width, self.page_height):
                raise ValueError("LAYOUT_FORMAT_DIMENSION_MISMATCH")
            if not decision.measure_columns or any(type(n) is not int or n < 1 for n in decision.measure_columns) or decision.max_system_columns < 1 or decision.max_page_vertical_units < 1:
                raise ValueError("INVALID_LAYOUT_DECISION_METRICS")
        self._validate_order()

    def validate(self, score: Score) -> None:
        if self.temporal_document is not None or score.temporal_domain is not None:
            from .temporal import validate_document
            validate_document(score, self)
            return
        self._validate_layout()
        page = self.layout.page_layout if self.layout is not None else None
        if getattr(page, 'tab_rest_placement', None) is not None:
            from score_data_generator.notation.tab_rest_placement import native_hints
            native_hints(score, self)
        presentation = getattr(getattr(score.musical, 'composition', None), 'resolved_presentation', None)
        if getattr(page, 'staff_clefs', None) != getattr(presentation, 'staff_clefs', None):
            raise ValueError('STAFF_CLEFS_ENGRAVING_BINDING')
        if (getattr(page, 'adaptive_staff_gap', None) is not None
                or getattr(presentation, 'adaptive_staff_gap', None) is not None):
            from score_data_generator.notation.adaptive_staff_gap import validate_binding
            validate_binding(score.as_mapping(), self)
        if (score.piano_display_plan is not None or getattr(page, 'piano_display', None) is not None
                or getattr(presentation, 'piano_display', None) is not None):
            from score_data_generator.notation.piano_display import validate_source
            source = score.as_mapping()
            validate_source(source)
            actual = page.piano_display.as_mapping() if page is not None and page.piano_display is not None else None
            declared = source.get('composition', {}).get('resolved_presentation', {}).get('piano_display')
            if (actual != declared or actual != source.get('piano_display_plan', {}).get('selection')
                    or self.state_display is None or self.state_display.policy_id != 'changed-axes-state-display-v1'):
                raise ValueError('PIANO_DISPLAY_ENGRAVING_BINDING')
        if (getattr(page, 'piano_engraving', None) is not None
                or getattr(presentation, 'piano_engraving', None) is not None):
            from score_data_generator.notation.piano_engraving import validate_binding
            validate_binding(score.as_mapping(), self)
        if score.fingering_plan is not None or (self.layout and self.layout.page_layout
                and self.layout.page_layout.fingering is not None):
            from score_data_generator.notation.fingering_plan import print_policy
            source = score.as_mapping()
            actual = (self.layout.page_layout.fingering.as_mapping()
                if self.layout and self.layout.page_layout and self.layout.page_layout.fingering is not None else None)
            declared = source.get('composition', {}).get('resolved_presentation', {}).get('fingering')
            if actual != declared:
                raise ValueError('FINGERING_PRINT_SOURCE_BINDING')
            print_policy(source, actual)
        if score.piano_hand_plan is not None or (self.layout and self.layout.page_layout
                and self.layout.page_layout.piano_hands is not None):
            from score_data_generator.notation.piano_hand_plan import print_policy
            source = score.as_mapping()
            actual = (self.layout.page_layout.piano_hands.as_mapping()
                if self.layout and self.layout.page_layout and self.layout.page_layout.piano_hands is not None else None)
            declared = source.get('composition', {}).get('resolved_presentation', {}).get('piano_hands')
            if actual != declared:
                raise ValueError('PIANO_HAND_PRINT_SOURCE_BINDING')
            print_policy(source, actual)
        from score_data_generator.notation.repeat_display import validate_layout
        validate_layout(score.as_mapping(), self)
        document = bool(self.layout and self.layout.page_layout and self.layout.page_layout.document_context)
        if document:
            from score_data_generator.notation.document_context import page_measures
            page_measures(self.as_mapping(), self.page_count)
        if self.layout and self.layout.page_layout:
            from score_data_generator.notation.document_presentation import selected, binding
            if selected(self):
                if self.page_count!=1 and not document:raise ValueError("DOCUMENT_PRESENTATION_ONE_PAGE_REQUIRED")
                binding(score,self)
        if self.layout and self.layout.page_layout and self.layout.page_layout.part_labels:
            if self.page_count != 1 and not document:
                raise ValueError("PART_LABELS_ONE_PAGE_REQUIRED")
            from score_data_generator.notation.part_labels import resolve_part_labels
            resolve_part_labels(self.layout.page_layout.part_labels, score)
        if self.layout and self.layout.page_layout and self.layout.page_layout.text_lanes:
            from score_data_generator.notation.text_lanes import source_control
            source_control(score.as_mapping())
            if self.page_count != 1 and not document:
                raise ValueError("TEXT_LANES_ONE_PAGE_REQUIRED")
        if self.score_id != score.score_id or self.semantic_sha256 != score.semantic_sha256:
            raise ValueError("ENGRAVING_SEMANTIC_BINDING_MISMATCH")
        flattened = tuple(m for system in self.systems for m in system.measure_numbers)
        if flattened != tuple(m.number for m in score.measures):
            raise ValueError("ENGRAVING_MEASURE_ORDER_MISMATCH")
        if score.musical_notation is not None and score.musical_notation.expression_plan is not None:
            from score_data_generator.notation.expression_plan import validate_system_breaks
            validate_system_breaks(score, self.systems, document_context=document)

    @property
    def repeat_display(self):
        return self.layout.page_layout.repeat_display if self.layout and self.layout.page_layout else None

    @property
    def engraving_seed(self):
        return self.layout.engraving_seed if self.layout else None
    @property
    def layout_policy(self):
        return self.layout.layout_policy if self.layout else None
    @property
    def layout_decision(self):
        return self.layout.layout_decision if self.layout else None
    @property
    def native_readability(self):
        return self.layout.native_readability if self.layout else None
    @property
    def native_layout(self):
        return self.layout.native_layout if self.layout else None
    @property
    def local_visual(self):
        return self.layout.local_visual if self.layout else None
    @property
    def time_control_layout(self):
        return self.layout.time_control_layout if self.layout else None
