"""Shared required/optional attachment ownership over actual source events.

Declarations exist before events; this owner only binds their existing music.
It never changes pitches, metrical time, instrument resources or performance.
"""
from fractions import Fraction

ALGORITHM = 'current-common-attachment-plan'


def selected(notation):
    return type(notation) is dict and 'occurrence_plan' in notation and 'expression_plan' in notation


def active_instrument(source, event):
    staff = next(s for s in source['staves'] if s['staff_id'] == event['semantic_staff_id'])
    part = next(p for p in source['parts'] if p['part_id'] == staff['part_id'])
    if source.get('ensemble_context'):
        from .ensemble_context import effective_instrument
        return effective_instrument(source['ensemble_context']['selection'], part['part_id'],
            event['measure_index'], Fraction(**event['onset']))
    return part


def expression_targets(notation):
    if selected(notation):
        from .expression_plan import context_targets
        plan = notation['expression_plan']
        return context_targets(plan['density'], plan['technique_targets'], policy=plan['policy_id'])
    from .planned_ottava import expression_targets as existing_targets
    return existing_targets(notation)


def check_selection(notation, *, measure_count=8):
    from .expression_plan import RESOURCE_CONTEXT, normalize_plan
    from .occurrences import normalize
    fields = {'policy', 'policy_id', 'targets', 'joints', 'spans', 'fingering', 'attachments',
        'expression_plan', 'occurrence_plan', 'symbol_plan'}
    if (not selected(notation) or set(notation) - fields
            or notation.get('policy', notation.get('policy_id')) != 'common-pitched-notation-v1'
            or notation.get('joints') or notation.get('spans') or notation.get('fingering')
            or notation.get('attachments') or type(notation['expression_plan']) is not dict
            or notation['expression_plan'].get('policy_id') != RESOURCE_CONTEXT):
        raise ValueError('ATTACHMENT_PLAN_SELECTION')
    plan = normalize_plan(notation['expression_plan'], measure_count=measure_count)
    occurrences = normalize(notation['occurrence_plan'], measure_count=measure_count)
    if any(row['id'].startswith('auto_symbol_') for row in occurrences['occurrences']):
        raise ValueError('ATTACHMENT_PLAN_RESERVED_OCCURRENCE_ID')
    targets = expression_targets(notation)
    normalize_plan(plan, targets, measure_count=measure_count)
    wanted = set(targets) | {row['target'] for row in occurrences['occurrences']}
    if (type(notation.get('targets')) is not list or any(type(t) is not str for t in notation['targets'])
            or len(notation['targets']) != len(set(notation['targets'])) or set(notation['targets']) != wanted):
        raise ValueError('ATTACHMENT_PLAN_TARGET_UNION')
    if 'symbol_plan' in notation:
        from .context_symbols import normalize as symbols
        symbols(notation['symbol_plan'])
    return occurrences


