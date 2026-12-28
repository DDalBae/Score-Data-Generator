"""Pure declaration and event-ownership rules for explicit expression occurrences.

This module consumes canonical source facts. It neither composes events nor
imports a producer, renderer or image dependency.
"""
from copy import deepcopy
from fractions import Fraction
import re

from .registry import control_spec
from .phrase_expression import LEVEL_TARGETS

POLICY = "anchored-expression-plan-v1"
PART_POLICY = "anchored-expression-plan-v2"
PIANO_POLICY = "anchored-piano-expression-plan-v1"
CONTEXT_POLICY = 'strategy-context-expression-v1'
CONTEXT_POLICY_V2 = 'strategy-context-expression-v2'
RESOURCE_CONTEXT = 'strategy-capability-expression-v1'
CONTEXT_POLICIES = (CONTEXT_POLICY, CONTEXT_POLICY_V2, RESOURCE_CONTEXT)
RESOURCE_POINTS = frozenset({*(f'dynamic:{v}' for v in ('pp','mp','ff')),
    'articulation:marcato','articulation:staccatissimo','articulation:upbow','articulation:downbow',
    'fermata:normal','ornament:trill','ornament:mordent','ornament:turn','tremolo_single:measured'})
POINT_TARGETS = LEVEL_TARGETS | frozenset({
    "articulation:staccato", "articulation:tenuto", "articulation:accent"})
HAIRPIN_TARGETS = frozenset({"hairpin:cres", "hairpin:dim"})
ROLES = frozenset({"melody", "broken_chord", "bass"})


def _object(value, fields, code):
    if type(value) is not dict or set(value) != set(fields):
        raise ValueError(code)


def _anchor(value, *, part_aware=False, piano_inner=False, resource_context=False, measure_count=8):
    exact = resource_context and type(value) is dict and value.get("event_selector") == "pitched_at_onset"
    _object(value, {"voice_role", "measure_index", "event_selector"} | ({"part_id"} if part_aware else set())
        | ({"onset"} if exact else set()), "EXPRESSION_PLAN_ANCHOR_FIELDS")
    if exact:
        onset = value["onset"]
        if (type(onset) is not dict or set(onset) != {"numerator", "denominator"}
                or any(type(n) is not int for n in onset.values())
                or onset["numerator"] < 0 or onset["denominator"] < 1
                or Fraction(**onset).denominator != onset["denominator"]):
            raise ValueError("EXPRESSION_PLAN_ONSET")
    if part_aware and (type(value["part_id"]) is not str or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,39}", value["part_id"]) is None):
        raise ValueError("EXPRESSION_PLAN_PART_ID")
    roles = ROLES | {"support"} if part_aware or piano_inner else ROLES
    if resource_context:
        # The contextual planner already binds these roles to actual registry
        # parts. Historical explicit anchor schemas retain their closed roles.
        roles = roles | {"block_chord", "vocal_melody", "rhythm"}
    selectors = {"first_pitched", "last_pitched"}
    if value["voice_role"] in ("melody", "broken_chord", "bass"):
        selectors.add("response_attack")
    if (type(value["voice_role"]) is not str or value["voice_role"] not in roles
            or type(value["measure_index"]) is not int or not 1 <= value["measure_index"] <= measure_count
            or type(value["event_selector"]) is not str
            or not exact and value["event_selector"] not in selectors):
        raise ValueError("EXPRESSION_PLAN_ANCHOR_VALUE")


