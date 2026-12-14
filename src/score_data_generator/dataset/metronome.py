"""Portable beat semantics and actual note/dot ownership, without renderer imports."""
from fractions import Fraction
import re

from .contract import require
from .grouped_graph import _geometry_projection, _ratio

_BEATS = {(4, 0): ("ECA5", "metronome_quarter_note"), (8, 0): ("ECA7", "metronome_eighth_note"),
          (4, 1): ("ECA5", "metronome_quarter_note"), (2,0):("ECA3","metronome_half_note"),
          (2,1):("ECA3","metronome_half_note"),(8,1):("ECA7","metronome_eighth_note")}
_FIELDS = {"control_id", "kind", "text", "anchor", "placement", "metronome_quarter_bpm", "performance_policy",
           "scope", "beat_unit", "beat_dots", "metronome_bpm", "display_policy"}


def validate_source(source, explicit, *, curve=False, extended=False):
    anchored = curve and source.get('kind') == 'tempo'
    explicit = explicit or anchored
    require(set(source) == _FIELDS | ({'return_to_control_id'} if anchored else set()) | ({'timeline_policy'} | ({'metric_relation'} if 'metric_relation' in source else set()) if extended and anchored else set()), "MUSICAL_CONTROL_FIELDS")
    if anchored:
        target = source['return_to_control_id']
        require(target is None or type(target) is str
            and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,63}', target) is not None,
            'MUSICAL_CONTROL_CURVE_RETURN')
    beat = (source["beat_unit"], source["beat_dots"])
    require(source["scope"] in {"global", "part"} and type(beat[0]) is int and type(beat[1]) is int
        and beat in ({(u,d) for u in (2,4,8) for d in (0,1)} if extended else {(4,0),(4,1),(8,0)} if explicit else {(4, 0)})
        and source["display_policy"] == ("native_metrend_beat_glyph_v2" if explicit else "native_metrend_quarter_glyph_v1"),
        "MUSICAL_CONTROL_BEAT_SCOPE")
    bpm, quarter = source["metronome_bpm"], source["metronome_quarter_bpm"]
    require(bpm is None or source["kind"] == "tempo" and type(bpm) is int and 40 <= bpm <= 200,
        "MUSICAL_METRONOME_BEAT_BPM")
    require((quarter is None or type(quarter) is int) and quarter == (bpm if beat == (4, 0) else None),
        "MUSICAL_CONTROL_QUARTER_COMPATIBILITY")
    return beat