class Occupancy:
    """Finite leaf and interval claims; optional conflicts never displace required ones."""
    def __init__(self, source):
        self.events = {e['event_id']: e for e in source['events']}
        self.claims = {}
        self.spans = []
        self.identities = set()

    @staticmethod
    def _compatible(kind, previous, value):
        if value in previous:
            return False
        return (kind == 'articulation' and previous | {value} <= {'staccato', 'tenuto'}
            or kind == 'editorial' and len(previous) == 1 and 'notehead_parentheses' in previous | {value})

    def _commit(self, identity, kind, value, keys, span, *, required):
        conflict = identity in self.identities
        for key in keys:
            previous = self.claims.get((kind, key), set())
            if previous and not self._compatible(kind, previous, value):
                conflict = True
        if span is not None:
            voice, start, end = span
            conflict |= any(k == kind and v == voice and max(a, start) < min(b, end)
                for k, v, a, b in self.spans)
        if conflict:
            if required:
                raise ValueError('ATTACHMENT_PLAN_REQUIRED_CONFLICT:' + identity)
            return False
        self.identities.add(identity)
        for key in keys:
            self.claims.setdefault((kind, key), set()).add(value)
        if span is not None:
            self.spans.append((kind, *span))
        return True

    def control(self, control, *, required=True):
        members = control['event_ids']
        if not members or any(identity not in self.events for identity in members):
            raise ValueError('ATTACHMENT_PLAN_EVENT_OWNER')
        events = [self.events[identity] for identity in members]
        leaves = {n['note_id'] for event in events for n in event['notes']}
        if not set(control['note_ids']) <= leaves:
            raise ValueError('ATTACHMENT_PLAN_LEAF_OWNER')
        keys = set(control['note_ids']) or leaves or set(members)
        kind = 'tremolo' if control['kind'].startswith('tremolo_') else control['kind']
        span = None
        if len(events) == 2 and events[0]['voice_id'] == events[1]['voice_id']:
            at = lambda event: (event['measure_index'], Fraction(**event['onset']))
            start, end = map(at, events)
            if start < end:
                span = events[0]['voice_id'], start, end
                if kind in {'hairpin', 'pedal', 'glissando'}:
                    keys = set()  # Adjacent spans may share an endpoint.
        return self._commit(control['control_id'], kind, control['value'], keys, span, required=required)

    def grace(self, group, *, required=True):
        anchor = group['anchor_event_id']
        if anchor not in self.events or not self.events[anchor]['notes']:
            raise ValueError('ATTACHMENT_PLAN_GRACE_OWNER')
        return self._commit(group['group_id'], 'grace', group['placement'], {anchor}, None, required=required)


def required_occupancy(source):
    from .occurrences import resolve
    from .occurrence_grace import resolve as graces
    plan = source['musical_notation']['occurrence_plan']
    controls, groups = resolve(source, plan), graces(source, plan)
    occupied = Occupancy(source)
    for control in controls:
        occupied.control(control)
    for group in groups:
        occupied.grace(group)
    return occupied, controls, groups


def filter_expression_rows(source, rows):
    """The resource expression plan is optional; explicit occurrences stay required."""
    if not selected(source.get('musical_notation')):
        return rows, []
    occupied, _, _ = required_occupancy(source)
    kept, declined = [], []
    for row in rows:
        if occupied.control(row['control'], required=False):
            kept.append(row)
        else:
            declined.append(dict(origin='auto_expression', target=row['target'],
                occurrence_id=row['occurrence_id'], reason='required_or_prior_attachment_conflict'))
    return kept, declined


def resolve(source):
    if hasattr(source, 'as_mapping'):
        source = source.as_mapping()
    from .score_display import compact, compact_attachment_plan
    if compact(source):
        return compact_attachment_plan(source, resolve)
    declaration = source['musical_notation']
    normalized = check_selection(declaration, measure_count=len(source['measures']))
    if declaration['occurrence_plan'] != normalized:
        raise ValueError('ATTACHMENT_PLAN_NONCANONICAL_OCCURRENCES')
    _, explicit, groups = required_occupancy(source)
    from .expression_plan import resolve_plan, context_slurs
    # The expression owner returns its original candidates only for this
    # internal computation; all ordinary callers receive the same filtered set.
    candidates = resolve_plan(source, declaration['expression_plan'], _attachment_filter=False)
    expressions, declined = filter_expression_rows(source, candidates)
    from .context_symbols import resolve as symbols
    automatic = symbols(source)
    return dict(controls=[*[r['control'] for r in expressions], *explicit, *automatic['controls']],
        graces=[*groups, *automatic['graces']], slurs=context_slurs(source, declaration['expression_plan']),
        declined=[*declined, *automatic.get('declined', [])], opportunities=automatic['opportunities'])


def validate_source(source):
    if hasattr(source, 'as_mapping'):
        source = source.as_mapping()
    expected = resolve(source)
    if (source.get('notation_controls', []) != expected['controls']
            or source.get('grace_groups', []) != expected['graces']
            or [r for r in source['relations'] if r['kind'] == 'slur'] != expected['slurs']):
        raise ValueError('ATTACHMENT_PLAN_EXACT_SOURCE_REPLAY')
    return expected