def normalize_plan(value, targets=None, *, measure_count=8, contextual=False, resource_context=False):
    """Validate the closed request and return array-order-independent bytes."""
    if type(value) is dict and value.get('policy_id') in CONTEXT_POLICIES:
        _object(value, {'policy_id','points','hairpins','density','technique_targets'}, 'EXPRESSION_CONTEXT_FIELDS')
        if value['points'] != [] or value['hairpins'] != [] or value['density'] not in ('sparse','normal','rich'):
            raise ValueError('EXPRESSION_CONTEXT_SELECTION')
        if (type(value['technique_targets']) is not list or value['technique_targets'] != sorted(set(value['technique_targets']))
                or not set(value['technique_targets']) <= ({'breath:comma','pedal:span'} | RESOURCE_POINTS
                    if value['policy_id'] == RESOURCE_CONTEXT else {'breath:comma','pedal:span'})):
            raise ValueError('EXPRESSION_CONTEXT_TECHNIQUES')
        if targets is not None and sorted(targets) != context_targets(value['density'],value['technique_targets'], policy=value['policy_id']):
            raise ValueError('EXPRESSION_PLAN_TARGET_UNION')
        return deepcopy(value)
    _object(value, {"policy_id", "points", "hairpins"}, "EXPRESSION_PLAN_FIELDS")
    if (value["policy_id"] not in {POLICY, PART_POLICY, PIANO_POLICY} or type(value["points"]) is not list
            or type(value["hairpins"]) is not list or len(value["points"]) > 16
            or len(value["hairpins"]) > (8 if contextual else 4) or not value["points"] and not value["hairpins"]):
        raise ValueError("EXPRESSION_PLAN_POLICY_OR_COUNT")
    identities, used = set(), set()
    for name, allowed in (("points", POINT_TARGETS | (RESOURCE_POINTS if resource_context else set()) | ({'breath:comma'} if contextual else set())),
                          ("hairpins", HAIRPIN_TARGETS | ({'pedal:span'} if contextual else set()))):
        for row in value[name]:
            _object(row, {"id", "target", "anchor"} if name == "points" else
                {"id", "target", "start", "end"}, "EXPRESSION_PLAN_OCCURRENCE_FIELDS")
            # The same bounded ASCII identifier grammar as explicit part and
            # ensemble occurrence IDs; no request-specific relaxed spelling.
            if (type(row["id"]) is not str
                    or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,39}", row["id"]) is None
                    or row["id"] in identities):
                raise ValueError("EXPRESSION_PLAN_OCCURRENCE_ID")
            if type(row["target"]) is not str or row["target"] not in allowed:
                raise ValueError("EXPRESSION_PLAN_TARGET")
            identities.add(row["id"])
            used.add(row["target"])
            for key in (("anchor",) if name == "points" else ("start", "end")):
                _anchor(row[key], part_aware=value["policy_id"] == PART_POLICY,
                    piano_inner=value['policy_id'] == PIANO_POLICY,
                    resource_context=resource_context, measure_count=measure_count)
            if name == "hairpins" and value["policy_id"] == PART_POLICY and (row["start"]["part_id"] != row["end"]["part_id"] or row["start"]["voice_role"] != row["end"]["voice_role"]):
                raise ValueError("EXPRESSION_PLAN_CROSS_PART_HAIRPIN")
    if targets is not None and (type(targets) not in {list, tuple}
            or any(type(target) is not str for target in targets)
            or len(targets) != len(set(targets)) or set(targets) != used):
        raise ValueError("EXPRESSION_PLAN_TARGET_UNION")
    return {"policy_id": value["policy_id"], **{name: sorted(deepcopy(value[name]), key=lambda row: row["id"])
        for name in ("points", "hairpins")}}


def _time(event):
    value = event["onset"]
    if isinstance(value, Fraction):
        return event["measure_index"], value
    _object(value, {"numerator", "denominator"}, "EXPRESSION_PLAN_EVENT_ONSET")
    if (type(value["numerator"]) is not int or type(value["denominator"]) is not int
            or value["denominator"] <= 0):
        raise ValueError("EXPRESSION_PLAN_EVENT_ONSET")
    return event["measure_index"], Fraction(value["numerator"], value["denominator"])


