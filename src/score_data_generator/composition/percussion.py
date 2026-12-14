"""Bounded independent rhythmic constraints, feeding the common MEI pipeline."""
from score_data_generator.core.engraving import EngravingPlan
from score_data_generator.core.layout import LayoutFeatures, SystemLayout
from score_data_generator.core.score import Score
from score_data_generator.core.score_features import NotationFeatures, PercussionFeatures, ScoreProfile
from dataclasses import replace
from fractions import Fraction
import random
from score_data_generator.core.percussion import KIT, KIT_MAP_ID, PERCUSSION_FAMILIES
from score_data_generator.core.event_types import UnpitchedEvent, UnpitchedHit
from score_data_generator.core.music_types import NotatedDuration, Part, Relation, Staff, Voice
from score_data_generator.core.notation_features import DisplayMeasure, NotationControl, TonalState


def build_percussion_intent(family, *, measure_count=4, page_count=1, meter_count=4, meter_unit=4, percussion=None, page_layout=None, measure_repeats=None, time_controls=None, score_variation=None, notation=None):
    targets = ["sound:unpitched", "clef:percussion", "relation:beam", "articulation:accent"]
    if family == "drumset":
        targets += ["staff:five_line", "rhythm:simultaneous_hits", "notehead:x", "notehead:normal",
            "articulation:percussion_open", "articulation:percussion_closed"] + ["hit:" + name for name in KIT]
    else:
        targets += ["staff:single_line", "hit:snare", "notehead:normal", "tremolo_single:measured"]
    intent = {"schema_version": "omr-percussion-intent-v1", "kit_map_id": KIT_MAP_ID,
        "measure_count": measure_count, "meter_count": meter_count, "meter_unit": meter_unit,
        "targets": sorted(targets)}
    if percussion is not None:
        from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID
        intent.update(schema_version="omr-percussion-intent-v2", kit_map_id=METERED_KIT_MAP_ID,
                      pattern_policy=dict(percussion))
        if percussion["toms"]:
            targets.append("hit:tom")
        if percussion["sticking"]:
            targets.extend(("sticking:R", "sticking:L"))
        if percussion["measured_roll"]:
            targets.append("tremolo_single:measured")
        elif family == "percussion_single_line":
            targets.remove("tremolo_single:measured")
        intent["targets"] = sorted(set(targets))
    if page_layout is not None:
        from score_data_generator.planning.page_request import page_policy
        intent["page_layout"] = page_policy(page_layout)
    if measure_repeats is not None:
        from score_data_generator.notation.measure_repeats import normalize_policy
        intent["measure_repeats"] = normalize_policy(measure_repeats, measure_count)
    if time_controls is not None:
        from score_data_generator.notation.percussion_groove import normalize_tempo
        intent['time_controls'] = normalize_tempo(time_controls, (meter_count, meter_unit))
    if score_variation is not None:
        intent['score_variation']=score_variation
    if notation is not None:
        from score_data_generator.planning.notation_request import normalize_notation
        intent['notation'] = normalize_notation(notation, family, measure_count=measure_count)
        intent['targets'] = sorted(set(intent['targets']) | set(intent['notation']['targets']))
    validate_percussion_intent(intent, family, page_count)
    return intent


