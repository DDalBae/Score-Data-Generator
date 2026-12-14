"""Typed display-only overrides selected by an actual view, never an ID prefix."""
from copy import deepcopy
from dataclasses import dataclass

POLICY = 'view-page-components-v1'
COMPONENTS = frozenset(('part_label_display', 'tempo_presentation', 'slur_placement',
    'tab_presentation', 'tab_harmonic_placement', 'tab_tie_placement', 'tab_rest_placement', 'sustain_notation'))


@dataclass(frozen=True, slots=True)
class ViewPageComponents:
    rows: tuple

    @classmethod
    def from_mapping(cls, value):
        from .document_presentation import PartLabelDisplay, TempoPresentation
        from .slur_placement import SlurPlacement
        from .tab_presentation import TabPresentation
        from .tab_harmonic_placement import TabHarmonicPlacement
        from .tab_tie_placement import TabTiePlacement
        from .tab_rest_placement import TabRestPlacement
        from .sustain_carriers import SustainNotation
        types = dict(part_label_display=PartLabelDisplay, tempo_presentation=TempoPresentation,
            slur_placement=SlurPlacement, tab_presentation=TabPresentation,
            tab_harmonic_placement=TabHarmonicPlacement, tab_tie_placement=TabTiePlacement,
            tab_rest_placement=TabRestPlacement, sustain_notation=SustainNotation)
        if (type(value) is not dict or set(value) != {'policy_id', 'overrides'}
                or value['policy_id'] != POLICY or type(value['overrides']) is not list
                or not 1 <= len(value['overrides']) <= 8):
            raise ValueError('VIEW_PAGE_COMPONENTS_SELECTION')
        rows = []
        for row in value['overrides']:
            if (type(row) is not dict or set(row) != {'notation_representation', 'components'}
                    or row['notation_representation'] not in ('standard', 'tablature')
                    or type(row['components']) is not dict or not row['components']
                    or set(row['components']) - COMPONENTS):
                raise ValueError('VIEW_PAGE_COMPONENTS_FIELDS')
            if any(k.startswith('tab_') for k in row['components']) and row['notation_representation'] != 'tablature':
                raise ValueError('VIEW_PAGE_COMPONENTS_TAB_CONTEXT')
            canonical = {k:types[k].from_mapping(v).as_mapping() for k,v in row['components'].items()}
            rows.append(dict(notation_representation=row['notation_representation'],
                components={k:canonical[k] for k in row['components']}))
        return cls(tuple(rows))

    def as_mapping(self):
        return dict(policy_id=POLICY, overrides=deepcopy(list(self.rows)))


def apply_views(music, views):
    """Common request replay for planner and independent portable authority.

    A selected component overrides that component alone. All other explicit
    view page fields survive; omission preserves the exact historical wire.
    Unknown/unmatched selectors and duplicate component authority fail closed.
    """
    selection = music.get('views', {}).get('page_components')
    if selection is None:
        return views
    rules = ViewPageComponents.from_mapping(selection)
    result = deepcopy(views)
    used = set()
    for rule in rules.rows:
        matched = 0
        for view in result:
            representation = view.get('notation_representation', 'standard')
            if representation not in ('standard', 'tablature'):
                raise ValueError('VIEW_PAGE_COMPONENTS_REPRESENTATION')
            if representation != rule['notation_representation']:
                continue
            compact = (view.get('view_id') == view.get('kind') == 'compact_satb'
                and music.get('views', {}).get('compact_satb') is True and 'part_index' not in view
                and representation == 'standard' and set(rule['components']) == {'sustain_notation'})
            if not compact and (type(view.get('part_index')) is not int or view['part_index'] < 1
                    or view.get('kind', 'part') != 'part' or view.get('view_id') == 'full_score'):
                raise ValueError('VIEW_PAGE_COMPONENTS_VIEW_KIND')
            matched += 1
            for component in rule['components']:
                address = view['view_id'], component
                if address in used:
                    raise ValueError('VIEW_PAGE_COMPONENTS_DUAL_AUTHORITY')
                used.add(address)
            base = view.get('page_layout', music.get('page_layout'))
            if type(base) is not dict:
                raise ValueError('VIEW_PAGE_COMPONENTS_SOURCE_PAGE_REQUIRED')
            # The request/view owners validate the complete page policy. This
            # portable shared owner normalizes only the selected components;
            # it must not import the producer's typed Score/core path.
            view['page_layout'] = {**base, **deepcopy(rule['components'])}
        if not matched:
            raise ValueError('VIEW_PAGE_COMPONENTS_UNMATCHED')
    return result


def add_tab_selection(music, value):
    """Public presentation adapter; the component remains in the TAB owner."""
    from .tab_presentation import TabPresentation
    result = deepcopy(music)
    selection = TabPresentation.from_mapping(value).as_mapping()
    current = result['views'].get('page_components', dict(policy_id=POLICY, overrides=[]))
    result['views']['page_components'] = dict(policy_id=POLICY, overrides=[
        *current['overrides'], dict(notation_representation='tablature',
            components=dict(tab_presentation=selection))])
    return result
