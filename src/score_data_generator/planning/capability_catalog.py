"""Routing eligibility over existing owners, distinct from recorded products.

These are responsibility groups, not another symbol vocabulary. Concrete target
names/attachments are supplied by the existing notation registry.
"""
from score_data_generator.notation.capability_routing import resolve

# group, public selector, required capabilities, dependency, semantic owner,
# MEI carrier owner, final geometry owner, portable reader owner
ROWS = (
 ('A01','notation.occurrence_plan',('pitched','typed_unpitched'),'eligible anchors; selected attachment and priority','core/notation_occurrences','mei/controls','rendering/occurrence_layout','dataset/notation_occurrences'),
 ('A02','notation.occurrence_plan',('point_expression','unpitched_technique'),'attack; compatible modifier set','core/notation_occurrences','mei/controls','rendering/occurrence_layout','dataset/notation_occurrences'),
 ('A03','notation.occurrence_plan',('pitched','typed_unpitched'),'note/rest/boundary owner; no invented performance hold','core/notation_occurrences','mei/controls','rendering/occurrence_layout','dataset/notation_occurrences'),
 ('A04','notation.occurrence_plan',('pitched',),'grace/ornament pitch and explicit auxiliary spelling','core/notation_occurrences','mei/controls','rendering/occurrence_layout','dataset/notation_occurrences'),
 ('A05','notation.occurrence_plan',('polyphonic',),'actual chord leaves; optional two-staff anchor','core/notation_occurrences','mei/controls','rendering/occurrence_layout','dataset/notation_occurrences'),
 ('A06','notation.occurrence_plan',('pitched','typed_unpitched'),'single/pair endpoints; measured versus unresolved unmeasured time','core/notation_occurrences','mei/controls','rendering/occurrence_layout','dataset/notation_occurrences'),
 ('A07','notation.occurrence_plan',('pitched','typed_unpitched'),'text/number/editorial versus performed pitch','core/notation_occurrences','mei/controls','rendering/occurrence_layout','dataset/notation_occurrences'),
 ('B01','grammar.metric_rhythm',('pitched',),'bounded rational tree; Fraction closure','core/metric_rhythm','mei/general','rendering/rational_boundaries','dataset/rational_tuplets'),
 ('B02','grammar.metric_rhythm',('pitched',),'same group across bar/system/page; fragment owners','core/metric_rhythm','mei/general','rendering/rational_boundaries','dataset/rational_boundaries'),
 ('B03','grammar.meter_timeline',('pitched',),'Fraction boundaries; no other state reset','core/grouped_time_v2','mei/general','rendering/rational_boundaries','dataset/meter_timeline'),
 ('B04','time_controls',('pitched',),'tempo owner and explicit metric equality','core/time_controls','mei/general','rendering/tempo_curve','dataset/tempo_curve'),
 ('B05','navigation',('pitched','typed_unpitched'),'finite visits/endings; printed order separate','core/navigation_plan','mei/navigation','execution/clean_page_quality','dataset/navigation'),
 ('B06','navigation',('pitched','typed_unpitched'),'restore active state at actual visits; tie boundaries','core/navigation_plan','mei/navigation','execution/clean_page_quality','dataset/metrical_visits'),
 ('C01','ossia',('pitched',),'alternative source replaces a span, not cue or extra attack','core/ossia','mei/ossia','rendering/ossia_layout','dataset/ossia'),
 ('C02','ossia',('pitched',),'partial one/two-staff surfaces; selected page/frame','core/ossia','mei/ossia','rendering/ossia_layout','dataset/ossia_geometry'),
 ('C03','ossia,views',('pitched',),'written view and exact alternative interval','core/ossia','mei/ossia','rendering/ossia_layout','dataset/ossia'),
 ('C04','views.cue_overlay',('pitched',),'donor/target silence, transposition and reentry','core/part_cues','mei/part_cue','rendering/part_cue','dataset/part_cue_overlay'),
 ('D01','ensemble_context',('pitched',),'player/instrument/part/voice distinct','core/ensemble_context','mei/ensemble_display','rendering/ensemble_surfaces','dataset/ensemble_context'),
 ('D02','ensemble_context',('pitched',),'released change time; active written/sounding/key','core/ensemble_context','mei/ensemble_display','rendering/ensemble_surfaces','dataset/ensemble_context'),
 ('D03','ensemble_context',('bowing',),'section subgroup identities; two native observed/three source-only','core/ensemble_context','mei/ensemble_display','rendering/ensemble_surfaces','dataset/ensemble_display'),
 ('D04','views.ensemble_views',('pitched',),'two eligible players; plural glyph owners','core/ensemble_display','mei/ensemble_display','rendering/ensemble_surfaces','dataset/ensemble_display'),
 ('D05','views.ensemble_views',('pitched',),'original parts and display allocation; no new music','core/ensemble_display','mei/ensemble_display','rendering/ensemble_surfaces','dataset/ensemble_display'),
 ('E01','instrument_techniques',('harmonic',),'base/touch/sounding; legal string resource','core/instrument_techniques','mei/harmonics','visual/harmonics','dataset/harmonics'),
 ('E02','instrument_techniques',('bowing',),'double-stop/technique state and compatible bowing','core/instrument_techniques','mei/general','rendering/technique_layout','dataset/instrument_techniques'),
 ('E03','instrument_techniques',('wind_state',),'monophonic wind/brass state and gesture endpoints','core/instrument_techniques','mei/general','rendering/technique_layout','dataset/instrument_techniques'),
 ('E04','tablature',('fretted',),'string/fret/hand, barre and mutually compatible states','core/tablature_techniques','mei/general','rendering/guitar_instructions','dataset/guitar_instructions'),
 ('E05','tablature',('fretted',),'bend/tie continuity and actual harmonic leaf','core/tab_bends','mei/general','rendering/tab_harmonic','dataset/tab_bends'),
 ('E06','percussion,instrument_techniques',('typed_unpitched','pitched_mallet'),'typed hit versus pitched mallet; rudiment/roll owners','core/percussion','mei/general','rendering/technique_layout','dataset/instrument_techniques'),
 ('E07','repedal',('pedal',),'independent pedal states; explicit acoustic unknowns','core/pedal_timeline','mei/pedal_timeline','rendering/pedal_notch','dataset/pedal_timeline'),
 ('E08','instrument_techniques',('pitched','typed_unpitched'),'sound versus label/head/gesture state','core/instrument_techniques','mei/general','rendering/technique_layout','dataset/instrument_techniques'),
 ('F01','composition,notation,page_layout',('polyphonic',),'all selected hand/finger/display/time/geometry guards','core/score','mei/general','execution/clean_page_quality','dataset/source'),
 ('F02','instrumentation,notation,views',('pitched','typed_unpitched'),'applicable part complexity; original parts','core/score','mei/general','execution/clean_page_quality','dataset/source'),
 ('F03','support',('pitched','typed_unpitched'),'requestability, selection and observation are different axes','core/score','mei/general','execution/clean_page_quality','dataset/source'),
 ('F04','views,capture',('pitched','typed_unpitched'),'source/staff/frame/mask/child lineage','core/score_views','mei/general','execution/clean_page_quality','dataset/graph'),
)