def validate_percussion_intent(intent, family, page_count):
    from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID
    metered = type(intent) is dict and intent.get("schema_version") == "omr-percussion-intent-v2"
    from score_data_generator.notation.percussion_groove import selected, context, normalize_tempo
    groove = selected(intent.get('pattern_policy')) if type(intent) is dict else False
    fields = {"schema_version", "kit_map_id", "measure_count", "meter_count", "meter_unit", "targets"}
    if 'notation' in intent:
        from score_data_generator.planning.notation_request import normalize_notation
        if normalize_notation(intent['notation'], family, measure_count=intent['measure_count']) != intent['notation']:
            raise ValueError('NONCANONICAL_PERCUSSION_NOTATION')
        fields.add('notation')
    if 'score_variation' in intent:
        from score_data_generator.notation.score_variation import normalize
        if not groove:
            raise ValueError('SCORE_VARIATION_KIT_REQUIRES_GROOVE')
        normalize(intent['score_variation']);fields.add('score_variation')
    if type(intent) is dict and "page_layout" in intent:
        from score_data_generator.planning.page_request import page_policy
        if page_policy(intent["page_layout"]) != intent["page_layout"]:
            raise ValueError("NONCANONICAL_PAGE_LAYOUT")
        fields.add("page_layout")
    if metered:
        fields.add("pattern_policy")
        spec = intent["pattern_policy"]
        if groove:
            context(spec, family, intent['measure_count'], (intent['meter_count'], intent['meter_unit']), intent.get('measure_repeats'))
            if normalize_tempo(intent.get('time_controls'), (intent['meter_count'], intent['meter_unit'])) != intent.get('time_controls'):
                raise ValueError('PERCUSSION_GROOVE_TEMPO_CANONICAL')
            fields.add('time_controls')
        elif (type(spec) is not dict or set(spec) != {"policy_id", "sticking", "measured_roll", "toms"} | ({"grace_plan"} if "grace_plan" in spec else set()) | ({'technique_plan'} if 'technique_plan' in spec else set())
                or spec["policy_id"] != "metered-drum-patterns-v1"
                or any(type(spec[key]) is not bool for key in ("sticking", "measured_roll", "toms"))
                or family == "percussion_single_line" and spec["toms"]):
            raise ValueError("INVALID_PERCUSSION_PATTERN_POLICY")
        if "grace_plan" in spec:
            from score_data_generator.notation.percussion_grace import normalize
            normalize(spec["grace_plan"])
        if 'technique_plan' in spec:
            from score_data_generator.notation.percussion_techniques import normalize
            normalize(spec['technique_plan'])
    if type(intent) is dict and "measure_repeats" in intent:
        from score_data_generator.notation.measure_repeats import normalize_policy, selected_owner, selected_v2
        policy = normalize_policy(intent["measure_repeats"], intent["measure_count"])
        if not groove and (family != "drumset" or not metered or not selected_v2(policy)
                or selected_owner(policy) != ("part_1", "voice_1_1")
                or (intent["meter_count"], intent["meter_unit"]) not in {(4, 4), (6, 8)}
                or spec["sticking"] or spec["measured_roll"] or "grace_plan" in spec or 'technique_plan' in spec):
            raise ValueError("PERCUSSION_MEASURE_REPEAT_V2_CONTEXT")
        fields.add("measure_repeats")
    if (type(intent) is not dict or set(intent) != fields
            or intent["schema_version"] != ("omr-percussion-intent-v2" if metered else "omr-percussion-intent-v1")
            or intent["kit_map_id"] != (METERED_KIT_MAP_ID if metered else KIT_MAP_ID)
            or family not in PERCUSSION_FAMILIES):
        raise ValueError("INVALID_PERCUSSION_INTENT")
    if (type(page_count) is not int or page_count not in {1, 2, 3} or
            type(intent["measure_count"]) is not int or not page_count * 2 <= intent["measure_count"] <= (intent["page_layout"]["max_measures"] if "page_layout" in intent else page_count * 6)
            or "page_layout" not in intent and intent["measure_count"] % page_count or
            type(intent["meter_count"]) is not int or type(intent["meter_unit"]) is not int
            or (intent["meter_count"], intent["meter_unit"]) not in ({(3, 4), (4, 4), (6, 8)} if metered else {(4, 4)})):
        raise ValueError("UNSUPPORTED_PERCUSSION_MEASURE_PAGE_OR_METER_BUDGET")
    if type(intent["targets"]) is not list or any(type(t) is not str for t in intent["targets"]) or sorted(set(intent["targets"])) != intent["targets"]:
        raise ValueError("INVALID_PERCUSSION_TARGETS")


def percussion_layout(score, page_count, engraving_seed=0):
    per_page = len(score.measures) // page_count
    systems = []
    for page in range(page_count):
        measures = tuple(range(page * per_page + 1, (page + 1) * per_page + 1))
        for offset in range(0, len(measures), 2):
            number = len(systems) + 1
            systems.append(SystemLayout(f"sys_{score.score_id}_{number:03d}", number, page + 1, measures[offset:offset + 2]))
    return EngravingPlan(score.score_id, score.semantic_sha256, 'bravura', 'Bravura', tuple(systems), layout=LayoutFeatures(engraving_seed=engraving_seed), profile='modern_full_score_core_v2')


