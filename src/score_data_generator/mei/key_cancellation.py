"""Explicit key-change cancellation for the pinned Verovio 6.2.1 serializer.

These are real MEI keySig/keyAccid objects derived only from semantic states.
The changed scoreDef's automatic key display is suppressed; one layer emits
the cancelled old pitches followed immediately by the complete new signature.
No metrical event occurs between them. The second signature restores native
state, so later systems repeat the new key, never the cancellation naturals.

MEI 5 keyAccid supports explicit pname/oct/accid. Pinned native implementation:
https://raw.githubusercontent.com/rism-digital/verovio/version-6.2.1/src/view_element.cpp
https://raw.githubusercontent.com/rism-digital/verovio/version-6.2.1/src/keyaccid.cpp
https://raw.githubusercontent.com/rism-digital/verovio/version-6.2.1/src/keysig.cpp
The old Core-v1 and frozen compatibility serialization paths remain unchanged.
"""
from __future__ import annotations


def cancellation_steps(old_fifths: int, new_fifths: int) -> tuple[str, ...]:
    if any(type(n) is not int or not -7 <= n <= 7 for n in (old_fifths, new_fifths)):
        raise ValueError("INVALID_CANCELLATION_KEY_FIFTHS")
    if old_fifths == 0 or old_fifths * new_fifths > 0 and abs(new_fifths) >= abs(old_fifths):
        return ()
    start = abs(new_fifths) if old_fifths * new_fifths > 0 else 0
    order = "fcgdaeb" if old_fifths > 0 else "beadgcf"
    return tuple(order[start:abs(old_fifths)])


def previous_state(score, state):
    return max((s for s in score.state_timeline if s.staff_id == state.staff_id
        and (s.measure_index, s.onset) < (state.measure_index, state.onset)),
        key=lambda s: (s.measure_index, s.onset))


def cancellation_for_state(score, state) -> tuple[str, ...]:
    if not hasattr(state, "key_mode") or state.measure_index == 1 or state.onset:
        return ()
    return cancellation_steps(previous_state(score, state).key_fifths, state.key_fifths)


def cancellation_octave(step: str, old_fifths: int, shape: str, line: int) -> int:
    # Conventional seven-step register windows for clefs supported by the
    # common model. Naturals need the OLD sharp/flat register; native defaults
    # for an unqualified natural otherwise use the flat register even when
    # cancelling a sharp (e.g. treble F#5 must become F-natural5, not F4).
    windows = {("G", 1): (31, 33), ("G", 2): (31, 33),
        ("G", 3): (28, 28), ("G", 4): (26, 28), ("G", 5): (24, 26),
        ("C", 1): (28, 28), ("C", 2): (26, 28), ("C", 3): (24, 26),
        ("C", 4): (24, 24), ("C", 5): (21, 21),
        ("F", 1): (19, 19), ("F", 2): (19, 19), ("F", 3): (21, 21),
        ("F", 4): (17, 19), ("F", 5): (19, 19)}
    if step not in tuple("cdefgab") or (shape, line) not in windows or not old_fifths:
        raise ValueError("UNSUPPORTED_CANCELLATION_PITCH_OR_CLEF")
    lower = windows[(shape, line)][int(old_fifths > 0)]
    diatonic = lower + ("cdefgab".index(step) - lower) % 7
    return diatonic // 7


def emit_cancellation(layer, score, state, node, *, courtesy=False):
    steps = cancellation_for_state(score, state)
    if not steps:
        return
    old = previous_state(score, state).key_fifths
    suffix = "_courtesy_cancellation" if courtesy else "_cancellation"
    identity = state.state_id + suffix
    from score_data_generator.core.navigation_plan import selected as navigation_selected
    prior = previous_state(score, state)
    if (courtesy and navigation_selected(score.navigation)
            and (prior.clef_shape, prior.clef_line) != (state.clef_shape, state.clef_line)):
        # The pair is in the old bar's layer, before the following scoreDef.
        # Carry its destination clef without printing a second courtesy clef.
        # The normal native scoreDef still owns the visible clef and new header.
        node(layer, 'clef', state.state_id + '_courtesy_key_clef',
            {'shape': state.clef_shape, 'line': state.clef_line, 'visible': 'false',
             'type': 'courtesy-key-context', 'corresp': '#' + state.state_id})
    signature = node(layer, "keySig", identity)
    for step in steps:
        node(signature, "keyAccid", identity + "_" + step,
            {"pname": step, "oct": cancellation_octave(step, old, state.clef_shape, state.clef_line), "accid": "n"})
    target = str(abs(state.key_fifths)) + ("s" if state.key_fifths > 0 else "f") if state.key_fifths else "0"
    node(layer, "keySig", identity + "_restore",
        {"sig": target, "mode": state.key_mode, "visible": "true" if state.key_fifths else "false"})


def emit_destination(definition, score, state, node):
    """Declare the destination once; an explicit layer pair owns cancellation.

    The pinned native does not produce the required naturals from cancelaccid
    for this state path. A hidden automatic signature prevents duplicate new
    key ink while the real layer pair restores visible state for later systems.
    No KeyAccid children are mixed with @sig on the same object.
    """
    target = str(abs(state.key_fifths)) + ('s' if state.key_fifths > 0 else 'f') if state.key_fifths else '0'
    if cancellation_for_state(score, state):
        return node(definition, 'keySig', state.state_id + '_automatic_key_suppressed',
            {'sig': target, 'mode': state.key_mode, 'visible': 'false'})
    return node(definition, 'keySig', state.state_id + '_key',
        {'sig': target, 'mode': getattr(state, 'key_mode', None), 'cancelaccid': 'before'})
