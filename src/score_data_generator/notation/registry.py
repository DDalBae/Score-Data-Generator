"""Bounded notation vocabulary shared by semantics, MEI and actual ink gates.

These are *requirements*, never claims of native/font/observed acceptance.
MEI 5 CMN and pinned Verovio 6.2.1 are the encoding boundary. SMuFL names:
https://w3c.github.io/smufl/latest/tables/dynamics.html
https://music-encoding.org/guidelines/v5/content/cmn.html
"""

from __future__ import annotations

from dataclasses import dataclass, replace

REGISTRY_VERSION = "omr-notation-registry-v1"


@dataclass(frozen=True)
class ControlSpec:
    kind: str
    value: str
    mei_tag: str
    native_class: str
    min_events: int = 1
    max_events: int = 1
    glyphs_above: tuple[str, ...] = ()
    glyphs_below: tuple[str, ...] = ()
    mei_attributes: tuple[tuple[str, str], ...] = ()
    performance_policy: str = "ordinary_metrical"
    geometry_role: str = "glyph"
    mei_text: str | None = None
    request_scope: str = "general_pitched"
    attachments: tuple[str, ...] = ("event", "chord")
    historical_auto: bool = True
    common_request: bool = False

    @property
    def feature_key(self):
        return f"{self.kind}:{self.value}"

    def glyphs(self, placement="above", strokes=None):
        if self.kind.startswith("tremolo_"):
            if strokes not in (1, 2, 3):
                raise ValueError("INVALID_TREMOLO_STROKES")
            # Pinned native bTrem uses a slash glyph; fTrem uses polygons.
            return (f"E{0x21F + strokes:03X}",) if self.kind == "tremolo_single" else ()
        return self.glyphs_below if placement == "below" and self.glyphs_below else self.glyphs_above


DYNAMIC_GLYPHS = {"ppp": "E52A", "pp": "E52B", "p": "E520", "mp": "E52C",
                  "mf": "E52D", "f": "E522", "ff": "E52F", "fff": "E530",
                  "sfz": "E539", "fp": "E534"}