def _repeat_kit_packets(intent, density, rng):
    """Allocate primitive hit/rest cells before assigning any event or leaf ID."""
    from .percussion_patterns import metered_bases, metered_instrument
    from score_data_generator.notation.measure_repeats import repeat_map
    repeated = repeat_map(intent["measure_repeats"])
    packets = {}
    beat = Fraction(3, 8) if intent["meter_unit"] == 8 else Fraction(1, 4)
    for number in range(1, intent["measure_count"] + 1):
        if number in repeated:
            packets[number] = packets[repeated[number]]
            continue
        bases = metered_bases(rng, intent["meter_count"], intent["meter_unit"], density, kick=False)
        onset, cells = Fraction(), []
        for ordinal, base in enumerate(bases):
            rest = ordinal == len(bases) - 1 and number % 2 == 0
            upper = metered_instrument(number, ordinal, toms=intent["pattern_policy"]["toms"])
            # Simultaneous kit leaves share this one event's metrical duration.
            instruments = () if rest else (("kick", upper) if onset % beat == 0 else (upper,))
            cells.append((base, rest, instruments))
            onset += Fraction(1, base)
        packets[number] = tuple(cells)
    return packets


def compose_percussion(request):
    from score_data_generator.contracts.composition_request import validate_request_fields
    validate_request_fields(request)
    family, identity, seed = request["family"], request["score_id"], request["seed"]
    pages = request.get("page_count", 1)
    intent = request.get("intent") or build_percussion_intent(family, page_count=pages, measure_count=pages * 4)
    validate_percussion_intent(intent, family, pages)
    metered = intent["schema_version"] == "omr-percussion-intent-v2"
    repeated_kit = "measure_repeats" in intent
    from score_data_generator.notation.percussion_groove import selected, plan as groove_plan
    groove = selected(intent.get('pattern_policy'))
    density = request.get("complexity", "medium")
    if density not in ({"sparse", "medium", "dense"} if metered else {"medium"}):
        raise ValueError("UNSUPPORTED_PERCUSSION_DENSITY")
    single = family == "percussion_single_line"
    parts = (Part("part_1", "snare" if single else "drumset", "Snare drum" if single else "Drum kit", "S.D." if single else "Dr.", "unpitched_percussion"),)
    staves = (Staff("staff_1", "part_1", 1, 1 if single else 5),)
    voices = (Voice("voice_1_1", "staff_1", 1, "snare_rhythm" if single else "cymbal_snare", "up"),)
    if not single and (not repeated_kit or groove):
        voices += (Voice("voice_1_2", "staff_1", 2, "kick_rhythm", "down"),)
    measure_duration = Fraction(intent["meter_count"], intent["meter_unit"])
    measures = tuple(DisplayMeasure(f"m_{identity}_{n:03d}", n, measure_duration, nominal_duration=measure_duration, display_number=str(n)) for n in range(1, intent["measure_count"] + 1))
    groups = (3, 3) if intent["meter_unit"] == 8 else (1,) * intent["meter_count"]
    states = (TonalState(f"state_{identity}_s1_m001", 1, Fraction(0), "staff_1", "perc", 1 if single else 3, 0,
                        intent["meter_count"], intent["meter_unit"], beat_groups=groups),)
    events, relations, controls = [], [], []
    rng = random.Random(seed)
    planned = groove_plan(seed, intent['pattern_policy'], (intent['meter_count'], intent['meter_unit']),
        intent.get('measure_repeats'), controlled=intent.get('score_variation')) if groove else None
    if planned is not None:
        from score_data_generator.core.percussion_groove import GroovePlan
        from score_data_generator.core.wire import _wire_value
        planned = _wire_value(GroovePlan,planned,'percussion.groove')
    groove_bars = {(b.measure_index,b.voice_id):b.cells for b in planned.bars} if planned else {}
    packets = _repeat_kit_packets(intent, density, rng) if repeated_kit and not groove else None
    technique_plan = intent.get('pattern_policy',{}).get('technique_plan')
    attack_indices = {}
    for measure in measures:
        for voice in voices:
            # Each voice occupies one exact whole-note measure. Independent
            # generated fills do not serialize simultaneous kick/cymbal hits.
            kick = voice.number == 2
            cells = ((8, 8), (16, 16, 16, 16), (8, 16, 16), (16, 16, 8))
            bases = ([cell.base for cell in groove_bars[measure.number,voice.voice_id]] if groove else
                [cell[0] for cell in packets[measure.number]] if repeated_kit else
                [4, 4, *rng.choice(((8, 8), (16, 16, 8), (8, 16, 16))), 4] if kick else
                [base for _ in range(3) for base in rng.choice(cells)] + [4])
            if metered and not repeated_kit and not groove:
                from .percussion_patterns import metered_bases
                bases = metered_bases(rng, intent["meter_count"], intent["meter_unit"], density, kick=kick)
            onset = Fraction(0)
            local = []
            for ordinal, base in enumerate(bases):
                eid = f"ev_{identity}_{voice.voice_id}_m{measure.number:03d}_{ordinal:03d}"
                rest = ordinal == (1 if kick else len(bases) - 1) and measure.number % 2 == 0
                instrument = "kick" if kick else "snare" if single else (
                    "cymbal" if ordinal == 0 and measure.number % 2 else
                    "open_hi_hat" if ordinal == 1 else "snare" if ordinal % 3 == 2 else "closed_hi_hat")
                if metered and not single and not kick:
                    from .percussion_patterns import metered_instrument
                    instrument = metered_instrument(measure.number, ordinal, toms=intent["pattern_policy"]["toms"])
                from score_data_generator.notation.percussion_registry import kit_mapping
                instruments = (instrument,)
                if groove:
                    instruments = groove_bars[measure.number,voice.voice_id][ordinal].instruments
                    rest = not instruments
                elif repeated_kit:
                    _, rest, instruments = packets[measure.number][ordinal]
                mapping = kit_mapping(intent["kit_map_id"])
                from score_data_generator.notation.percussion_techniques import selected_hit
                hits = []
                for i,name in enumerate(instruments if not rest else (),1):
                    key = measure.number, voice.voice_id, name
                    attack = attack_indices.get(key,0)
                    value = selected_hit(technique_plan,*key,attack,mapping[name])
                    hits.append(UnpitchedHit(eid if len(instruments)==1 else eid+'_n'+str(i),name,*value))
                    attack_indices[key] = attack+1
                hits = tuple(hits)
                technique = next((h.technique for h in hits if h.technique in {"open", "closed"}), "ordinary")
                duration = NotatedDuration(base)
                group = f"hitgroup_{identity}_m{measure.number}_{onset.numerator}_{onset.denominator}" if not rest else None
                event = UnpitchedEvent(eid, eid, measure.number, onset, duration.effective, duration,
                    "rest" if rest else "chord" if len(hits) > 1 else "note", hits, "staff_1", "staff_1", voice.voice_id,
                    simultaneous_hit_group_id=group)
                local.append(event)
                onset += duration.effective
                accent = not rest and not kick and ordinal == 0
                if planned and planned.exchange and measure.number == planned.exchange.measure_index:
                    exchange = planned.exchange
                    answer = voice.voice_id == exchange.response_voice_id
                    index = len(exchange.atom_bases) - 1 - exchange.accented_atom if answer else exchange.accented_atom
                    atoms = tuple(reversed(exchange.atom_bases)) if answer else exchange.atom_bases
                    accent_onset = (exchange.response_onset if answer else Fraction()) + sum(
                        (Fraction(1, b) for b in atoms[:index]), Fraction())
                    accent = not rest and event.onset == accent_onset
                if accent:
                    controls.append(NotationControl("accent_" + eid, "articulation", "accent", (eid,), (), "staff_1", voice.voice_id, performance_policy="ordinary_metrical"))
                if not rest and technique in {"open", "closed"}:
                    controls.append(NotationControl("tech_" + eid, "articulation", "percussion_" + technique, (eid,), (), "staff_1", voice.voice_id, performance_policy="ordinary_metrical"))
                roll = (single and not rest and ordinal == len(bases) - 1) if not metered else (
                    intent["pattern_policy"]["measured_roll"] and not kick and not rest and base == 4
                    and ordinal == len(bases) - (2 if intent["meter_unit"] == 8 else 1))
                if roll:
                    controls.append(NotationControl("roll_" + eid, "tremolo_single", "measured", (eid,), (), "staff_1", voice.voice_id, strokes=2))
                if metered and intent["pattern_policy"]["sticking"] and not kick and not rest and ordinal < 2:
                    controls.append(NotationControl("stick_" + eid, "sticking", "R" if ordinal == 0 else "L",
                        (eid,), (), "staff_1", voice.voice_id, placement="below", performance_policy="ordinary_metrical"))
            # Beam contiguous hit runs within one beat, using the common group
            # model and writer. Rests break a run; no special backend pipeline.
            groups = {}
            segment = 0
            for event in local:
                if groove and (not event.notes or event.notated_duration.base < 8):
                    segment += 1
                if event.notes and event.notated_duration.base >= 8:
                    beat_duration = Fraction(3, 8) if metered and intent["meter_unit"] == 8 else Fraction(1, 4)
                    beat_key = f'{int(event.onset / beat_duration)}_{segment}' if groove else int(event.onset / beat_duration)
                    groups.setdefault(beat_key, []).append(event)
            for beat, members in groups.items():
                if len(members) < 2:
                    continue
                bid = f"beam_{identity}_{voice.voice_id}_{measure.number}_{beat}"
                ids = tuple(e.event_id for e in members)
                local = [replace(e, beam_group_id=bid) if e.event_id in ids else e for e in local]
                relations.append(Relation(bid, "beam", ids, staff_id="staff_1", voice_id=voice.voice_id,
                    beam_levels=tuple(e.notated_duration.beam_level for e in members)))
            events.extend(local)
    grace_plan = intent.get("pattern_policy", {}).get("grace_plan")
    graces = ()
    if grace_plan is not None:
        from score_data_generator.notation.percussion_grace import anchors, typed
        from score_data_generator.core.notation_features import UnpitchedGraceNote, UnpitchedGraceGroup
        from score_data_generator.core.wire import json_value
        rows = anchors(grace_plan, json_value(tuple(events)))
        graces = tuple(UnpitchedGraceGroup("grace_"+e["event_id"],e["event_id"],tuple(
            UnpitchedGraceNote("grace_"+e["event_id"]+"_"+str(n+1),"snare",0,"normal","ordinary",38)
            for n in range(1 if r["kind"]=="flam" else 2))) for r,e in rows)
        grace_plan = typed(grace_plan)
    repeats = None
    if repeated_kit:
        from score_data_generator.core.measure_repeats import bind_repeats
        repeats = bind_repeats(identity, intent["measure_repeats"], measures, tuple(events), staves=staves, voices=voices)
    if groove:
        from .musical import make_time_controls
        time_controls = make_time_controls(identity, intent, staves)
    else:time_controls = ()
    from score_data_generator.planning.notation_request import notation_for_intent
    if technique_plan is not None:
        from score_data_generator.notation.percussion_techniques import anchors,typed,control_id
        from score_data_generator.core.wire import json_value
        for row,event,note in anchors(technique_plan,json_value(events)):
            control_identity=control_id(identity,row)
            controls.append(NotationControl(control_identity,'percussion_legend',row['technique'],
                (event['event_id'],),(note['note_id'],),event['display_staff_id'],event['voice_id']))
            if row['technique']=='ghost':
                controls.append(NotationControl(control_identity+'_paren','editorial','notehead_parentheses',
                    (event['event_id'],),(note['note_id'],),event['display_staff_id'],event['voice_id'],
                    performance_policy='ordinary_metrical'))
        technique_plan=typed(technique_plan)
    score = Score(identity, identity, request["input_plan_id"], seed, family, request["split"],
        parts, staves, voices, measures, tuple(events), states, tuple(relations),
        profile=ScoreProfile.PERCUSSION, notation=NotationFeatures(controls=tuple(controls),graces=graces),
        percussion=PercussionFeatures(kit_map_id=intent["kit_map_id"],grace_plan=grace_plan,
            measure_repeats=repeats, groove=planned, time_controls=time_controls, notation=notation_for_intent(intent),
            technique_plan=technique_plan))
    if score.musical_notation is not None:
        from .common_notation import add_common_notation
        score = add_common_notation(score, request)
    if 'score_variation' in intent:
        from score_data_generator.notation.score_variation import plan
        from score_data_generator.core.score_variation import ScoreVariationPlan
        from score_data_generator.core.wire import _wire_value
        resolved=plan(intent['score_variation'],'kit',len(measures),(intent['meter_count'],intent['meter_unit']),
            [(v.voice_id,v.role) for v in voices])
        score=replace(score,score_variation=_wire_value(ScoreVariationPlan,resolved,'score_variation'))
    score.validate()
    print_pages = request.get('print_page_count', pages)
    if type(print_pages) is not int or not 1 <= print_pages <= 4:
        raise ValueError('PRINT_ALLOCATION_PAGE_COUNT')
    if "page_layout" in intent:
        from score_data_generator.core.printable_layout import printable_engraving
        engraving = printable_engraving(score, request.get('print_page_layout', intent["page_layout"]),
            print_pages, request.get("engraving_seed", 0))
    else:
        engraving = percussion_layout(score, pages, request.get("engraving_seed", 0))
    engraving.validate(score)
    return score, engraving