def resolve_plan(source, plan, *, systems=None, document_context=False, _attachment_filter=True):
    """Replay exact occurrence-to-control ownership from existing attacks only."""
    if hasattr(source, "as_mapping"):
        source = source.as_mapping()
    contextual = type(plan) is dict and plan.get('policy_id') in CONTEXT_POLICIES
    resource_context = type(plan) is dict and plan.get('policy_id') == RESOURCE_CONTEXT
    if contextual:
        plan = _context_occurrences(source, normalize_plan(plan))
    from .sectional_form import selected_v2
    from .beat_repeats import selected_v2 as beat_v2
    plan = normalize_plan(plan, measure_count=len(source['measures']) if contextual or selected_v2(source) or beat_v2(source.get('beat_repeats', {}).get('policy')) else 8,contextual=contextual,resource_context=resource_context)
    if plan['policy_id'] == PIANO_POLICY:
        from .phrase_texture import selected, PIANO_POLICY as TEXTURES
        if (source.get('family') != 'piano_grand_staff' or not selected(source.get('score_variation'))
                or source.get('polyphony', {}).get('policy', {}).get('policy_id') != TEXTURES):
            raise ValueError('EXPRESSION_PLAN_PIANO_INNER_CONTEXT')
    events = {row["event_id"]: row for row in source["events"]}
    staves = {row["staff_id"]: row for row in source["staves"]}
    voices = {row["voice_id"]: row for row in source["voices"]}
    parts = {row["part_id"]: row for row in source["parts"]}
    if any(len(rows) != len(source[name]) for rows, name in
            ((events, "events"), (staves, "staves"), (voices, "voices"), (parts, "parts"))):
        raise ValueError("EXPRESSION_PLAN_DUPLICATE_SOURCE_OWNER")
    from .score_display import compact_voice_staves, display_part_matches
    compact_staves = compact_voice_staves(source)
    measure_numbers = {row["number"] for row in source["measures"]}
    tied_continuations = {identity for row in source.get("relations", []) if row.get("kind") == "tie"
        for identity in row["event_ids"][1:]}

    part_aware = plan["policy_id"] == PART_POLICY
    if part_aware:
        declared_parts = {p["part_id"] for p in source.get("instrumentation", {}).get("parts", [])}
        if contextual:
            declared_parts = {p['part_id'] for p in source['composition_strategy']['topology']['parts']}
        for name in ("points", "hairpins"):
            for row in plan[name]:
                for key in (("anchor",) if name == "points" else ("start", "end")):
                    if row[key]["part_id"] not in declared_parts:
                        raise ValueError("EXPRESSION_PLAN_UNDECLARED_PART")
        if not set(parts) <= declared_parts or (source.get("view_projection") is None and set(parts) != declared_parts):
            raise ValueError("EXPRESSION_PLAN_SOURCE_PART_MEMBERSHIP")
    tied_notes = {nid for row in source.get("relations", []) if row.get("kind") == "tie" for nid in row.get("note_ids", [])[1:]}

    def anchor(value):
        candidates = [row for row in voices.values() if row["role"] == value["voice_role"]
            and (not part_aware or staves[row["semantic_staff_id"]]["part_id"] == value["part_id"])]
        if len(candidates) != 1:
            raise ValueError("EXPRESSION_PLAN_ROLE_NOT_UNIQUE")
        if value["measure_index"] not in measure_numbers:
            raise ValueError("EXPRESSION_PLAN_MEASURE_ABSENT")
        voice = candidates[0]
        selector = value["event_selector"]
        attacks = [row for row in events.values() if row["voice_id"] == voice["voice_id"]
            and row["measure_index"] == value["measure_index"] and row["kind"] in {"note", "chord"}
            and row["notes"] and row.get("sound_kind", "pitched") == "pitched"
            and (any(n["note_id"] not in tied_notes for n in row["notes"])
                if part_aware or selector == "response_attack" else row["event_id"] not in tied_continuations)]
        if selector in ("pitched_at_onset", "response_attack"):
            if selector == "response_attack":
                replies = [r for r in source.get('score_variation', {}).get('development', {}).get('interactions', ())
                    if r['mode'] in ('held_answer', 'handoff') and r['measure_index'] == value['measure_index']
                    and r['responder'] == voice['voice_id'] and r['responder_role'] == voice['role']]
                if len(replies) != 1:
                    raise ValueError("EXPRESSION_PLAN_RESPONSE_OWNER")
                onset = Fraction(*replies[0]['response_onset'])
            else:
                onset = Fraction(**value["onset"])
            attacks = [row for row in attacks if _time(row)[1] == onset]
            if len(attacks) != 1:
                raise ValueError("EXPRESSION_PLAN_EXACT_ATTACK")
        if not attacks:
            raise ValueError("EXPRESSION_PLAN_NO_PITCHED_ATTACK")
        attacks.sort(key=lambda row: (_time(row), row["event_id"]))
        event = attacks[0 if value["event_selector"] == "first_pitched" else -1]
        if (event["semantic_staff_id"] not in staves or event["display_staff_id"] not in staves
                or event["semantic_staff_id"] != voice["semantic_staff_id"]):
            raise ValueError("EXPRESSION_PLAN_STAFF_VOICE_OWNER")
        part = staves[event["semantic_staff_id"]]["part_id"]
        if (part not in parts or not display_part_matches(event, staves, compact_staves)
                or "part_id" in voice and voice["part_id"] != part):
            raise ValueError("EXPRESSION_PLAN_PART_OWNER")
        return event, {"part_id": part, "semantic_staff_id": event["semantic_staff_id"],
            "display_staff_id": event["display_staff_id"], "voice_id": event["voice_id"]}

    result, occupied, intervals = [], set(), []
    for name in ("points", "hairpins"):
        for row in plan[name]:
            if part_aware and row["anchor" if name == "points" else "start"]["part_id"] not in parts:
                if source.get("view_projection") is None:
                    raise ValueError("EXPRESSION_PLAN_PART_ABSENT")
                continue
            first, owner = anchor(row["anchor"] if name == "points" else row["start"])
            kind, value = row["target"].split(":", 1)
            from .attachment_plan import active_instrument
            active = active_instrument(source, first)
            instrument=active['instrument_id']
            if (kind=='pedal' and instrument!='piano' or kind=='breath'
                    and 'breath' not in _technique_capabilities({**parts[owner['part_id']], 'instrument_id': instrument})):
                raise ValueError('EXPRESSION_CONTEXT_INSTRUMENT_CAPABILITY')
            if resource_context:
                from .instrument_resources import group
                from .instrument_techniques import BOW_DIRECTION_INSTRUMENTS
                family = group(instrument)
                if (value in ('upbow','downbow') and instrument not in BOW_DIRECTION_INSTRUMENTS
                        or kind == 'tremolo_single' and family != 'struck_pitched'):
                    raise ValueError('EXPRESSION_CONTEXT_INSTRUMENT_CAPABILITY')
            members = [first["event_id"]]
            if name == "points":
                key = (first["event_id"], kind)
                if key in occupied:
                    raise ValueError("EXPRESSION_PLAN_POINT_KIND_CONFLICT")
                occupied.add(key)
            else:
                last, end_owner = anchor(row["end"])
                if (owner != end_owner or _time(first) >= _time(last)
                        or last["measure_index"] - first["measure_index"] + 1 > 4):
                    raise ValueError("EXPRESSION_PLAN_HAIRPIN_ENDPOINTS")
                for voice, span_kind, start, end in intervals:
                    if voice == owner["voice_id"] and span_kind==kind and max(start, _time(first)) < min(end, _time(last)):
                        raise ValueError("EXPRESSION_PLAN_HAIRPIN_INTERIOR_OVERLAP")
                intervals.append((owner["voice_id"], kind, _time(first), _time(last)))
                members.append(last["event_id"])
            spec = control_spec(kind, value)
            # A clef/ottava display derivative owns its printed staff, while
            # the original attack still owns the expression identity.
            origin = source.get("piano_display_plan", {}).get("origin_score_id", source["score_id"])
            owner_id = source.get("composition", {}).get("principal_source_id", origin)
            control = {"control_id": "expression_" + owner_id + "_" + row["id"],
                "kind": kind, "value": value, "event_ids": members, "note_ids": [],
                "staff_id": owner["display_staff_id"], "voice_id": owner["voice_id"],
                "placement": "above" if kind in {"articulation","breath","fermata","ornament","tremolo_single"} else "below", "strokes": 2 if kind == 'tremolo_single' else None,
                "performance_policy": spec.performance_policy, "display_policy": "ordinary"}
            result.append({"occurrence_id": row["id"], "target": row["target"], "control": control,
                "owner": {**owner, "event_ids": members}})
    result.sort(key=lambda row: (_time(events[row["control"]["event_ids"][0]]),
        row["owner"]["voice_id"], row["control"]["event_ids"][0], row["occurrence_id"]))
    if _attachment_filter:
        from .attachment_plan import filter_expression_rows
        result, _ = filter_expression_rows(source, result)
    if systems is not None:
        _check_systems(result, events, systems, document_context=document_context)
    return result


