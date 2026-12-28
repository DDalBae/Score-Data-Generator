"""Musical phrase choices shared by tonal and resource-based expression plans."""
from .selection_law import draw, laws_for


LEVELS = ('pp', 'p', 'mp', 'mf', 'f', 'ff')
LEVEL_TARGETS = frozenset('dynamic:' + level for level in LEVELS)


def choose_touch(law, address, duration, pressure, *, lifted=False,
                 separated=False, available=()):
    """Choose one articulation, or no attack mark, in an admitted vocabulary.

    Only a genuine short or detached gesture admits a short release. Strength
    favours a particular accent, never creates an attack or a pause. Free
    selection is uniform over the distinct eligible meanings, including none.
    """
    from fractions import Fraction
    options = {None: 1, 'tenuto': -4 if pressure < 0 else 3,
               'accent': -4 if lifted or pressure > 0 else 2}
    if duration is not None and duration <= Fraction(1, 4):
        options['staccato'] = -3 if separated or duration <= Fraction(1, 8) else 2
    if 'articulation:marcato' in available and (pressure >= 2 or lifted):
        options['marcato'] = -3 if pressure >= 2 else 1
    if (duration is not None and 'articulation:staccatissimo' in available and separated
            and duration <= Fraction(1, 8)):
        options['staccatissimo'] = -1
    return draw(law, address, tuple(options), costs=tuple(options.values()))



def occurrence_notation(marks, count):
    """Use the portable attachment contract for a selected set of real gestures."""
    from .occurrences import POLICY, normalize
    targets = sorted({mark['target'] for mark in marks})
    return dict(policy='common-pitched-notation-v1', targets=targets,
        joints=[], spans=[], fingering=None, attachments={},
        occurrence_plan=normalize(dict(policy_id=POLICY,occurrences=marks),
                                  targets,measure_count=count))


def sustained_marks(selection):
    """Place the melodic arc around the actual run, not a fixed bar number."""
    from .rule_music import sections, cross_staff_run
    from .rule_sampling import address, choose
    from .phrase_variation import gesture_form, rapid_window
    phrases = sections(selection, 'sustained', 8)
    start, end = rapid_window(selection, gesture_form(selection), phrases)
    key = address(selection, 'expression', 'rapid_phrase')

    def attack(bar):
        return dict(part_id='part_1', voice_role='melody', measure_index=bar,
                    event_selector='pitched_attack', index=0)

    # Anchor only fresh notes. Partial ties keep their held leaves and
    # the running accompaniment never changes its cross-staff geometry.
    rising = choose([*key,'shape'], (True,False),
                    weights=(3,1) if start > 1 else (1,3))
    first = max(1, start-1) if rising else min(end,7)
    last = max(first+1, start) if rising else min(8,end+1)
    level = choose([*key,'arrival'], ('mf','f','ff') if rising else ('p','mp','pp'))
    # A cross-staff beam can span the entire gap. Keep the upper melody's
    # automatic dynamic and wedge together outside that corridor. Explicit
    # occurrence requests never call this planner.
    side = 'above' if cross_staff_run(selection) else 'below'
    marks = [dict(id='run_level', target='dynamic:'+level,
                  placement=side,anchors=[attack(last)])]
    if choose([*key,'direction'], (True,False), weights=(3,1)):
        marks.append(dict(id='run_arc',target='hairpin:'+('cres' if rising else 'dim'),
                   placement=side,attachment='span',anchors=[attack(first),attack(last)]))
    touch = choose_touch('context_weighted', [*key,'touch'], None, 2 if rising else -2,
                         available={'articulation:marcato'})
    if touch:
        marks.append(dict(id='run_focus',target='articulation:'+touch,anchors=[attack(start)]))
    if first > 2:
        entry = choose([*key,'opening'],('mp','p') if rising else ('mf','f'))
        marks.append(dict(id='initial_level',target='dynamic:'+entry,
                          placement=side,anchors=[attack(1)]))
    return occurrence_notation(marks, 8)


def phrase_level(law, address, center, previous=None):
    """Weight dynamic distance and contrast without restricting a free draw."""
    return draw(law, address, LEVELS, costs=[
        3 * abs(LEVELS.index(center) - i) + 3 * int(level == previous)
        for i, level in enumerate(LEVELS)])


def optional_mark(strategy, density, episode, kind, *, emphasis=0):
    """Independent omission per phrase & attachment, with one law per phrase."""
    seed = strategy['component_seed']
    mode = strategy['selection'].get('selection_mode') or 'context_weighted'
    law, = laws_for(mode, seed, 'phrase_marks', (episode,))
    pressure = {'sparse': -10, 'normal': -3, 'rich': 5}[density] + emphasis
    return draw(law, ['phrase_marks', seed, episode, kind], (False, True),
                costs=(pressure, 0))
