"""A bounded deterministic allocation of musical constraints, not score fixtures.

The modest target grid is fixed before workers run. It is not an adaptive debt
replanner or Cartesian product. Counts below are requested parent occurrences;
accepted coverage must be independently measured from semantic and actual ink.
"""
from __future__ import annotations

from collections import Counter
from fractions import Fraction

from score_data_generator.composition.intent import METERS, build_intent
from score_data_generator.contracts import canonical_sha256
from score_data_generator.notation.registry import control_vocabulary, DYNAMIC_GLYPHS
from score_data_generator.contracts.component_seeds import ComponentSeedTree

_HIGH_PIANO = frozenset((0, 1, 3, 4, 6, 7, 10, 13))
_LOW_PIANO = frozenset((2, 5, 8, 11, 14, 15))
_VALIDATION = frozenset((1, 5, 10, 12))
# Global observed geometry quotas complement explicit per-parent intent. A
# renderer never receives fabricated expected strokes to fill these counts.
OBSERVED_QUOTAS = {"ledger:none:none": 1, "ledger:upper:1-2": 1, "ledger:upper:3-4": 1,
    "ledger:upper:5+": 1, "ledger:lower:1-2": 1, "ledger:lower:3-4": 1,
    "ledger:lower:5+": 1, "layout:multi_measure_system": 8, "navigation:cross_page_ending": 1}


def _meter(local):
    if local < 10:
        return METERS[local], None, "numeric"
    return {
        10: ((4, 4), (1, 1, 1, 1), "common"), 11: ((2, 2), (1, 1), "cut"),
        12: ((5, 8), (3, 2), "additive"), 13: ((5, 8), (2, 3), "numeric"),
        14: ((7, 8), (3, 2, 2), "additive"), 15: ((7, 8), (2, 2, 3), "numeric"),
    }[local]