def _check_systems(rows, events, systems, *, document_context=False):
    membership = {}
    for ordinal, system in enumerate(systems):
        numbers = system.measure_numbers if hasattr(system, "measure_numbers") else system["measure_numbers"]
        page = system.page_number if hasattr(system, "page_number") else system["page_number"]
        for number in numbers:
            if number in membership:
                raise ValueError("EXPRESSION_PLAN_SYSTEM_MEMBERSHIP")
            membership[number] = (page, ordinal)
    for row in rows:
        if not row["target"].startswith("hairpin:"):
            continue
        numbers = [events[identity]["measure_index"] for identity in row["control"]["event_ids"]]
        if any(number not in membership for number in numbers):
            raise ValueError("EXPRESSION_PLAN_SYSTEM_MEMBERSHIP")
        start, end = (membership[number] for number in numbers)
        if ((not document_context and start[0] != end[0])
                or not 0 <= end[1] - start[1] <= (7 if document_context else 1)):
            raise ValueError("EXPRESSION_PLAN_SYSTEM_BREAK_LIMIT")


def validate_system_breaks(source, systems, *, document_context=False):
    if hasattr(source, "as_mapping"):
        source = source.as_mapping()
    plan = (source.get("musical_notation") or {}).get("expression_plan")
    if plan is not None:
        resolve_plan(source, plan, systems=systems, document_context=document_context)


