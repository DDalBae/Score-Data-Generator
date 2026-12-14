"""Explicit full-ensemble display view; immutable musical source is retained."""
from dataclasses import replace
from .score_views import ScoreView, printed_measure_tokens
from .ensemble_context import EnsembleDisplay
from score_data_generator.notation.ensemble_display import allocate, view_id


def project(source, display, *, page_count=1):
    source.validate()
    if source.view_projection is not None or source.ensemble_context is None:
        raise ValueError('ENSEMBLE_DISPLAY_ORIGINAL_SOURCE_REQUIRED')
    identity=view_id(display)
    plan=EnsembleDisplay.from_mapping(allocate(source.as_mapping(),display))
    view=ScoreView(identity,source.score_id,source.semantic_sha256,
        tuple(p.part_id for p in source.parts),tuple(p.part_id for p in source.parts),
        tuple((s.staff_id,s.number) for s in source.staves),
        printed_measure_tokens(source,identity,compress_rests=False),(),page_count,
        kind='ensemble_display',multi_rest_policy='disabled',ensemble_display=plan)
    result=replace(source,musical=replace(source.musical,view_projection=view))
    from .score_views import validate_view_projection
    validate_view_projection(result,source)
    result.validate()
    return result
