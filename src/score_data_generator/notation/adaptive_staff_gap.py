"""Explicit system-local piano spacing, independent of music and staff scale."""
from dataclasses import dataclass, field

POLICY = 'adaptive-staff-gap-v1'
BEAM_STAFF_POLICY = 'source-owned-beam-staff-joint-v2'
BEAM_DYNAMIC_STAFF_POLICY = 'source-owned-beam-and-dynamic-staff-v1'
BEAM_STAFF_POLICIES = (BEAM_STAFF_POLICY, BEAM_DYNAMIC_STAFF_POLICY)
# PageLayout.native_options has historically used (staff_gap_spaces or 5) * 2.
# The selected profile retains that style minimum and the existing staff unit.
MIN_GAP_STAFF_SPACES = 5.0
GRID_STAFF_SPACES = 0.5


@dataclass(frozen=True, slots=True)
class AdaptiveStaffGap:
    policy_id: str = POLICY
    beam_staff_policy: str | None = field(default=None, metadata={'omit_none': True})

    def validate(self):
        if type(self.policy_id) is not str or self.policy_id != POLICY:
            raise ValueError('ADAPTIVE_STAFF_GAP_POLICY')
        if self.beam_staff_policy is not None and self.beam_staff_policy not in BEAM_STAFF_POLICIES:
            raise ValueError('ADAPTIVE_STAFF_GAP_BEAM_STAFF_POLICY')

    def as_mapping(self):
        self.validate()
        return {'policy_id': self.policy_id, **({'beam_staff_policy': self.beam_staff_policy}
            if self.beam_staff_policy is not None else {})}

    @classmethod
    def from_mapping(cls, value):
        if (type(value) is not dict or set(value) - {'beam_staff_policy'} != {'policy_id'}
                or 'beam_staff_policy' in value and value['beam_staff_policy'] is None):
            raise ValueError('ADAPTIVE_STAFF_GAP_FIELDS')
        result = cls(**value)
        result.validate()
        return result


def normalize(value):
    return AdaptiveStaffGap.from_mapping(value).as_mapping()


def _page(engraving):
    return (engraving.get('page_layout') if isinstance(engraving, dict) else
        getattr(getattr(engraving, 'layout', None), 'page_layout', None))


def _page_selection(page):
    if isinstance(page, dict):
        return normalize(page['adaptive_staff_gap']) if 'adaptive_staff_gap' in page else None
    value = getattr(page, 'adaptive_staff_gap', None)
    return value.as_mapping() if type(value) is AdaptiveStaffGap else (
        None if value is None else normalize(value))


def selection(engraving):
    return _page_selection(_page(engraving))


def selected(engraving):
    return selection(engraving) is not None


def check_context(family, music):
    page = music.get('page_layout')
    if _page_selection(page) is None:
        return
    composition = music.get('composition')
    if (family != 'piano_grand_staff' or type(composition) is not dict
            or composition.get('policy_id') != 'composable-music-v1'):
        raise ValueError('ADAPTIVE_STAFF_GAP_COMPOSITION_SCOPE')
    if page.get('piano_engraving') != {'policy_id': 'piano-beam-clearance-v1'}:
        raise ValueError('ADAPTIVE_STAFF_GAP_CLEARANCE_REQUIRED')
    if 'staff_gap_spaces' in page:
        raise ValueError('ADAPTIVE_STAFF_GAP_FIXED_GAP_CONFLICT')


def validate_source(source):
    """Check actual source scope without requiring native or page geometry."""
    composition = source.get('composition', {})
    presentation = composition.get('resolved_presentation', {})
    if 'adaptive_staff_gap' not in presentation:
        return
    normalize(presentation['adaptive_staff_gap'])
    if presentation.get('piano_engraving') != {'policy_id': 'piano-beam-clearance-v1'}:
        raise ValueError('ADAPTIVE_STAFF_GAP_CLEARANCE_REQUIRED')
    parts, staves = source.get('parts', []), source.get('staves', [])
    if (composition.get('policy_id') != 'composable-music-v1'
            or source.get('family') != 'piano_grand_staff' or source.get('temporal_domain') is not None
            or type(parts) is not list or len(parts) != 1 or type(parts[0]) is not dict
            or parts[0].get('instrument_id') != 'piano' or type(staves) is not list or len(staves) != 2
            or any(type(staff) is not dict or staff.get('part_id') != parts[0].get('part_id')
                or staff.get('sound_kind') != 'pitched' for staff in staves)):
        raise ValueError('ADAPTIVE_STAFF_GAP_SOURCE_SCOPE')


def validate_binding(source, engraving):
    actual = selection(engraving)
    presentation = source.get('composition', {}).get('resolved_presentation', {})
    declared = (normalize(presentation['adaptive_staff_gap'])
        if 'adaptive_staff_gap' in presentation else None)
    if actual != declared:
        raise ValueError('ADAPTIVE_STAFF_GAP_SOURCE_BINDING')
    if actual is None:
        return
    validate_source(source)
    from .piano_engraving import validate_binding as validate_clearance
    validate_clearance(source, engraving)
    page = _page(engraving)
    if ('staff_gap_spaces' in page if isinstance(page, dict) else
            getattr(page, 'staff_gap_spaces', None) is not None):
        raise ValueError('ADAPTIVE_STAFF_GAP_FIXED_GAP_CONFLICT')
