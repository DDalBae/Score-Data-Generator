"""Explicit physical document partitions; no composition or native dependencies."""
from dataclasses import dataclass

POLICY = 'bounded-document-context-v1'
SOURCE_POLICY = 'bounded-document-context-v2'
LONG_POLICY = 'bounded-document-context-v3'
SOURCE_POLICIES = (SOURCE_POLICY, LONG_POLICY)
POLICIES = (POLICY, *SOURCE_POLICIES)


@dataclass(frozen=True, slots=True)
class DocumentContext:
    # candidate -> page -> system measure count. Order is execution authority.
    candidates: tuple[tuple[tuple[int, ...], ...], ...]
    policy_id: str = POLICY
    measure_count: int = 8

    def validate(self):
        allowed_measures = range(4, 129) if self.policy_id == LONG_POLICY else {8,16,32} if self.policy_id == SOURCE_POLICY else {8}
        maximum_pages = 16 if self.policy_id == LONG_POLICY else 6 if self.policy_id == SOURCE_POLICY else 3
        if (self.policy_id not in POLICIES or type(self.measure_count) is not int
                or self.measure_count not in allowed_measures
                or type(self.candidates) is not tuple or not 1 <= len(self.candidates) <= 4
                or any(type(c) is not tuple or not 1 <= len(c) <= maximum_pages
                    or any(type(p) is not tuple or not p or len(p) > 8
                        or any(type(n) is not int or not 1 <= n <= 6 for n in p) for p in c)
                    or sum(sum(p) for p in c) != self.measure_count for c in self.candidates)):
            raise ValueError('DOCUMENT_CONTEXT_PARTITIONS')
        if len(set(self.candidates)) != len(self.candidates) or len({len(c) for c in self.candidates}) != 1:
            raise ValueError('DOCUMENT_CONTEXT_DUPLICATE_OR_PAGE_COUNT')

    @property
    def page_count(self):
        self.validate()
        return len(self.candidates[0])

    def as_mapping(self):
        self.validate()
        return {'policy_id': self.policy_id, 'candidates': [[list(p) for p in c] for c in self.candidates],
            **({'measure_count':self.measure_count} if self.policy_id in SOURCE_POLICIES else {})}

    @classmethod
    def from_mapping(cls, value):
        if (type(value) is not dict or set(value) != ({'policy_id', 'candidates', 'measure_count'}
                    if value.get('policy_id') in SOURCE_POLICIES else {'policy_id', 'candidates'})
                or value['policy_id'] not in POLICIES or type(value['candidates']) is not list
                or any(type(c) is not list or any(type(p) is not list for p in c)
                    for c in value['candidates'])):
            raise ValueError('DOCUMENT_CONTEXT_FIELDS')
        result = cls(tuple(tuple(tuple(p) for p in c) for c in value['candidates']),
            value['policy_id'], value.get('measure_count',8))
        result.validate()
        return result


def physical_page_policy(source_policy, context):
    """Replace only the mutually exclusive physical partition authority."""
    from copy import deepcopy
    context = DocumentContext.from_mapping(context)
    result = deepcopy(source_policy)
    result.pop('fit_policy', None)
    result['systems_per_page'] = 0
    result['exact_breaks'] = []
    result['document_context'] = context.as_mapping()
    return result


def page_measures(engraving, page_no):
    """Return declared physical membership only for the explicit document mode.

    Absence in observed ink is never the authority for a missing symbol.
    Historical layouts return None and retain their existing checks.
    """
    value = (engraving or {}).get('page_layout', {}).get('document_context')
    if value is None:
        return None
    context = DocumentContext.from_mapping(value)
    if type(page_no) is not int or not 1 <= page_no <= context.page_count:
        raise ValueError('DOCUMENT_CONTEXT_PAGE_NUMBER')
    systems = engraving.get('systems', [])
    pages = [[] for _ in range(context.page_count)]
    numbers = []
    for system in systems:
        p = system.get('page_number')
        ns = system.get('measure_numbers')
        if type(p) is not int or not 1 <= p <= context.page_count or type(ns) is not list or not ns:
            raise ValueError('DOCUMENT_CONTEXT_ACTUAL_PARTITION')
        pages[p-1].append(len(ns))
        numbers.extend(ns)
    if numbers != list(range(1, context.measure_count+1)) or tuple(tuple(p) for p in pages) not in context.candidates:
        raise ValueError('DOCUMENT_CONTEXT_ACTUAL_PARTITION')
    if [s['page_number'] for s in systems] != sorted(s['page_number'] for s in systems):
        raise ValueError('DOCUMENT_CONTEXT_PAGE_ORDER')
    return {n for s in systems if s['page_number'] == page_no for n in s['measure_numbers']}


def printed_measure_starts(source, numbers, engraving=None):
    """Map original page/system coverage to actual complete MEI carriers."""
    if source is None:return list(numbers)
    if not source.get('view_projection') and not source.get('measure_repeats'):
        return list(numbers)
    from .repeat_display import printed_tokens
    tokens=[t['source_measure_numbers'] for t in printed_tokens(source,engraving)
        if set(t['source_measure_numbers']) & set(numbers)]
    if [n for token in tokens for n in token]!=list(numbers):
        raise ValueError('DOCUMENT_CONTEXT_SPLIT_PRINT_TOKEN')
    return [t[0] for t in tokens]
