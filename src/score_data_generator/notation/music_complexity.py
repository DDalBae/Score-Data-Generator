"""Conditional musical targets shared by public choice and material planning.

Categories are distributions over musical decisions, not stored scores or a
playability rating. Explicit difficulty remains the authority for the target.
Fine durations required by a declared metric or interaction remain exact.
"""
from dataclasses import dataclass
from fractions import Fraction


CATEGORY_WEIGHTS = (('simple', 30), ('balanced', 50), ('rich', 20))
DIFFICULTIES = {'simple': ('D1', 'D2'), 'balanced': ('D3',), 'rich': ('D4', 'D5')}


@dataclass(frozen=True, slots=True)
class ComplexityTarget:
    category: str
    rhythm_unit: int
    max_material_atoms: int
    max_auto_sections: int
    activity_domain: tuple[str, ...]
    response_domain: tuple[bool, ...]
    rotate_leader_domain: tuple[bool, ...]
    rest_domain: tuple[bool, ...]
    expression_domain: tuple[object, ...]

    @property
    def ordinary_minimum(self):
        return Fraction(1, self.rhythm_unit)


_TARGETS = {
    'D1': ComplexityTarget('simple', 4, 4, 3,
        ('spare', 'spare', 'punctuated'), (False, False, True),
        (False, False, True), (False, True, True), (False, False, 'sparse')),
    'D2': ComplexityTarget('simple', 8, 5, 4,
        ('spare', 'punctuated', 'punctuated', 'flow'), (False, True),
        (False, True), (False, False, True), (False, 'sparse', 'normal')),
    'D3': ComplexityTarget('balanced', 16, 8, 6,
        ('spare', 'flow', 'punctuated'), (False, True, True),
        (False, True, True), (False, False, True), (False, 'sparse', 'normal')),
    'D4': ComplexityTarget('rich', 16, 12, 8,
        ('spare', 'flow', 'flow', 'punctuated'), (False, True, True, True),
        (False, True, True), (False, False, False, True), (False, 'normal', 'rich')),
    'D5': ComplexityTarget('rich', 32, 16, 8,
        ('spare', 'flow', 'flow', 'punctuated'), (False, True, True, True),
        (False, True, True), (False, False, False, True), (False, 'normal', 'rich')),
}


def for_difficulty(grade):
    if type(grade) is not str or grade not in _TARGETS:
        raise ValueError('MUSIC_COMPLEXITY_DIFFICULTY')
    return _TARGETS[grade]


def category_for_difficulty(grade):
    return for_difficulty(grade).category