def context_targets(density, techniques=(), *, policy=CONTEXT_POLICY):
    if density not in ('sparse','normal','rich'):
        raise ValueError('EXPRESSION_CONTEXT_DENSITY')
    if policy in (CONTEXT_POLICY_V2, RESOURCE_CONTEXT):
        # Admitted vocabulary, not a claim every score prints every symbol.
        return sorted(set(['dynamic:p','dynamic:mf','dynamic:f','hairpin:cres','hairpin:dim',*techniques] +
            (['dynamic:pp','dynamic:mp','dynamic:ff'] if policy == RESOURCE_CONTEXT else []) +
            ([] if density=='sparse' else ['articulation:accent','articulation:tenuto',
                'articulation:staccato','relation:slur'])))
    if policy != CONTEXT_POLICY:
        raise ValueError('EXPRESSION_CONTEXT_POLICY')
    return sorted(['dynamic:p','dynamic:f','hairpin:cres',*techniques] +
        ([] if density=='sparse' else ['articulation:accent','relation:slur']))


def _technique_capabilities(part, *, role=None):
    from .capability_routing import instrument_capabilities
    return instrument_capabilities(part['instrument_id'], part.get('role', role), part['part_id']).capabilities


def _context_occurrences(source, selection):
    """Derive anchors from the pre-event motif and role plan, not random IDs.

    Projection keeps this original plan; only controls owned by a retained
    part are materialized. The ordinary attachment owner still requires real
    fresh attacks and verifies span/part/staff/voice exclusivity.
    """
    if selection['policy_id'] in (CONTEXT_POLICY_V2, RESOURCE_CONTEXT):
        from .expression_trajectory import occurrences
        return occurrences(source, selection)
    strategy=source.get('composition_strategy', {})
    if strategy.get('selection', {}).get('policy_id') not in ('instrumental-section-strategy-v1',):
        raise ValueError('EXPRESSION_CONTEXT_STRATEGY_REQUIRED')
    topology=strategy.get('topology', {});voices={v['voice_id']:v for v in topology.get('voices', [])}
    parts={p['part_id']:p for p in topology.get('parts',[])}
    points=[];hairpins=[]
    maximum={'sparse':1,'normal':2,'rich':3}[selection['density']]
    for section in strategy['sections']:
        if sum(r['target']=='hairpin:cres' for r in hairpins)>=maximum:break
        interaction=next(r for r in strategy['interactions'] if r['section_id']==section['section_id'])
        voice=voices[interaction['leader_voice_id']]
        placements=[p for p in strategy['placements'] if p['placement_id']==interaction['call_placement_id']]
        if len(placements)!=1:raise ValueError('EXPRESSION_CONTEXT_CALL_OWNER')
        placement=placements[0]
        slots=[s for s in strategy['rhythm_slots'] if s.get('placement_id')==placement['placement_id'] and not s['rest']]
        if len(slots)<2:raise ValueError('EXPRESSION_CONTEXT_MOTIF_ATTACKS')
        # A motif reserves fresh attacks and carries emphasis before events.
        # First/last selectors retain ordinary public anchor semantics.
        first,last=slots[0],slots[-1]
        def anchor(slot, selector):
            return dict(part_id=voice['part_id'],voice_role=voice['role'],
                measure_index=slot['measure_index'],event_selector=selector)
        a=anchor(first,'first_pitched');b=anchor(last,'last_pitched')
        ident=section['section_id']
        points += [dict(id=ident+'_entry',target='dynamic:p',anchor=a),
            dict(id=ident+'_arrival',target='dynamic:f',anchor=b)]
        hairpins.append(dict(id=ident+'_tension',target='hairpin:cres',start=a,end=b))
        if selection['density']!='sparse':
            points.append(dict(id=ident+'_emphasis',target='articulation:accent',anchor=a))
        instrument=parts[voice['part_id']]['instrument_id']
        if 'pedal:span' in selection['technique_targets'] and instrument=='piano':
            hairpins.append(dict(id=ident+'_pedal',target='pedal:span',start=a,end=b))
        if ('breath:comma' in selection['technique_targets']
                and 'breath' in _technique_capabilities(parts[voice['part_id']], role=voice['role'])):
            points.append(dict(id=ident+'_release',target='breath:comma',anchor=b))
    if not hairpins:raise ValueError('EXPRESSION_CONTEXT_NO_ELIGIBLE_SECTION')
    actual={r['target'] for r in points+hairpins}
    if not set(selection['technique_targets']) <= actual:
        raise ValueError('EXPRESSION_CONTEXT_TECHNIQUE_NO_ELIGIBLE_MOTIF')
    return normalize_plan(dict(policy_id=PART_POLICY,points=points,hairpins=hairpins),
        measure_count=len(source['measures']),contextual=True)