def _build():
    rows = [ControlSpec("dynamic", value, "dynam", "dynam", glyphs_above=(glyph,))
            for value, glyph in DYNAMIC_GLYPHS.items()]
    for value, token, upper, lower in (
        ("staccato", "stacc", "E4A2", "E4A3"), ("tenuto", "ten", "E4A4", "E4A5"),
        ("accent", "acc", "E4A0", "E4A1"), ("marcato", "marc", "E4AC", "E4AD"),
    ):
        rows.append(ControlSpec("articulation", value, "artic", "artic",
            glyphs_above=(upper,), glyphs_below=(lower,), mei_attributes=(("artic", token),)))
    rows.extend((
        ControlSpec("articulation", "percussion_open", "artic", "artic", glyphs_above=("E5E7",),
                    mei_attributes=(("artic", "open"),)),
        ControlSpec("articulation", "percussion_closed", "artic", "artic", glyphs_above=("E5E5",),
                    mei_attributes=(("artic", "stop"),)),
        ControlSpec("fermata", "normal", "fermata", "fermata", glyphs_above=("E4C0",),
                    glyphs_below=("E4C1",), mei_attributes=(("shape", "curved"),),
                    performance_policy="NOT_COMPUTED_PERFORMANCE"),
        ControlSpec("breath", "comma", "breath", "breath", glyphs_above=("E4CE",)),
        ControlSpec("ornament", "trill", "trill", "trill", glyphs_above=("E566",),
                    performance_policy="NOT_COMPUTED_PERFORMANCE"),
        ControlSpec("ornament", "mordent", "mordent", "mordent", glyphs_above=("E56D",),
                    mei_attributes=(("form", "lower"),), performance_policy="NOT_COMPUTED_PERFORMANCE"),
        ControlSpec("ornament", "turn", "turn", "turn", glyphs_above=("E567",),
                    mei_attributes=(("form", "upper"),), performance_policy="NOT_COMPUTED_PERFORMANCE"),
        ControlSpec("arpeggio", "up", "arpeg", "arpeg", glyphs_above=("EAA9", "EAAD"),
                    mei_attributes=(("order", "up"), ("arrow", "true")), geometry_role="repeated_glyph",
                    performance_policy="NOT_COMPUTED_PERFORMANCE"),
        ControlSpec("arpeggio", "down", "arpeg", "arpeg", glyphs_above=("EAAA", "EAAE"),
                    mei_attributes=(("order", "down"), ("arrow", "true")), geometry_role="repeated_glyph",
                    performance_policy="NOT_COMPUTED_PERFORMANCE"),
        ControlSpec("glissando", "straight", "gliss", "gliss", 2, 2,
                    mei_attributes=(("lform", "solid"),), geometry_role="span",
                    performance_policy="NOT_COMPUTED_PERFORMANCE"),
        ControlSpec("pedal", "down", "pedal", "pedal", glyphs_above=("E650",),
                    mei_attributes=(("dir", "down"), ("form", "pedstar")),
                    performance_policy="NOT_COMPUTED_PERFORMANCE"),
        ControlSpec("pedal", "up", "pedal", "pedal", glyphs_above=("E655",),
                    mei_attributes=(("dir", "up"), ("form", "pedstar")),
                    performance_policy="NOT_COMPUTED_PERFORMANCE"),
        ControlSpec("pedal", "span", "pedal", "pedal", 2, 2,
                    mei_attributes=(("dir", "down"), ("form", "line")), geometry_role="span",
                    performance_policy="NOT_COMPUTED_PERFORMANCE"),
        ControlSpec("hairpin", "cres", "hairpin", "hairpin", 2, 2,
                    mei_attributes=(("form", "cres"),), geometry_role="span"),
        ControlSpec("hairpin", "dim", "hairpin", "hairpin", 2, 2,
                    mei_attributes=(("form", "dim"),), geometry_role="span"),
        ControlSpec("tremolo_single", "measured", "bTrem", "bTrem",
                    performance_policy="NOT_COMPUTED_PERFORMANCE", geometry_role="strokes"),
        ControlSpec("tremolo_pair", "measured", "fTrem", "fTrem", 2, 2,
                    performance_policy="NOT_COMPUTED_PERFORMANCE", geometry_role="strokes"),
        ControlSpec("tempo", "allegro", "tempo", "tempo", geometry_role="text", mei_text="Allegro"),
        ControlSpec("rehearsal", "A", "reh", "reh", geometry_role="text", mei_text="A"),
        ControlSpec("technique", "dolce", "dir", "dir", geometry_role="text", mei_text="dolce"),
    ))
    rows.extend(ControlSpec("fingering", str(n), "fing", "fing", geometry_role="text", mei_text=str(n))
                for n in range(1, 6))
    rows.extend((
        # Pinned Verovio 6.2.1 maps stacciss to the wedge pair, not E4A6/7.
        ControlSpec("articulation", "staccatissimo", "artic", "artic", glyphs_above=("E4A8",),
            glyphs_below=("E4A9",), mei_attributes=(("artic", "stacciss"),), historical_auto=False),
        ControlSpec("breath", "caesura", "caesura", "caesura", glyphs_above=("E4D1",),
            performance_policy="NOT_COMPUTED_PERFORMANCE", historical_auto=False),
        ControlSpec("fermata", "angular", "fermata", "fermata", glyphs_above=("E4C4",),
            glyphs_below=("E4C5",), mei_attributes=(("shape", "angular"),),
            performance_policy="NOT_COMPUTED_PERFORMANCE", historical_auto=False),
        ControlSpec("fermata", "square", "fermata", "fermata", glyphs_above=("E4C6",),
            glyphs_below=("E4C7",), mei_attributes=(("shape", "square"),),
            performance_policy="NOT_COMPUTED_PERFORMANCE", historical_auto=False),
        ControlSpec("ornament", "mordent_upper", "mordent", "mordent", glyphs_above=("E56C",),
            mei_attributes=(("form", "upper"),), performance_policy="NOT_COMPUTED_PERFORMANCE", historical_auto=False),
        ControlSpec("ornament", "turn_lower", "turn", "turn", glyphs_above=("E568",),
            mei_attributes=(("form", "lower"),), performance_policy="NOT_COMPUTED_PERFORMANCE", historical_auto=False),
        ControlSpec("glissando", "wavy", "gliss", "gliss", 2, 2, glyphs_above=("EAAF",),
            mei_attributes=(("lform", "wavy"),), geometry_role="span",
            performance_policy="NOT_COMPUTED_PERFORMANCE", historical_auto=False),
        ControlSpec("ornament", "trill_extender", "trill", "trill", 2, 2,
            glyphs_above=("E566", "E59D", "E59E"), mei_attributes=(("extender", "true"),), geometry_role="span",
            performance_policy="NOT_COMPUTED_PERFORMANCE", historical_auto=False),
    ))
    point_kinds = {"dynamic", "articulation", "fermata", "breath", "ornament", "arpeggio", "fingering"}
    # SMuFL string-techniques E610/E612; actual pinned native use is qualified
    # by the ordinary selected-font and articulation-ink checks.
    rows.extend(ControlSpec("articulation", direction + "bow", "artic", "artic",
        glyphs_above=(glyph,), mei_attributes=(("artic", token),), historical_auto=False)
        for direction, token, glyph in (("up", "upbow", "E612"), ("down", "dnbow", "E610")))
    rows.extend(ControlSpec("sticking", hand, "dir", "dir", geometry_role="text", mei_text=hand,
        historical_auto=False, request_scope="percussion") for hand in ("R", "L"))
    from .percussion_techniques import LEGENDS
    rows.extend(ControlSpec('percussion_legend',kind,'dir','dir',geometry_role='text',mei_text=text,
        performance_policy='NOT_COMPUTED_PERFORMANCE',historical_auto=False,
        request_scope='percussion') for kind,text in LEGENDS.items())
    rows.extend(ControlSpec("articulation", value, "artic", "artic", mei_attributes=(("artic",value),),
        geometry_role="directional_gesture", performance_policy="UNRESOLVED_GESTURE_PITCH_TRAJECTORY",
        historical_auto=False, attachments=("event",)) for value in ("fall","doit","scoop","plop"))
    # New explicit values never enter the historical automatic allocator.
    rows.extend(ControlSpec('dynamic', value, 'dynam', 'dynam', glyphs_above=(glyph,), historical_auto=False)
        for value, glyph in (('sfp', 'E537'), ('sffz', 'E53B'), ('rfz', 'E53D'), ('niente', 'E526')))
    rows.extend((
        ControlSpec('editorial', 'cautionary_accidental', 'accid', 'accid',
            mei_attributes=(('func', 'caution'), ('enclose', 'paren')), historical_auto=False),
        ControlSpec('editorial', 'editorial_accidental', 'accid', 'accid',
            mei_attributes=(('func', 'edit'), ('enclose', 'paren')), historical_auto=False),
        ControlSpec('editorial', 'notehead_parentheses', 'note', 'note',
            # Pinned native uses accidental parentheses around the notehead.
            glyphs_above=('E26A', 'E26B'), mei_attributes=(('head.mod', 'paren'),), historical_auto=False),
        *(ControlSpec('grace', placement, 'graceGrp', 'graceGrp', geometry_role='nonmetrical_group',
            performance_policy='NOT_COMPUTED_PERFORMANCE', historical_auto=False)
            for placement in ('before', 'on', 'after')),
        ControlSpec('arpeggio', 'undirected', 'arpeg', 'arpeg', glyphs_above=('EAA9',),
            mei_attributes=(('arrow', 'false'),), geometry_role='repeated_glyph',
            performance_policy='NOT_COMPUTED_PERFORMANCE', historical_auto=False),
        ControlSpec('arpeggio', 'non_arpeggiation', 'arpeg', 'arpeg',
            mei_attributes=(('order', 'nonarp'), ('enclose', 'brack')), geometry_role='bracket', historical_auto=False),
        ControlSpec('tremolo_single', 'unmeasured', 'bTrem', 'bTrem',
            performance_policy='UNRESOLVED_UNMEASURED_PERFORMANCE', geometry_role='strokes', historical_auto=False),
        ControlSpec('rehearsal', 'text', 'reh', 'reh', geometry_role='text', historical_auto=False),
        ControlSpec('direction', 'text', 'dir', 'dir', geometry_role='text', historical_auto=False),
    ))
    for index, row in enumerate(rows):
        percussion = row.value.startswith("percussion_") or row.kind in {"sticking",'percussion_legend'}
        scope = "percussion" if percussion else "piano_grand_staff" if row.kind in {"fingering", "pedal", "tremolo_pair"} else "general_pitched"
        attachments = ("span_leaves",) if row.kind == "glissando" or row.value == "trill_extender" else (
            ("span_events",) if row.min_events == 2 else ("chord",) if row.kind == "arpeggio" else (
            ("note", "chord_leaf") if row.kind == "fingering" else row.attachments))
        if row.kind == "articulation" and row.value in {"staccato", "tenuto", "accent", "staccatissimo"}:
            attachments = (*attachments, "chord_leaf")
        rows[index] = replace(row, request_scope=scope, attachments=attachments,
            common_request=not percussion and (row.kind in point_kinds or row.kind == "glissando"
                or (row.kind, row.value) in {("pedal", "span"), ("tremolo_pair", "measured")}))
        if row.value in {"upbow", "downbow"}:
            rows[index] = replace(rows[index], request_scope="bowed_strings", common_request=False)
        if row.geometry_role == "directional_gesture":
            rows[index] = replace(rows[index], request_scope="wind_brass", common_request=False)
        if (row.kind, row.value) in {('dynamic', 'sfp'), ('dynamic', 'sffz'), ('dynamic', 'rfz'),
                ('dynamic', 'niente'), ('arpeggio', 'undirected'), ('arpeggio', 'non_arpeggiation')}:
            rows[index] = replace(rows[index], common_request=False)
    return {(row.kind, row.value): row for row in rows}


CONTROL_SPECS = _build()


def control_spec(kind: str, value: str) -> ControlSpec:
    try:
        return CONTROL_SPECS[(kind, value)]
    except KeyError:
        raise ValueError(f"UNSUPPORTED_NOTATION_CONTROL:{kind}:{value}") from None


def control_vocabulary(*, include_percussion=False, include_piano_marks=False, include_opt_in=False) -> tuple[ControlSpec, ...]:
    # Existing pilot allocation is a versioned pitched preset, not an implicit
    # request for every future registry addition.
    return tuple(row for row in CONTROL_SPECS.values()
        if (include_opt_in or row.historical_auto)
        and (include_percussion or row.request_scope != "percussion")
        and (include_piano_marks or row.kind not in {"fingering", "glissando"}
             and (row.kind, row.value) != ("arpeggio", "down")))
