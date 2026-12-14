"""Policy-scoped music support and current-run observations, never registry promotion."""
from collections import Counter


def music_extensions(result, plan):
    from score_data_generator.notation.rhythm_section import POLICY as BAND, PHRASE_POLICY
    from score_data_generator.notation.pedal_policy import POLICY as PEDAL, POLICY_V2 as PEDAL_AXES
    from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID, kit_mapping
    specs={
        'rhythm_section': {'policy_id':BAND,'owner':'composition.rhythm_section',
            'families':['ensemble_score_bounded'],'instruments':['guitar','electric_bass','drumset'],
            'meters':[[4,4],[6,8]],'voices':'independent guitar and bass; two kit layers, simultaneous upper hits',
            'techniques':sorted(kit_mapping(METERED_KIT_MAP_ID)),
            'limits':'Explicit declarative-instruments-v2 rock_pop_fullkit only; sparse/medium/dense comping, bass and kit cells. Bounded tom fill; existing octave transposition retained. No grammar/TAB combination.'},
        'repedal': {'policy_id':PEDAL,'owner':'core.pedal_timeline',
            'families':['piano_vocal','piano_grand_staff with explicit polyphony'], 'instruments':['piano'],
            'meters':[[3,4],[4,4],[6,8]],'voices':'part-owned lower piano staff, independent exact musical-time anchors',
            'techniques':['down','change','up','native timestamp line fragments with qualified paired-hook V notch'],
            'limits':'3–6 ordered actions, 1/16 whole-note timestamp grid; common dynamics, slur/tie, one ottava and single-hand non-cross-staff fingering may coexist; hairpin uses existing continuity. Overlapping ordinary sustain owner on the same part/time is rejected. Source/part-view and system/page fragments require actual qualification; audio/MIDI sustain NOT_COMPUTED.'}}
    specs['rhythm_section_v2']={**specs['rhythm_section'], 'policy_id':PHRASE_POLICY,
        'limits':'Explicit declarative-instruments-v2 rock_pop_fullkit, at least eight bars. Eight-bar verse/contrast/fill/break/return form with actual full-bar rest and reentry; sparse/medium/dense guitar, bass and two kit voices. Guitar/bass TAB uses common playable pre-event voicing, distinct strings, capo/fret bounds and octave transposition once. At most two companion views; no general notation/grammar or arbitrary TAB technique combination.'}
    specs['independent_pedals']={**specs['repedal'],'policy_id':PEDAL_AXES,
        'techniques':['sustain full/half/off and repedal','sostenuto on/off','una corda/tre corde'],
        'limits':'Explicit 2–32 actions on three separate axes. Exact closed transitions and source-owned labels; each native line and page fragment ends at the next action of its own axis. Ordinary sustain overlap rejected. Pedal resonance/audio/MIDI and human performance NOT_COMPUTED.'}
    parents={p['score_id']:p for p in plan.parents} if plan else {}
    for field,spec in specs.items():
        request_field='rhythm_section' if field=='rhythm_section_v2' else 'repedal' if field=='independent_pedals' else field
        selected={key:p for key,p in parents.items() if p.get('intent',{}).get(request_field,{}).get('policy_id')==spec['policy_id']}
        states=Counter();fonts=Counter();meters=Counter()
        for key,parent in selected.items():
            outcome=result.get('outcomes',{}).get(key,{})
            status=outcome.get('status','NOT_OBSERVED');states[status]+=1
            if status!='PASSED':continue
            meters[f"{parent['intent']['meter_count']}/{parent['intent']['meter_unit']}"]+=1
            metadata=outcome['metadata']
            for view in (metadata,*(v['metadata'] for v in metadata.get('score_views',[]))):
                for render in view.get('renders',[]):fonts[render['font_id']]+=1
        spec.update(implementation='BOUNDED_IMPLEMENTED',request_field='music.'+request_field,
            selected_parents=len(selected),outcomes=dict(states),accepted_meter_parents=dict(meters),
            accepted_font_view_renders=dict(fonts),
            observation='RECORDED' if states['PASSED'] else 'REJECTED_ONLY' if states['REJECTED'] else 'NOT_OBSERVED',
            unlisted_font_or_combination='SUPPORTED_UNOBSERVED_REQUIRES_ACTUAL_QUALIFICATION',
            performance='NOT_COMPUTED',recognition='NOT_COMPUTED')
    return specs
