"""Explicit TAB spacing and carrier sizes, independent of sounding music."""
from dataclasses import dataclass
from fractions import Fraction

POLICY = 'balanced-tab-presentation-v1'
COMPACT_POLICY = 'compact-tab-presentation-v2'
FINAL_COMPACT_POLICY = 'compact-tab-final-carriers-v3'
COMPACT_POLICIES = (COMPACT_POLICY, FINAL_COMPACT_POLICY)


@dataclass(frozen=True, slots=True)
class TabPresentation:
    policy_id: str = POLICY
    line_gap_ratio: tuple[int, int] = (5, 4)

    def validate(self):
        if (self.policy_id not in (POLICY, *COMPACT_POLICIES) or type(self.line_gap_ratio) is not tuple
                or any(type(v) is not int for v in self.line_gap_ratio)
                or self.line_gap_ratio not in ((5, 4), (3, 2))):
            raise ValueError('TAB_PRESENTATION_SELECTION')

    def as_mapping(self):
        self.validate()
        return dict(policy_id=self.policy_id, line_gap_ratio=list(self.line_gap_ratio))

    @classmethod
    def from_mapping(cls, value):
        if (type(value) is not dict or set(value) != {'policy_id', 'line_gap_ratio'}
                or type(value['line_gap_ratio']) is not list):
            raise ValueError('TAB_PRESENTATION_FIELDS')
        result = cls(value['policy_id'], tuple(value['line_gap_ratio']))
        result.validate()
        return result


def shared_guitar_tuplet_lanes(source):
    """A fretted six-string TAB projection whose music used the common resource planner."""
    tab = source.get('tablature') or {}
    if tab.get('view_kind') != 'tablature':
        return False
    from .instrument_resources import ALGORITHM, selected
    strategy = source.get('composition_strategy') or {}
    setups = tab.get('setups', ())
    return (strategy.get('algorithm') == ALGORITHM and selected(strategy.get('selection'))
            and len(setups) == 1 and setups[0].get('instrument_id') == 'guitar'
            and len(setups[0].get('open_midi', ())) == 6
            and any(group.get('kind') == 'tuplet' for group in source.get('relations', ())))


def uses_tab_tuplet_lanes(source):
    """The same printed scope for placement, independent clean and child replay."""
    if (source.get('tablature') or {}).get('view_kind') != 'tablature':
        return False
    from .rule_sampling import POLICIES
    return (((source.get('score_variation') or {}).get('policy') or {}).get('policy_id') in POLICIES
            or shared_guitar_tuplet_lanes(source))


def printed_tuplet_selection(source):
    """Recover the chosen printed ratio or the common MEI writer's count-and-bracket default."""
    selection = (source.get('grammar_plan') or {}).get('policy', {}).get('tuplet_presentation')
    if selection is None and shared_guitar_tuplet_lanes(source):
        return {'number_format': 'number', 'bracket': 'visible', 'beam_subdivision': 0}
    return selection


def percentages(value):
    """Pinned TAB baseline is 7/4 staff size; do not change the page unit."""
    ratio = Fraction(*TabPresentation.from_mapping(value).line_gap_ratio)
    scale = ratio / Fraction(7, 4)
    def percent(number):
        return format(float(number * 100), '.8f').rstrip('0').rstrip('.') + '%'
    # The pinned native staff-size datatype uses integer percent. Supply the
    # nearest representable value rather than letting it truncate a decimal.
    staff_percent = (scale * 100 + Fraction(1, 2)).numerator // (scale * 100 + Fraction(1, 2)).denominator
    return dict(staff=str(staff_percent)+'%', fret=percent(1 / scale), text=percent(1 / ratio))


def compact_system_gap(engraving, raster_width):
    """Selected g0 uses the ordinary page unit, never the six-string gap.

    Actual carrier envelopes and per-page capacity still determine the rigid
    system positions. Omission and v1 retain their historical reservation.
    """
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    page = mapping.get('page_layout', {})
    value = page.get('tab_presentation')
    if value is None or TabPresentation.from_mapping(value).policy_id not in COMPACT_POLICIES:
        return None
    from math import isfinite
    width = mapping.get('page_width')
    if (type(width) not in (int, float) or not isfinite(width) or width <= 0
            or type(raster_width) not in (int, float) or not isfinite(raster_width) or raster_width <= 0):
        raise ValueError('TAB_PRESENTATION_SYSTEM_FRAME')
    return page['system_gap_spaces'][0] * 18 * raster_width / width


def generic_compact_limitations(source, engraving):
    """Pre-native limits of the generic whole-system receipt's stage frame.

    Existing composable/H3/text-lane routes keep their own contract. Static
    initial state, ordinary guitar marks and unchanged v1 are not rejected.
    """
    source = source.as_mapping() if hasattr(source, 'as_mapping') else source
    engraving = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    page = engraving.get('page_layout', {})
    selected = page.get('tab_presentation')
    if selected is None or TabPresentation.from_mapping(selected).policy_id not in COMPACT_POLICIES:
        return ()
    if selected['policy_id'] == FINAL_COMPACT_POLICY:
        # v3 runs after the common text/tempo/technique stages. Its exact
        # inverse supplies their original frame; final geometry is checked
        # again in extraction. It does not replace their own admission.
        return ()
    from .music_features import presentation_for_view
    from .structured_harmony import EXTENSIONS_POLICY
    if (presentation_for_view(source) is not None or 'text_lanes' in page
            or 'tempo_presentation' in page
            or (source.get('structured_harmony') or {}).get('policy', {}).get('policy_id') == EXTENSIONS_POLICY):
        return ()
    limits = []
    if ('technique_text' in page and (source.get('instrument_techniques') or {}).get('states')):
        limits.append('TECHNIQUE_TEXT_LATE_CARRIER')
    from .document_presentation import curve_selected
    if curve_selected(source) and source['tempo_timeline'].get('ramps'):
        limits.append('TEMPO_CURVE_LATE_ROOT_FRAGMENT')
    from .repeat_display import displayed_repeats
    if len(source.get('staves', ())) > 1 and any(
            row.get('unit_measures') == 2 for row in displayed_repeats(source, engraving)):
        limits.append('TWO_BAR_REPEAT_LATE_BOUNDARY')
    if engraving.get('state_display') is not None:
        from .state_display import previous_state, state_position, changed_axes
        from .metric_segments import selected as segmented
        for state in source.get('state_timeline', ()):
            prior = previous_state(source, state)
            if prior is None:
                continue
            _, onset = state_position(state)
            old, new = prior['key_fifths'], state['key_fifths']
            # Detect a cancellation corridor, not every key/state snapshot.
            cancellation = not onset and old != 0 and not (
                old * new > 0 and abs(new) >= abs(old))
            inline = bool(onset) and segmented(source) and bool(
                {'clef', 'meter'}.intersection(changed_axes(prior, state)))
            if cancellation or inline:
                limits.append('STATE_DISPLAY_LATE_CORRIDOR')
                break
    return tuple(limits)


def validate_generic_context(source, engraving):
    limits = generic_compact_limitations(source, engraving)
    if limits:
        raise ValueError('TAB_COMPACT_GENERIC_UNSUPPORTED:' + ','.join(limits))
