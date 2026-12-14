"""Closed chord meaning and ASCII display rules; no producer/core/native imports.

Alterations here are ABSOLUTE relative to major/perfect root intervals, including
major seventh. This is not MusicXML's relative degree-alter wire convention.
"""
from types import MappingProxyType

POLICY = "structured-harmony-v1"
EXTENSIONS_POLICY = "structured-harmony-extensions-v1"
TIMELINE_POLICY = 'structured-harmony-timeline-v1'
SUPPORTED_POLICIES = (POLICY, EXTENSIONS_POLICY, TIMELINE_POLICY)
POLICIES = SUPPORTED_POLICIES
ATTACK_ALGORITHM = "upper-broken-chord-compound-extensions-v1"
REFERENCE = {3: 4, 5: 7, 6: 9, 7: 11, 9: 14}
EXTENSIONS_REFERENCE = MappingProxyType({**REFERENCE, 11: 17, 13: 21})
BASE_DEGREES = MappingProxyType({
    "major": ((1, 0), (3, 4), (5, 7)), "minor": ((1, 0), (3, 3), (5, 7)),
    "dominant7": ((1, 0), (3, 4), (5, 7), (7, 10)),
    "major7": ((1, 0), (3, 4), (5, 7), (7, 11)),
    "minor7": ((1, 0), (3, 3), (5, 7), (7, 10)),
    "diminished": ((1, 0), (3, 3), (5, 6)), "sus4": ((1, 0), (4, 5), (5, 7)),
    "sus2": ((1, 0), (2, 2), (5, 7)), "augmented": ((1, 0), (3, 4), (5, 8)),
    "diminished7": ((1, 0), (3, 3), (5, 6), (7, 9)),
    "half_diminished7": ((1, 0), (3, 3), (5, 6), (7, 10)),
})
SUFFIXES = {
    "letters": {"major": "", "minor": "m", "dominant7": "7", "major7": "maj7",
        "minor7": "m7", "diminished": "dim", "sus4": "sus4", "sus2": "sus2",
        "augmented": "aug", "diminished7": "dim7", "half_diminished7": "m7b5"},
    "compact_ascii": {"major": "", "minor": "-", "dominant7": "7", "major7": "M7",
        "minor7": "-7", "diminished": "o", "sus4": "sus4", "sus2": "sus2",
        "augmented": "+", "diminished7": "o7", "half_diminished7": "m7b5"},
}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def reference_for_policy(policy_id=POLICY):
    require(type(policy_id) is str and policy_id in SUPPORTED_POLICIES, "STRUCTURED_HARMONY_POLICY_ID")
    return REFERENCE if policy_id == POLICY else EXTENSIONS_REFERENCE


def operation_limit(policy_id=POLICY):
    reference_for_policy(policy_id)
    return 4 if policy_id in {EXTENSIONS_POLICY, TIMELINE_POLICY} else 2


def normalize_recipe(value, *, policy_id=POLICY):
    reference = reference_for_policy(policy_id)
    require(type(value) is dict and set(value) <= {"kind", "quality", "degrees"}, "HARMONY_RECIPE_FIELDS")
    kind = value.get("kind", "chord")
    quality = value.get("quality", "none" if kind == "no_chord" else "major")
    ops = value.get("degrees", [])
    require(type(kind) is str and kind in {"chord", "no_chord"}
        and type(quality) is str and type(ops) is list
        and len(ops) <= operation_limit(policy_id), "HARMONY_RECIPE_TYPE")
    if kind == "no_chord":
        require(quality == "none" and not ops, "NO_CHORD_HAS_NO_DEGREES")
        return {"kind": kind, "quality": quality, "degrees": []}
    require(quality in BASE_DEGREES, "HARMONY_QUALITY")
    tones = dict(BASE_DEGREES[quality])
    result, seen = [], set()
    for raw in ops:
        require(type(raw) is dict and set(raw) == {"operation", "degree", "alteration"}, "HARMONY_DEGREE_FIELDS")
        op, degree, alter = raw["operation"], raw["degree"], raw["alteration"]
        require(type(op) is str and op in {"add", "alter", "omit"}
            and type(degree) is int and degree in reference
            and type(alter) is int and -1 <= alter <= 1 and degree not in seen, "HARMONY_DEGREE_VALUE")
        seen.add(degree)
        if op == "omit":
            require(degree in tones and alter == 0, "HARMONY_OMIT_ABSENT_OR_ALTERED")
            del tones[degree]
        else:
            require((degree not in tones) if op == "add" else (degree in tones), "HARMONY_DEGREE_MEMBERSHIP")
            target = reference[degree] + alter
            require(op != "alter" or tones[degree] != target, "HARMONY_NO_EFFECT_ALTER")
            tones[degree] = target
        result.append(dict(raw))
    require(len(tones) >= 2 and len({v % 12 for v in tones.values()}) == len(tones), "HARMONY_TONE_COLLISION_OR_CAPACITY")
    return {"kind": kind, "quality": quality, "degrees": sorted(result, key=lambda r: r["degree"])}