def catalog(selection):
    from score_data_generator.notation.registry import control_vocabulary
    route = resolve(selection)
    tags = set().union(*(set(p.capabilities) for p in route.parts))
    rows = []
    for identity, request, needs, dependency, typed, mei, geometry, reader in ROWS:
        possible = bool(tags.intersection(needs))
        structural = identity[0] in 'BCD' or identity in ('A05','A06','E01','E05','F01','F02','F04')
        rows.append({'id': identity, 'public_request': request, 'codec': 'core/score_codec',
            'typed_owner': typed, 'mei_owner': mei, 'geometry_owner': geometry, 'reader_owner': reader,
            'eligibility': {'any_capability': list(needs), 'actual_route_capability_match': possible},
            'dependency_and_conflict': dependency,
            'eligibility_status': ('UNSUPPORTED_COMBINATION' if not possible else
                'REQUIRED_WITH_DEPENDENCIES' if structural else 'AUTO_ELIGIBLE'),
            'selection_status': 'DECLARED_ONLY', 'new_source_observation': 'NOT_REQUESTED',
            'new_native_observation': 'NOT_RUN', 'historical_verdict_modified': False})
    return {'policy_id': 'capability-catalog-v2', 'logical_family': route.logical_family,
        'eligibility_is_not_a_sampler_or_product_claim': True, 'groups': rows,
        'symbol_vocabulary': [{'target': s.feature_key, 'attachments': list(s.attachments),
            'scope': s.request_scope, 'common_request': s.common_request} for s in
            control_vocabulary(include_percussion=True, include_piano_marks=True, include_opt_in=True)]}