def context_slurs(source, plan):
    """Automatic legato uses an actual uninterrupted material run.

    A dynamic trajectory may span rests; it is not automatically one legato
    phrase. Explicit relation/continuity requests remain separate authorities
    and may intentionally span a rest. This current automatic owner does not.
    """
    if hasattr(source,'as_mapping'):source=source.as_mapping()
    if plan.get('policy_id') not in CONTEXT_POLICIES or plan['density']=='sparse':return []
    targets={'hairpin:cres','hairpin:dim'} if plan['policy_id'] in (CONTEXT_POLICY_V2, RESOURCE_CONTEXT) else {'hairpin:cres'}
    from .expression_trajectory import slur_intents
    intentions = slur_intents(source, plan)
    resolved = resolve_plan(source, plan)
    controls=[(r['occurrence_id'],r['control']) for r in resolved
        if (r['target'] in targets or plan['policy_id'] == RESOURCE_CONTEXT
            and r['target'].startswith('dynamic:')) and r['occurrence_id'] in intentions]
    events={e['event_id']:e for e in source['events']}
    tied={r['note_ids'][1] for r in source['relations'] if r['kind']=='tie'}
    breaths={e for r in resolved if r['target'].startswith(('breath:', 'caesura:'))
        for e in r['control']['event_ids']}
    result=[]
    for occurrence_id, control in controls:
        at = lambda e: (e['measure_index'], Fraction(**e['onset']))
        endpoints = control['event_ids']
        if plan['policy_id'] == RESOURCE_CONTEXT:
            low, high = intentions[occurrence_id][0][0], intentions[occurrence_id][-1][-1]
            endpoints = [e['event_id'] for e in events.values()
                         if e['voice_id'] == control['voice_id'] and at(e) in (low, high)]
            if len(endpoints) != 2:
                raise ValueError('EXPRESSION_PHRASING_INTENT_UNREALIZED')
            endpoints.sort(key=lambda i: at(events[i]))
        actual_runs = phrasing_runs(source, control['voice_id'], endpoints, tied=tied, breaths=breaths)
        runs = [members for run in actual_runs for lower,upper in intentions[occurrence_id]
            if len(members := [e for e in run if lower <= at(e) <= upper]) >= 2]
        if not runs:
            raise ValueError('EXPRESSION_PHRASING_INTENT_UNREALIZED')
        # One bounded phrase per selected trajectory, chosen by real duration,
        # then attack count, then the earliest original source position.
        members=max(runs,key=lambda run:(sum(Fraction(**e['duration']) for e in run), len(run),
            -run[0]['measure_index'], -Fraction(**run[0]['onset'])))
        first,last=members[0],members[-1]
        result.append(dict(relation_id=control['control_id']+'_slur',kind='slur',
            event_ids=[first['event_id'],last['event_id']],
            note_ids=[next(n['note_id'] for n in reversed(e['notes']) if n['note_id'] not in tied)
                for e in (first,last)],staff_id=first['display_staff_id'],voice_id=control['voice_id'],
            value=None,ratio=None,beam_levels=[],breaks=[]))
    return result