def validate_metronomes(semantic, visual, *, page_policy=None):
    from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
    from score_data_generator.notation.part_rhythm import selected as part_selected
    explicit = semantic.get("musical_notation") is not None or grouped_meter_selected(semantic) or part_selected(semantic) or semantic.get('percussion_groove') is not None
    from .tempo_curve import selected as curve_selected, validate_curve_source
    curve = curve_selected(semantic)
    if curve:
        validate_curve_source(semantic)
    sources = {c["control_id"]: c for c in semantic["time_controls"]}
    extended=semantic.get('tempo_timeline',{}).get('policy_id')=='anchored-tempo-curve-v2'
    ensemble_ids = set()
    if semantic.get('ensemble_context') is not None:
        from .ensemble_context import validate_source as validate_ensemble
        from score_data_generator.notation.ensemble_context import context_labels
        validate_ensemble(semantic)
        ensemble_ids = {r['control_id'] for r in context_labels(
            semantic['ensemble_context'], semantic['staves'])}
    control_explicit = {identity: bool(explicit or identity in ensemble_ids) for identity in sources}
    beats = {identity: validate_source(c, control_explicit[identity], curve=curve, extended=extended)
        for identity, c in sources.items()}
    objects = {o["source_shape_number"]: o for o in visual["objects"]}
    for control in visual["time_controls"]:
        require(control["control_id"] in sources, "MUSICAL_CONTROL_OWNER")
        source, beat = sources[control["control_id"]], beats[control["control_id"]]
        glyph = control.get("metronome_glyph")
        from score_data_generator.notation.document_presentation import tempo_projection,printed_time_text
        projection=tempo_projection(source,page_policy or {})
        if projection is None:require("tempo_projection" not in control,"MUSICAL_UNREQUESTED_TEMPO_PROJECTION")
        else:
            require(control.get("tempo_projection")==projection and control.get("displayed_text")==printed_time_text(source,page_policy),
                "MUSICAL_TEMPO_PROJECTION_BINDING")
            if not projection["metronome_printed"]:
                require(glyph=={"status":"SOURCE_ONLY_NOT_PRINTED","source_control_id":source["control_id"],
                    "quarter_equivalent_bpm":projection["quarter_equivalent_bpm"],"actual_glyph_count":0}
                    and not any(o["source_svg_id"]==source["control_id"] for o in objects.values()),"MUSICAL_HIDDEN_METRONOME_INK")
                continue
        if source["metronome_bpm"] is None:
            require(glyph == {"status": "NOT_APPLICABLE"}, "MUSICAL_UNREQUESTED_METRONOME")
            continue
        require(type(glyph) is dict and glyph.get("status") == "PASSED" and glyph.get("codepoint") == _BEATS[beat][0]
            and glyph.get("class_key") == _BEATS[beat][1] and glyph.get("source_control_id") == source["control_id"]
            and type(glyph.get("beat_unit")) is int and type(glyph.get("beat_dots")) is int
            and glyph["beat_unit"] == beat[0] and glyph["beat_dots"] == beat[1]
            and type(glyph.get("source_shape_number")) is int and glyph["source_shape_number"] in objects,
            "MUSICAL_METRONOME_GLYPH")
        _geometry_projection(glyph, visual["coordinate_space"])
        obj = objects[glyph["source_shape_number"]]
        require(obj["class_key"] == _BEATS[beat][1] and obj["source_svg_id"] == source["control_id"]
            and obj["geometry"] == glyph["geometry"], "MUSICAL_METRONOME_ACTUAL_GEOMETRY")
        if not control_explicit[control["control_id"]]:
            continue
        equivalent = Fraction(4 * source["metronome_bpm"], beat[0]) * (Fraction(3, 2) if beat[1] else 1)
        require(_ratio(glyph.get("quarter_equivalent_bpm")) == equivalent
            and glyph["quarter_equivalent_bpm"] == {"numerator": equivalent.numerator, "denominator": equivalent.denominator},
            "MUSICAL_METRONOME_QUARTER_EQUIVALENT")
        dots = glyph.get("dot_glyphs")
        require(type(dots) is list and len(dots) == beat[1], "MUSICAL_METRONOME_DOT_CARDINALITY")
        actual = {n for n, o in objects.items() if o["class_key"] == "metronome_augmentation_dot"
            and o["source_svg_id"] == source["control_id"]}
        metric=source.get('metric_relation')
        extra=glyph.get('metric_equivalence')
        if metric is not None:
            require(extended and type(extra) is dict and set(extra)=={'relation','source_control_id','glyphs'}
                and extra['relation']==metric and extra['source_control_id']==source['control_id'],
                'TEMPO_METRIC_GLYPH_OWNER')
            expected=[]
            for side in ('old','new'):
                expected.append({2:'ECA3',4:'ECA5',8:'ECA7'}[metric[side+'_beat_unit']])
                if metric[side+'_beat_dots']:expected.append('ECB7')
            rows=extra['glyphs']
            require(type(rows) is list and [r.get('codepoint') for r in rows]==expected
                and len({r.get('source_shape_number') for r in rows})==len(rows),'TEMPO_METRIC_GLYPH_ORDER_OR_DOT')
            for row in rows:
                number=row.get('source_shape_number');obj=objects.get(number)
                require(type(obj) is dict and obj['source_svg_id']==source['control_id']
                    and obj['geometry']==row.get('geometry') and obj['class_key']==row.get('class_key'),
                    'TEMPO_METRIC_GLYPH_ACTUAL_GEOMETRY')
                _geometry_projection(row,visual['coordinate_space'])
            actual-={r['source_shape_number'] for r in rows if r['codepoint']=='ECB7'}
        else:
            require(extra is None,'TEMPO_UNREQUESTED_METRIC_GLYPHS')
        require(actual == {dot.get("source_shape_number") for dot in dots}, "MUSICAL_METRONOME_DOT_MEMBERSHIP")
        for dot in dots:
            require(dot.get("codepoint") == "ECB7" and dot.get("class_key") == "metronome_augmentation_dot"
                and dot.get("source_control_id") == source["control_id"]
                and type(dot.get("source_shape_number")) is int and dot["source_shape_number"] in objects,
                "MUSICAL_METRONOME_DOT_OWNER")
            require(objects[dot["source_shape_number"]]["geometry"] == dot.get("geometry"), "MUSICAL_METRONOME_DOT_GEOMETRY")
