"""Music-preserving encoded page/system packing for explicit page policies."""
from .engraving import EngravingPlan
from .layout import LayoutFeatures, SystemLayout
from .page_layout import PageLayout, FORMATS, body_system_estimate
from .harmony_display import is_displayed


def printable_engraving(score, policy, pages, engraving_seed=0, *, source=None):
    policy = policy if isinstance(policy, PageLayout) else PageLayout.from_mapping(policy)
    policy.validate()
    exact_breaks = policy.exact_breaks
    if policy.document_context is not None:
        from .page_fit import derive_candidates
        derive_candidates(score, policy, pages)
        exact_breaks = policy.document_context.candidates[0]
    if policy.fit_policy is not None:
        from dataclasses import replace
        from .page_fit import derive_candidates, apply_candidate
        plan=derive_candidates(score,policy,pages)
        base=printable_engraving(score,replace(policy,fit_policy=None,systems_per_page=plan['candidates'][0]['systems']),pages,engraving_seed,source=source)
        base=replace(base,layout=replace(base.layout,page_layout=policy))
        return apply_candidate(score,base,plan['candidates'][0])
    from score_data_generator.notation.repeat_display import printed_tokens
    projection = score.view_projection
    token_rows=printed_tokens(score,{'page_layout':policy.as_mapping()})
    repeat_tokenized=any(t['kind']=='measure_repeat' for t in token_rows)
    tokens=tuple(tuple(t['source_measure_numbers']) for t in token_rows)
    from score_data_generator.notation.document_context import LONG_POLICY
    page_cap = 16 if (policy.document_context is not None
        and policy.document_context.policy_id == LONG_POLICY) else 4
    if not 1 <= pages <= page_cap or len(tokens) < pages:
        raise ValueError("PRINTABLE_PAGE_TOKEN_BUDGET")
    from .compact_satb import typed_display_staves
    display_staves = len(typed_display_staves(score))
    harmony_lane = display_staves == 1 and any(is_displayed(score, h) for h in score.harmonies)
    target = policy.systems_per_page or body_system_estimate(display_staves, page_format=policy.page_format,
        string_score=bool(score.musical and score.musical.tablature),
        tablature=bool(score.musical and score.musical.tablature and score.musical.tablature.view_kind == "tablature"),
        sticking=score.profile.is_percussion, polyphony=getattr(score.musical, "polyphony", None) is not None,
        # Printed chord symbols need an annotation lane like lyrics. Account
        # for actual display ownership only in packing; the already planned
        # source length, notes, font and explicit system overrides stay fixed.
        harmony=harmony_lane)
    packed = None
    from score_data_generator.notation.rhythm_section import PHRASE_POLICY
    band = getattr(score.musical, "rhythm_section", None)
    combinations = (band is not None and band.policy.policy_id == PHRASE_POLICY
        or getattr(score.musical, "pedal_timeline", None) is not None and getattr(score.musical, "notation", None) is not None)
    if ((getattr(score.musical, "polyphony", None) is not None or combinations or harmony_lane)
            and not exact_breaks and not policy.systems_per_page):
        from .notation_packing import balanced_token_lines, measure_pressures
        packed = balanced_token_lines(tokens, measure_pressures(score,
            tuplet_labels=harmony_lane),
            min(target * pages, len(tokens)))
    systems, cursor = [], 0
    for page in range(pages):
        if policy.document_context is not None or (repeat_tokenized and exact_breaks):
            # Declared sizes count original bars, whereas allocation consumes
            # complete printed tokens. Never split a multiRest across systems.
            if len(exact_breaks)!=pages:
                raise ValueError('EXACT_BREAKS_PAGE_LENGTH_MISMATCH')
            sizes=[];local=[]
            bar_cursor=sum(sum(p) for p in exact_breaks[:page])
            for bar_count in exact_breaks[page]:
                members=set(range(bar_cursor+1,bar_cursor+bar_count+1))
                chosen=[t for t in tokens if set(t)<=members]
                if {n for t in chosen for n in t}!=members:raise ValueError('DOCUMENT_CONTEXT_SPLIT_PRINT_TOKEN')
                sizes.append(len(chosen));local.extend(chosen);bar_cursor+=bar_count
        elif packed is not None:
            page_lines = packed[len(packed) * page // pages:len(packed) * (page + 1) // pages]
            members = {n for line in page_lines for n in line}
            local = tuple(token for token in tokens if token[0] in members)
            sizes = tuple(sum(token[0] in line for token in local) for line in page_lines)
        elif exact_breaks:
            if len(exact_breaks) != pages or any(len(t) != 1 for t in tokens):
                raise ValueError("EXACT_BREAKS_REQUIRE_UNCOMPRESSED_MEASURES")
            sizes = exact_breaks[page]
            local = tokens[cursor:cursor + sum(sizes)]
            if sum(sizes) != len(local):
                raise ValueError("EXACT_BREAKS_PAGE_LENGTH_MISMATCH")
        else:
            local = tokens[len(tokens) * page // pages:len(tokens) * (page + 1) // pages]
            count = min(target, len(local))
            sizes = tuple(len(local) * (i + 1) // count - len(local) * i // count for i in range(count))
            if max(sizes) > 6:
                raise ValueError("PRINTABLE_HORIZONTAL_MEASURE_BUDGET")
        offset = 0
        for size in sizes:
            numbers = tuple(n for t in local[offset:offset + size] for n in t)
            offset += size
            ordinal = len(systems) + 1
            suffix = "_" + projection.view_id if projection else ""
            systems.append(SystemLayout(f"sys_{score.score_id}{suffix}_{ordinal:03d}", ordinal, page + 1, numbers))
        cursor += offset
    if cursor != len(tokens):
        raise ValueError("PRINTABLE_MEASURE_MEMBERSHIP")
    from .grouped_layout import grouped_time_layout
    from score_data_generator.mei.readability_hints import native_policy_for_score
    layout = LayoutFeatures(engraving_seed=engraving_seed, page_layout=policy,
        native_readability=native_policy_for_score(score),
        time_control_layout=grouped_time_layout(score) if score.profile.is_grouped or score.time_controls else None)
    width, height = FORMATS[policy.page_format]
    from .state_display import StateDisplayPolicy
    state_display = source.state_display if source else (StateDisplayPolicy() if score.piano_display_plan is not None else None)
    result = EngravingPlan(score.score_id, score.semantic_sha256,
        source.font_id if source else "bravura", source.font_family if source else "Bravura",
        tuple(systems), profile="modern_full_score_core_v2", page_width=width, page_height=height, layout=layout,
        state_display=state_display)
    result.validate(score)
    return result
