"""Portable phrase choices and exact cell arithmetic, independent of events."""
from copy import deepcopy
from fractions import Fraction
import hashlib

POLICY = "phrase-variation-v1"
PIANO_POLICY = "sustained-piano-polyphony-v3"
FORMS = ("statement_contrast_return", "build_release")


def require(ok, code):
    if not ok:
        raise ValueError("PHRASE_VARIATION_" + code)


def normalize(value):
    require(type(value) is dict and set(value) == {"policy_id", "form", "variation_seed"}, "SELECTION_FIELDS")
    require(value["policy_id"] == POLICY and type(value["form"]) is str and value["form"] in FORMS
        and type(value["variation_seed"]) is int and 0 <= value["variation_seed"] <= 2**32 - 1, "SELECTION_VALUE")
    return deepcopy(value)


def selected(value):
    if not isinstance(value, dict):
        return False
    grammar = value.get("grammar", value.get("grammar_plan", {}).get("policy", {}))
    return isinstance(grammar, dict) and "phrase_variation" in grammar


def resolve(source_seed, selection, *, controlled=None):
    """Choose the bounded form once from its musical component stream."""
    selection = normalize(selection)
    require(type(source_seed) is int and source_seed >= 0, "SOURCE_SEED")
    def choose(name, count):
        value = f"{source_seed}:{POLICY}:{selection['form']}:{selection['variation_seed']}:{name}"
        return int.from_bytes(hashlib.sha256(value.encode("ascii")).digest()[:8], "big") % count
    shift = choose("rhythm", 3)
    variants = [(shift + n) % 3 for n in range(3)]
    if selection["form"] == "statement_contrast_return":
        boundaries = ((1, 2, "statement", None, "original"),
            (3, 4, "varied_answer", 0, "sequence"),
            (5, 6, "contrast", 0, "inversion"),
            (7, 8, "varied_return_cadence", 0, "original" if choose("return", 2) == 0 else "retrograde"))
        melody = [0, 1, 1, 2, 2, 0, 0, 1]
        motion = [1, 0, 1, 2, 2, 1, 1, 0]
        windows = [(3, 4)]
        if choose("second_window", 2):
            windows.append((5, 5))
    else:
        boundaries = ((1, 3, "statement", None, "original"),
            (4, 5, "build", 0, "sequence"),
            (6, 8, "release_return", 0, "original" if choose("return", 2) == 0 else "retrograde"))
        melody = [0, 1, 2, 1, 2, 0, 2, 0]
        motion = [1, 2, 0, 1, 2, 0, 2, 0]
        windows = [(4, 5)]
    sections = [dict(start_measure=a, end_measure=b, function=f, reference_section=r,
        transform=t, rhythm_variant=variants[i % 3]) for i, (a, b, f, r, t) in enumerate(boundaries)]
    grace = None if choose("grace_selected", 2) == 0 else boundaries[choose("grace_section", len(boundaries))][0]
    result = dict(policy_id=POLICY, source_seed=source_seed, form=selection["form"],
        variation_seed=selection["variation_seed"], sections=sections,
        rapid_windows=[dict(start_measure=a, end_measure=b) for a, b in windows],
        grace_measure=grace, burst_measure=windows[0][1],
        melody_variants=[variants[n] for n in melody], motion_variants=motion,
        bass_variants=[0, 1, 0, 1, 0, 2, 0, 1], inner_variants=[1, 0, 2, 0, 1, 0, 1, 0])
    if controlled is not None:
        from .score_variation import stream
        length=1+stream(controlled,'sustained',8,'activity','rapid_length')%3
        start=1+stream(controlled,'sustained',8,'activity','rapid_start')%(9-length)
        result['rapid_windows']=[{'start_measure':start,'end_measure':start+length-1}]
        result['burst_measure']=start+length-1
        for axis in ('melody','motion','bass','inner'):
            result[axis+'_variants']=[stream(controlled,'sustained',8,'rhythm',axis,bar)%3 for bar in range(1,9)]
        from .rule_sampling import selected as rule_selected, address, choose as weighted
        if rule_selected(controlled):
            from .rule_music import sections
            from .form_variation import reference
            s = controlled.get('policy', controlled)
            result['sections'] = [dict(start_measure=row['start_measure'],
                end_measure=row['start_measure']+row['measure_count']-1,
                function=row['function'], reference_section=reference(s['form']['kind'], i),
                transform='original' if i == 0 or row['function'] == 'return' else
                    weighted(address(s, 'motive', 'phrase_transform', i), ('sequence', 'inversion', 'retrograde')),
                rhythm_variant=stream(s, 'sustained', 8, 'rhythm', 'section', i)%3)
                for i, row in enumerate(sections(s, 'sustained', 8))]
    return result


