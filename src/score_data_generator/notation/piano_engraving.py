"""Explicit piano clearance profile, independent of musical selection."""
from dataclasses import dataclass

POLICY = 'piano-beam-clearance-v1'
MIN_FREE_STEM_STAFF_SPACES = 1.0


@dataclass(frozen=True, slots=True)
class PianoEngraving:
    policy_id: str = POLICY

    def validate(self):
        if type(self.policy_id) is not str or self.policy_id != POLICY:
            raise ValueError('PIANO_ENGRAVING_POLICY')

    def as_mapping(self):
        self.validate()
        return {'policy_id': self.policy_id}

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {'policy_id'}:
            raise ValueError('PIANO_ENGRAVING_FIELDS')
        result = cls(**value)
        result.validate()
        return result


def normalize(value):
    return PianoEngraving.from_mapping(value).as_mapping()


def _page_selection(page):
    if isinstance(page, dict):
        return normalize(page['piano_engraving']) if 'piano_engraving' in page else None
    value = getattr(page, 'piano_engraving', None)
    return value.as_mapping() if type(value) is PianoEngraving else (
        None if value is None else normalize(value))


def selection(engraving):
    page = (engraving.get('page_layout') if isinstance(engraving, dict) else
        getattr(getattr(engraving, 'layout', None), 'page_layout', None))
    return _page_selection(page)


def selected(engraving):
    return selection(engraving) is not None


def check_context(family, music):
    if _page_selection(music.get('page_layout')) is None:
        return
    composition = music.get('composition')
    if (family != 'piano_grand_staff' or type(composition) is not dict
            or composition.get('policy_id') != 'composable-music-v1'):
        raise ValueError('PIANO_ENGRAVING_COMPOSITION_SCOPE')


def validate_binding(source, engraving):
    """Bind an explicit quality profile to its actual source and page policy."""
    actual = selection(engraving)
    presentation = source.get('composition', {}).get('resolved_presentation', {})
    declared = (normalize(presentation['piano_engraving'])
        if 'piano_engraving' in presentation else None)
    if actual != declared:
        raise ValueError('PIANO_ENGRAVING_SOURCE_BINDING')
    if actual is None:
        return
    parts, staves = source.get('parts', []), source.get('staves', [])
    if (source.get('family') != 'piano_grand_staff' or source.get('temporal_domain') is not None
            or len(parts) != 1 or parts[0].get('instrument_id') != 'piano'
            or len(staves) != 2 or any(s.get('part_id') != parts[0].get('part_id') for s in staves)):
        raise ValueError('PIANO_ENGRAVING_SOURCE_SCOPE')