def _notation_targets(family, local, index):
    dynamics = tuple(DYNAMIC_GLYPHS)
    targets = ["dynamic:" + dynamics[index % len(dynamics)],
        "articulation:" + ("staccato", "tenuto", "accent", "marcato")[local % 4],
        "hairpin:" + ("cres" if local % 2 == 0 else "dim"), "relation:slur"]
    if local % 3 == 0:
        targets += ["ornament:" + ("trill", "mordent", "turn")[(local // 3) % 3]]
    if local in {1, 7, 13}:
        targets += ["fermata:normal", "grace:before"]
    if family != "piano_grand_staff" and local in {2, 5, 8, 11, 14}:
        targets += ["breath:comma"]
    if local in {0, 5, 10}:
        targets += ["rhythm:tuplet_3_2"]
    if local in {1, 6, 11}:
        targets += ["rhythm:tuplet_5_4"]
    if local in {2, 7, 12}:
        targets += ["rhythm:tuplet_6_4"]
    if local in {3, 9, 15}:
        targets += ["rhythm:dots_2", "rhythm:syncopation", "relation:tie"]
    if local in {4, 10}:
        targets += ["accidental:double_sharp", "accidental:cautionary"]
    if local in {5, 11}:
        targets += ["accidental:double_flat"]
    if family == "single_staff_melodic" and local in {4, 12}:
        targets += ["tempo:allegro"]
    if family == "chamber_score" and local in {0, 10}:
        targets += ["rehearsal:A"]
    if family == "piano_grand_staff" and local in {1, 11}:
        targets += ["technique:dolce"]
    if family == "piano_grand_staff":
        if local in {0, 4, 8, 12}:
            targets += ["arpeggio:up", "pedal:down", "pedal:up"]
        if local in {2, 6, 10, 14}:
            targets += ["pedal:span"]
        if local in {3, 7}:
            targets += ["tremolo_single:measured"]
        if local in {9, 12}:
            targets += ["tremolo_pair:measured", "cross_staff:beam"]
            targets += ["ottava:up" if local == 9 else "ottava:down"]
        if local in {0, 13}:
            targets += ["register:reach_c7"]
    return targets


def allocate_parents(root_seed, count, families, complexity, fonts, font_mode):
    names = tuple(f"parent/{i}/{part}" for i in range(count) for part in ("composition", "engraving"))
    tree = ComponentSeedTree.derive(root_seed, names)
    locals_by_family = Counter()
    parents = []
    for index in range(count):
        family = families[min(index * len(families) // count, len(families) - 1)]
        local = locals_by_family[family] % 16
        locals_by_family[family] += 1
        family_index = families.index(family)
        key = tuple(range(-7, 8)) + (0,)
        fifths = key[(local + (7 if family == "piano_grand_staff" else 0)) % 16]
        if family == "chamber_score":
            fifths = (-7, -5, -3, -1, 0, 2, 4, 5, -6, -4, -2, 1, 3, 5, 0, 2)[local]
        mode = "minor" if (local + family_index) % 2 else "major"
        minor_policy = ("natural", "harmonic", "melodic")[(local // 2) % 3] if mode == "minor" else "natural"
        meter, grouping, display = _meter(local)
        register = "normal"
        if family == "piano_grand_staff":
            register = "high" if local in _HIGH_PIANO else "low" if local in _LOW_PIANO else "normal"
        targets = _notation_targets(family, local, index)
        navigation = {0: "basic_repeat", 3: "ending", 6: "dc_al_fine", 9: "ds_al_coda", 12: "combined_repeat"}.get(local, "none")
        pages = 2 if local in {3, 11} else 1
        paired = font_mode == "explicit_list" or font_mode == "paired_subset" and local in {0, 3, 10, 11}
        selected = fonts if paired else (fonts[(local + family_index) % len(fonts)],)
        if not paired and font_mode in {"paired_subset", "balanced_qualified"} and set(fonts) == {"bravura", "leland"}:
            # Pinned Verovio additive figures require E08D timeSigPlusSmall;
            # the immutable Leland bundle lacks it. Allocate the qualified
            # Bravura BEFORE execution. Explicit user font lists are untouched.
            if display == "additive":
                selected = ("bravura",)
            elif family == "piano_grand_staff" and local in {9, 15}:
                selected = ("leland",)  # Balance supported non-additive scenes.
        density = ("sparse", "medium", "dense")[local % 3] if complexity == "mixed" else complexity
        changes = []
        if local in {4, 11}:
            # Deliberate cancellation to C, not a silent correction of an
            # unsupported transposing extreme. All requested keys remain fixed.
            changes = [{"measure_index": 4, "concert_fifths": 1 if fifths == 0 else 0, "mode": "major", "minor_policy": "natural"}]
            targets += ["state:key_change"]
        midbar = local in {5, 14} and family == "chamber_score"
        if midbar:
            targets += ["state:midbar_clef"]
        # Eight bars give ordinary grouping room; six-bar endings deliberately
        # place their first bracket across the two-page midpoint.
        measures = 6 if navigation in {"ending", "ds_al_coda"} else 8
        intent = build_intent(family, concert_fifths=fifths, mode=mode, minor_policy=minor_policy,
            meter=meter, beat_groups=grouping, meter_display=display, register_profile=register,
            targets=targets, texture=("melodic" if family == "single_staff_melodic" else
                ("block_chords", "arpeggiated", "alternating", "held_moving")[local % 4]),
            lane="challenge" if register != "normal" or navigation != "none" else "naturalistic",
            measure_count=measures, page_count=pages, measures_per_system=2 if density == "dense" else 2 + local % 3,
            pickup_duration=Fraction(1, 8) if local in {1, 8} else None,
            navigation=navigation, midbar_clef=midbar, key_changes=changes)
        seed = tree.seed_for(f"parent/{index}/composition") % 2**63
        parents.append({"score_id": "composition-" + canonical_sha256({"allocator": 2, "root_seed": root_seed, "index": index})[:24],
            "score_index": index, "seed": seed, "engraving_seed": tree.seed_for(f"parent/{index}/engraving") % 2**63,
            "split": "validation" if local in _VALIDATION else "train", "family": family,
            "complexity": density, "scenario": "notation_breadth", "page_count": pages, "fonts": list(selected),
            "variant_seeds": dict(ComponentSeedTree.derive(seed, ("mild_scan", "smooth_page_warp")).component_seeds),
            "intent": intent})
    return parents


def requested_targets(parent):
    intent = parent["intent"]
    if intent.get('notation', {}).get('expression_plan', {}).get('policy_id') in ('strategy-context-expression-v2','strategy-capability-expression-v1'):
        from score_data_generator.composition.planned_strategy import expression_requirements
        return expression_requirements(parent)
    if intent.get("schema_version") in {"omr-percussion-intent-v1", "omr-percussion-intent-v2", "omr-grouped-intent-v1", 'sdg_musical_intent', 'sdg_musical_intent', 'sdg_musical_intent', 'sdg_musical_intent', 'sdg_musical_intent'}:
        return sorted(intent["targets"])
    key, meter = intent["key"], intent["meter"]
    targets = set(intent["targets"])
    targets |= {f'key_fifths:{key["concert_fifths"]}', "mode:" + key["mode"],
        f'meter:{meter["count"]}/{meter["unit"]}', "meter_display:" + meter["display"],
        "meter_group:" + "+".join(map(str, meter["beat_groups"])) + "/" + str(meter["unit"])}
    if key["mode"] == "minor":
        targets.add("minor_policy:" + key["minor_policy"])
    for row in intent["registers"]:
        if row["ledger_direction"] != "none":
            targets.add("register:" + row["ledger_direction"])
    if intent["navigation"] != "none":
        nav = intent['navigation']
        targets |= {"navigation:any", "navigation:" + (nav['policy_id'] if type(nav) is dict else nav)}
    if intent["pickup_duration"] is not None:
        targets.add("rhythm:pickup")
    return sorted(targets)


def quotas_for_parents(parents):
    allocated = Counter(t for p in parents for t in requested_targets(p))
    quotas = {target: min(count, 2) for target, count in sorted(allocated.items())}
    if len(parents) == 48 and Counter(p["family"] for p in parents) == {
            "single_staff_melodic": 16, "piano_grand_staff": 16, "chamber_score": 16}:
        quotas.update({"register:upper": 8, "register:lower": 6, "navigation:any": 8})
        quotas.update(OBSERVED_QUOTAS)
        for spec in control_vocabulary():
            quotas[f"{spec.kind}:{spec.value}"] = 2
        for fifths in range(-7, 8):
            quotas[f"key_fifths:{fifths}"] = 1
    return quotas