def rapid(plan, number):
    return any(row["start_measure"] <= number <= row["end_measure"] for row in plan["rapid_windows"])


def _cell(base, count=1, *, dots=0, ratio=None, rest=False, beam=False):
    return (tuple((base, dots, ratio) for _ in range(count)), (0,) if rest else (), beam and count > 1)


def cell_duration(cell):
    return sum((sum((Fraction(1, base * 2**i) for i in range(dots + 1)), Fraction(0))
        * (Fraction(ratio[1], ratio[0]) if ratio else 1) for base, dots, ratio in cell[0]), Fraction(0))


def planned_cells(role, number, meter, policy, plan, *, target=None, controlled=None):
    """Complete-bar cells; later callers may slice only at cell boundaries."""
    from .rule_sampling import selected as rule_selected
    meter = tuple(meter)
    require(role in {"melody", "arpeggio", "bass", "inner"} and 1 <= number <= 8
        and meter in {(3, 4), (4, 4), (6, 8)}, "PIANO_CELL_SCOPE")
    compound = meter == (6, 8)
    count, span = (2, Fraction(3, 8)) if compound else (meter[0], Fraction(1, 4))
    variant = plan[("motion" if role == "arpeggio" else role) + "_variants"][number - 1]
    is_fast = role == "arpeggio" and rapid(plan, number)
    target_set = set(target if isinstance(target, tuple) else [target] if target else [])
    require(not target_set or role == "melody" and target_set == {"rhythm:tuplet_3_2"}, "PIANO_REQUIRED_PACKET")
    cells = []
    for group in range(count):
        if group == 0 and target_set:
            cells.append(_cell(8, 3, ratio=(3, 2), beam=True))
            if compound:
                cells.append(_cell(8))
        elif is_fast:
            if policy["climax_64"] and number == plan["burst_measure"] and group == 0:
                # Exactly one quarter-or-eighth burst for the entire excerpt.
                burst = Fraction(1, 8) if compound or meter == (3, 4) else Fraction(1, 4)
                cells.append(_cell(64, int(burst * 64), beam=True))
                if span > burst:
                    cells.append(_cell(policy["fast_base"], int((span - burst) * policy["fast_base"]), beam=True))
            else:
                cells.append(_cell(policy["fast_base"], int(span * policy["fast_base"]), beam=True))
        elif rule_selected(controlled):
            from .rule_sampling import packet
            from .rule_music import plan as rule_plan
            selection = controlled.get('policy', controlled)
            voice = 'voice_1_' + role
            row = next(b for b in rule_plan(selection, 'sustained', 8, meter, [(voice, role)])['bars']
                if b['measure_index'] == number)
            # Support remains sounding through the fast window: the existing
            # 750 overlap requirement is a hard construction constraint.
            cells.append(packet(selection, row, span, group, role=role,
                force_attacks=rapid(plan, number) or group == 0 or
                    role == 'melody' and group == count-1
                    and any(s['end_measure'] == number for s in plan['sections'])))
        elif role == "melody":
            local = (variant + group) % 3
            if local == 0:
                cells.append(_cell(4, dots=int(compound)))
            elif local == 1:
                cells.extend((_cell(4), _cell(8)) if compound else (_cell(8, 2, beam=True),))
            else:
                cells.append(_cell(8, 3, beam=True) if compound else
                    (((8, 1, None), (16, 0, None)), (), True))
        elif variant == 0:
            cells.append(_cell(4, dots=int(compound)))
        elif variant == 1:
            cells.append(_cell(8, int(span * 8), beam=True))
        else:
            cells.append(_cell(8, rest=True))
            cells.append(_cell(8, int(span * 8) - 1, beam=True))
    require(sum((cell_duration(c) for c in cells), Fraction(0)) == Fraction(*meter), "PIANO_BAR_CLOSURE")
    return tuple(cells)
