"""Closed nonmetrical snare occurrences, shared declaration and anchor rules."""
from dataclasses import dataclass
from fractions import Fraction

POLICY = "unpitched-grace-plan-v1"

@dataclass(frozen=True, slots=True)
class UnpitchedGraceOccurrence:
    measure_index: int
    snare_attack_index: int
    kind: str

@dataclass(frozen=True, slots=True)
class UnpitchedGracePlan:
    policy_id: str
    occurrences: tuple[UnpitchedGraceOccurrence, ...]

def normalize(value):
    if type(value) is not dict or set(value) != {"policy_id", "occurrences"} or value["policy_id"] != POLICY:
        raise ValueError("UNPITCHED_GRACE_PLAN_FIELDS")
    rows = value["occurrences"]
    if type(rows) is not list or not 1 <= len(rows) <= 4:
        raise ValueError("UNPITCHED_GRACE_OCCURRENCE_BOUND")
    seen = set()
    for row in rows:
        if (type(row) is not dict or set(row) != {"measure_index", "snare_attack_index", "kind"}
                or type(row["measure_index"]) is not int or not 1 <= row["measure_index"] <= 8
                or type(row["snare_attack_index"]) is not int or not 0 <= row["snare_attack_index"] <= 31
                or row["kind"] not in {"flam", "drag"}):
            raise ValueError("UNPITCHED_GRACE_OCCURRENCE_FIELDS")
        key = (row["measure_index"], row["snare_attack_index"])
        if key in seen:raise ValueError("UNPITCHED_GRACE_DUPLICATE_ANCHOR")
        seen.add(key)
    if rows != sorted(rows, key=lambda r:(r["measure_index"], r["snare_attack_index"])):
        raise ValueError("UNPITCHED_GRACE_ORDER")
    return {"policy_id": POLICY, "occurrences": [dict(r) for r in rows]}

def typed(value):
    value = normalize(value)
    return UnpitchedGracePlan(POLICY, tuple(UnpitchedGraceOccurrence(**r) for r in value["occurrences"]))

def anchors(plan, events):
    """No pitch or event mutation: resolve declared snare attacks in source time."""
    value = normalize(plan)
    result = []
    for row in value["occurrences"]:
        candidates = [e for e in events if e["measure_index"] == row["measure_index"]
            and any(n.get("sound_kind") == "unpitched" and n.get("instrument_id") == "snare" for n in e["notes"])]
        candidates.sort(key=lambda e:(Fraction(e["onset"]["numerator"],e["onset"]["denominator"]),e["voice_id"]))
        if row["snare_attack_index"] >= len(candidates):raise ValueError("UNPITCHED_GRACE_SNARE_ATTACK_UNAVAILABLE")
        anchor = candidates[row["snare_attack_index"]]
        if anchor["semantic_staff_id"] != anchor["display_staff_id"]:raise ValueError("UNPITCHED_GRACE_HOME_STAFF")
        result.append((row,anchor))
    return result


def preview_context(source):
    """Only a declared two-voice groove can add sampled rudiments."""
    from .variation_context import part_complexity
    from .percussion_groove import selected as groove_selected
    from .rule_sampling import selected as sampled
    variation = source.get('score_variation')
    if part_complexity(variation):
        return True
    explicit_kit = (sampled(variation) and
                    variation.get('policy', {}).get('sampling', {}).get('logical_family') == 'two_voice_drum_kit')
    return (('score_variation' not in source or explicit_kit)
            and groove_selected(source.get('percussion_groove'))
            and source.get('percussion_grace_plan', {}).get('policy_id') == POLICY)


def excluded_preview_inventory(source):
    """Validate typed printed rudiments without inventing performance timing."""
    if not preview_context(source):
        raise ValueError('UNPITCHED_GRACE_PREVIEW_EXPLICIT_CONTEXT')
    expected = anchors(source['percussion_grace_plan'], source['events'])
    groups = source['grace_groups']
    if len(groups) != len(expected):
        raise ValueError('UNPITCHED_GRACE_PREVIEW_COUNT')
    result = []
    for group, (declaration, event) in zip(groups, expected, strict=True):
        gid = 'grace_' + event['event_id']
        count = 1 if declaration['kind'] == 'flam' else 2
        if (set(group) != {'group_id','anchor_event_id','notes','placement','slashed','performance_policy','sound_kind'}
                or group['group_id'] != gid or group['anchor_event_id'] != event['event_id']
                or group['placement'] != 'before' or group['slashed'] is not True
                or group['sound_kind'] != 'unpitched' or group['performance_policy'] != 'NOT_COMPUTED_PERFORMANCE'
                or len(group['notes']) != count):
            raise ValueError('UNPITCHED_GRACE_PREVIEW_OWNER')
        for i, note in enumerate(group['notes'], 1):
            if note != {'note_id':gid+'_'+str(i), 'instrument_id':'snare','display_staff_step':0,
                    'notehead_kind':'normal','technique':'ordinary','playback_midi_key':38,
                    'sound_kind':'unpitched','notated_duration':{'base':16,'dots':0,'tuplet_ratio':None}}:
                raise ValueError('UNPITCHED_GRACE_PREVIEW_NOTE')
        result.append({'group_id':gid,'anchor_event_id':event['event_id'],
            'note_ids':[n['note_id'] for n in group['notes']], 'kind':declaration['kind']})
    return result
