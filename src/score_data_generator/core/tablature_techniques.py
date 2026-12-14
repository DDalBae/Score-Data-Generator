"""Bounded same-string techniques, distinct from ordinary phrase slurs."""
from dataclasses import dataclass

POLICY = "same-string-legato-v1"
ADJACENT_POLICY = "same-string-legato-v2"
DISPLAY = "source-native-endpoints-tab-technique-svg-v1"
KINDS = ("slide", "hammer_on", "pull_off")


@dataclass(frozen=True, slots=True)
class TabTechnique:
    technique_id: str
    kind: str
    part_id: str
    voice_id: str
    note_ids: tuple[str, str]
    event_ids: tuple[str, str]
    string_number: int
    frets: tuple[int, int]
    policy_id: str = POLICY
    display_policy: str = DISPLAY


def normalize_techniques(value):
    if type(value) is dict and value.get("policy_id")==ADJACENT_POLICY:
        if (set(value)-{"policy_id","kinds","from_measures","bend_measures"}
                or type(value.get("kinds")) is not list or not 1<=len(value["kinds"])<=3
                or any(k not in KINDS for k in value["kinds"]) or len(set(value["kinds"]))!=len(value["kinds"])
                or type(value.get("from_measures")) is not list or len(value["from_measures"])!=len(value["kinds"])
                or any(type(m) is not int or not 1<=m<=7 for m in value["from_measures"])):
            raise ValueError("TAB_ADJACENT_REQUEST_FIELDS")
        bars=value['from_measures'];bends=value.get('bend_measures',[])
        if (bars!=sorted(set(bars)) or any(b<=a+1 for a,b in zip(bars,bars[1:]))
                or type(bends) is not list or bends!=sorted(set(bends)) or len(bends)>4
                or any(type(m) is not int or not 1<=m<=8 or any(m in (a,a+1) for a in bars) for m in bends)):
            raise ValueError("TAB_ADJACENT_DISJOINT_MEASURES")
        return {"policy_id":ADJACENT_POLICY,"kinds":list(value['kinds']),"from_measures":list(bars),"bend_measures":list(bends)}
    if (type(value) is not dict or set(value) != {"policy_id", "kinds"}
            or value["policy_id"] != POLICY or type(value["kinds"]) is not list
            or not 1 <= len(value["kinds"]) <= 3 or any(type(k) is not str or k not in KINDS for k in value["kinds"])
            or len(set(value["kinds"])) != len(value["kinds"])):
        raise ValueError("TAB_TECHNIQUE_REQUEST_SUBSET")
    return {"policy_id": POLICY, "kinds": list(value["kinds"])}


def validate_techniques(score):
    tab = score.musical.tablature
    rows = tab.techniques
    if not rows:
        return
    from score_data_generator.dataset.tablature_techniques import validate_source_techniques
    # The portable owner is pure source arithmetic and also checks incoming
    # packages independently of composition and native SVG qualification.
    validate_source_techniques(score.as_mapping())


def make_techniques(score, intent, assignments):
    request = intent["tablature"].get("techniques")
    if request is None:
        return ()
    assigned = {a.note_id: a for a in assignments}
    staves = {s.staff_id: s for s in score.staves}
    result = []
    for setup in intent["tablature"]["parts"]:
        part_id = setup["part_id"]
        events = sorted((e for e in score.events if staves[e.semantic_staff_id].part_id == part_id and e.notes),
            key=lambda e: (e.measure_index, e.onset))
        if request['policy_id']==ADJACENT_POLICY:
            for measure,kind in zip(request['from_measures'],request['kinds']):
                left=[e for e in events if e.measure_index==measure];right=[e for e in events if e.measure_index==measure+1]
                if not left or not right:raise ValueError('TAB_ADJACENT_ATTACK_ABSENT')
                a,b=left[-1],right[0]
                if len(a.notes)!=1 or len(b.notes)!=1:raise ValueError('TAB_ADJACENT_SINGLE_ATTACK')
                aa,bb=(assigned[e.notes[0].note_id] for e in (a,b))
                result.append(TabTechnique('tabtech_'+a.event_id,kind,part_id,a.voice_id,
                    (aa.note_id,bb.note_id),(a.event_id,b.event_id),aa.string_number,(aa.fret,bb.fret),policy_id=ADJACENT_POLICY))
            continue
        active = sorted({e.measure_index for e in events})
        if len(active) < len(request["kinds"]):
            raise ValueError("TAB_TECHNIQUE_ACTIVE_PHRASE_BUDGET")
        for ordinal, measure in enumerate(active):
            kind = request["kinds"][ordinal % len(request["kinds"])]
            here = [e for e in events if e.measure_index == measure]
            if len(here) < 2 or any(len(e.notes) != 1 for e in here[:2]):
                raise ValueError("TAB_TECHNIQUE_MONOPHONIC_PHRASE_ENDPOINTS")
            a, b = here[:2]
            aa, bb = (assigned[e.notes[0].note_id] for e in (a, b))
            result.append(TabTechnique("tabtech_" + a.event_id, kind, part_id, a.voice_id,
                (aa.note_id, bb.note_id), (a.event_id, b.event_id), aa.string_number, (aa.fret, bb.fret)))
    return tuple(result)


def encode_tablature(value):
    from .wire import json_value
    result = json_value(value)
    if value.harmony_chart is None:
        result.pop('harmony_chart')
    if not value.techniques:
        result.pop("techniques")
    if not value.bends:
        result.pop("bends")
    else:
        for row in result['bends']:
            if not row['event_ids']:row.pop('event_ids')
            if not row['note_ids']:row.pop('note_ids')
    if value.instruction_plan is None:
        result.pop('instruction_plan')
    if not value.instructions:
        result.pop('instructions')
    return result


def decode_tablature(value):
    from .tablature import TabFeatures
    from .wire import _wire_value
    if type(value) is not dict or "techniques" in value and not value["techniques"]:
        raise ValueError("TAB_TECHNIQUE_EMPTY_EXPLICIT_COMPONENT")
    if "bends" in value and not value["bends"]:
        raise ValueError("TAB_BEND_EMPTY_EXPLICIT_COMPONENT")
    if 'instruction_plan' in value and value['instruction_plan'] is None or 'instructions' in value and not value['instructions']:
        raise ValueError('GUITAR_INSTRUCTION_EMPTY_COMPONENT')
    from .tab_bends import TabBend
    bends=[{**r, **({'event_ids':[]} if 'event_ids' not in r else {}),
        **({'note_ids':[]} if 'note_ids' not in r else {})} for r in value.get('bends',[])]
    return _wire_value(TabFeatures, {**value, 'bends':bends, **({"techniques": []} if "techniques" not in value else {}),
        **({'harmony_chart':None} if 'harmony_chart' not in value else {}),
        **({'instruction_plan':None} if 'instruction_plan' not in value else {}),
        **({'instructions':[]} if 'instructions' not in value else {}),
        }, "score.tablature")