def phrasing_runs(source, voice_id, endpoint_ids, *, tied=(), breaths=()):
    """Pure actual-event eligibility, reused by the independent source checks."""
    events={e['event_id']:e for e in source['events']}
    first,last=(events[i] for i in endpoint_ids)
    q=lambda value: Fraction(**value)
    prefix={};total=Fraction(0)
    for measure in source['measures']:
        prefix[measure['number']]=total
        total+=q(measure['duration'])
    at=lambda e: prefix[e['measure_index']]+q(e['onset'])
    lower,upper=at(first),at(last)
    strategy=source.get('composition_strategy') or {}
    materials={(s['voice_id'],s['measure_index'],q(s['onset'])):s.get('placement_id')
        for s in strategy.get('rhythm_slots',())}
    sections={m:s['section_id'] for s in strategy.get('sections',())
        for m in range(s['start_measure'],s['end_measure']+1)}
    runs=[];run=[];end=None;context=None
    for event in sorted((e for e in source['events'] if e['voice_id']==voice_id and lower<=at(e)<=upper),key=at):
        key=(sections.get(event['measure_index']),
            materials.get((voice_id,event['measure_index'],q(event['onset']))),event['display_staff_id'])
        fresh=[n for n in event['notes'] if n['note_id'] not in tied]
        if not event['notes'] or (end is not None and at(event)!=end) or (context is not None and key!=context):
            if len(run)>=2:runs.append(run)
            run=[]
        if fresh:run.append(event)
        end=at(event)+q(event['duration']);context=key
        if event['event_id'] in breaths:
            if len(run)>=2:runs.append(run)
            run=[];end=None;context=None
    if len(run)>=2:runs.append(run)
    return runs