def recipe_tones(recipe, *, policy_id=POLICY):
    row = normalize_recipe(recipe, policy_id=policy_id)
    reference = reference_for_policy(policy_id)
    if row["kind"] == "no_chord":
        return ()
    tones = dict(BASE_DEGREES[row["quality"]])
    for op in row["degrees"]:
        if op["operation"] == "omit": del tones[op["degree"]]
        else: tones[op["degree"]] = reference[op["degree"]] + op["alteration"]
    return tuple(sorted(tones.items()))


def extension(recipe, *, policy_id=POLICY):
    return max((degree for degree, _ in recipe_tones(recipe, policy_id=policy_id) if degree >= 6), default=None)


def normalize_policy(value):
    if type(value) is dict and value.get('policy_id') == TIMELINE_POLICY:
        from .harmony_timeline import normalize
        return normalize(value)
    allowed = {"policy_id", "symbols", "slash_bass", "display", "suffix_convention"}
    require(type(value) is dict and set(value) <= allowed and type(value.get("policy_id")) is str
        and value["policy_id"] in SUPPORTED_POLICIES,
            "STRUCTURED_HARMONY_POLICY_FIELDS")
    symbols = value.get("symbols")
    style = value.get("suffix_convention", "letters")
    require(type(symbols) is list and 1 <= len(symbols) <= 8
        and type(style) is str and style in SUFFIXES, "STRUCTURED_HARMONY_SYMBOLS_OR_STYLE")
    policy_id = value["policy_id"]
    row = {"policy_id": policy_id, "symbols": [normalize_recipe(s, policy_id=policy_id) for s in symbols],
           "slash_bass": value.get("slash_bass", False), "display": value.get("display", True),
           "suffix_convention": style}
    require(type(row["slash_bass"]) is bool and type(row["display"]) is bool,
            "STRUCTURED_HARMONY_BOOLEAN")
    return row


def suffix(recipe, style, *, policy_id=POLICY):
    row = normalize_recipe(recipe, policy_id=policy_id)
    require(type(style) is str and style in SUFFIXES, "HARMONY_SUFFIX_STYLE")
    if row["kind"] == "no_chord": return "N.C."
    quality, ops = row["quality"], row["degrees"]
    text = SUFFIXES[style][quality]
    if policy_id == EXTENSIONS_POLICY and quality in {"dominant7", "major7", "minor7"}:
        actual = recipe_tones(row, policy_id=policy_id)
        for degree in (13, 11):
            complete = dict(BASE_DEGREES[quality])
            complete.update({9: 14, 11: 17})
            if degree == 13:
                complete[13] = 21
            if actual == tuple(sorted(complete.items())):
                return text[:-1] + str(degree)
    if len(ops) == 1 and ops[0]["operation"] == "add" and ops[0]["alteration"] == 0:
        degree = ops[0]["degree"]
        if degree == 6 and quality in {"major", "minor"}: return text + "6"
        if policy_id == EXTENSIONS_POLICY and degree in {11, 13} and quality in {"major", "minor"}:
            return text + "add" + str(degree)
        if degree == 9:
            if quality in {"major", "minor"}: return text + "add9"
            if quality in {"dominant7", "major7", "minor7"}: return text[:-1] + "9"
    modifiers = []
    for op in ops:
        accidental = {-1: "b", 0: "", 1: "#"}[op["alteration"]]
        if op["operation"] == "alter" and op["alteration"] == 0: accidental = "nat"
        prefix = "no" if op["operation"] == "omit" else "add" if op["operation"] == "add" else ""
        modifiers.append(prefix + accidental + str(op["degree"]))
    return text + ("(" + ",".join(modifiers) + ")" if modifiers else "")


def text_for(harmony, overlay=None, *, policy_id=POLICY):
    require("semantic_policy" not in harmony or harmony["semantic_policy"] == policy_id,
        "STRUCTURED_HARMONY_TEXT_POLICY_BINDING")
    recipe = {"kind": harmony["harmony_kind"], "quality": harmony["quality"], "degrees": harmony["degrees"]}
    tail = suffix(recipe, harmony["suffix_convention"], policy_id=policy_id)
    if recipe["kind"] == "no_chord": return tail
    pitch = overlay or harmony
    def name(step, alter):
        require(type(step) is str and step in tuple("cdefgab") and type(alter) is int and alter in ({-2,-1,0,1,2} if policy_id == TIMELINE_POLICY else {-1, 0, 1}),
                "HARMONY_SYMBOL_PITCH")
        return step.upper() + {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}[alter]
    return name(pitch["root_step"], pitch["root_alter"]) + tail + (
        "/" + name(pitch["bass_step"], pitch["bass_alter"]) if pitch["bass_step"] else "")
