"""Portable declaration normalization shared by typed and independent callers."""
import re
from copy import deepcopy
from .instrument_registry import POLICY,POLICY_V2,INSTRUMENTS,PRESETS,MAX_ENSEMBLE_PARTS,valid_role
from .register_plan import INSTRUMENTATION as REGISTER_POLICY,bounds as register_bounds
STRING_VOICES_POLICY='declarative-string-voices-v1'
from .instrumental_strategy import VOICES as INSTRUMENTAL_VOICES_POLICY
PART_FIELDS={'part_id','instrument_id','role','written_range','sounding_range',
    'chromatic_transposition','diatonic_transposition','octave_transposition',
    'staff_type','line_count','voice_count','section'}

def normalize_declaration(value):
    if type(value) is not dict or set(value) - {"policy_id", "preset", "parts", "range_profile"} or value.get("policy_id") not in {POLICY, POLICY_V2, REGISTER_POLICY, STRING_VOICES_POLICY, INSTRUMENTAL_VOICES_POLICY}:
        raise ValueError("INSTRUMENTATION_POLICY_OR_FIELDS")
    from .instrument_profiles import selected_resource_profile, resource_bounds
    resource_profile = selected_resource_profile(value)
    preset = value.get("preset", "custom")
    if value['policy_id'] == REGISTER_POLICY and preset != 'custom':
        raise ValueError('REGISTER_PLAN_CUSTOM_DECLARATION_REQUIRED')
    if preset not in (*PRESETS, "custom") or preset == "custom" and "parts" not in value:
        raise ValueError("INSTRUMENTATION_PRESET")
    rows = value.get("parts", [{"instrument_id": name} for name in PRESETS.get(preset, ())])
    limit = MAX_ENSEMBLE_PARTS if resource_profile else 8
    if type(rows) is not list or not 1 <= len(rows) <= limit:
        raise ValueError("INSTRUMENTATION_PART_BUDGET")
    if value['policy_id']==STRING_VOICES_POLICY and (preset!='custom' or len(rows)!=1 or rows[0].get('instrument_id')!='guitar'):
        raise ValueError('STRING_VOICES_SOLO_GUITAR_SCOPE')
    if value['policy_id']==INSTRUMENTAL_VOICES_POLICY and (preset!='custom' or len(rows)!=1 or rows[0].get('instrument_id') not in ('guitar','marimba')):
        raise ValueError('INSTRUMENTAL_VOICES_CAPABILITY')
    if value["policy_id"] == POLICY and (preset == "rock_pop_fullkit" or any(r.get("instrument_id") == "drumset" for r in rows if type(r) is dict)):
        raise ValueError("FULL_KIT_REQUIRES_INSTRUMENTATION_V2")
    if value["policy_id"] == POLICY_V2 and preset != "rock_pop_fullkit":
        raise ValueError("INSTRUMENTATION_V2_PRESET_SCOPE")
    result = []
    for ordinal, row in enumerate(rows, 1):
        if type(row) is not dict or set(row) - PART_FIELDS or row.get("instrument_id") not in INSTRUMENTS:
            raise ValueError("INSTRUMENTATION_PART_FIELDS")
        instrument = row["instrument_id"]
        _, _, section, bounds, chromatic, diatonic, octave, _ = INSTRUMENTS[instrument]
        if value['policy_id'] == REGISTER_POLICY:
            bounds = register_bounds(instrument)[:2]
        elif resource_profile:
            resource = resource_bounds(instrument, instrumental=True)
            bounds = resource[:2] if resource else None
        role = "vocal_melody" if section == "vocal" else "rhythm" if bounds is None else "bass" if instrument in {"cello", "electric_bass", "double_bass", "bassoon"} else "block_chord" if instrument in {"guitar", "piano"} else "melody" if ordinal == 1 else "support"
        offset = chromatic + 12 * octave
        default = {"part_id": f"part_{ordinal}", "instrument_id": instrument, "role": role,
            "written_range": list(bounds) if bounds else None,
            "sounding_range": [bounds[0] + offset, bounds[1] + offset] if bounds else None,
            "chromatic_transposition": chromatic, "diatonic_transposition": diatonic,
            "octave_transposition": octave, "staff_type": "unpitched" if bounds is None else "standard",
            "line_count": 5 if instrument == "drumset" or bounds is not None else 1, "voice_count": 2 if instrument == "drumset" else 1,
            "section": section}
        item = default | row
        if (not isinstance(item["part_id"], str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,39}", item["part_id"])
                or not valid_role(instrument, item["role"])):
            raise ValueError("INSTRUMENTATION_ROLE_OR_ID")
        for field in ("chromatic_transposition", "diatonic_transposition", "octave_transposition", "staff_type", "line_count", "voice_count", "section"):
            if field=='voice_count' and value['policy_id'] in (STRING_VOICES_POLICY,INSTRUMENTAL_VOICES_POLICY) and type(item[field]) is int and item[field] in (1,2):
                continue
            if type(item[field]) is not type(default[field]) or item[field] != default[field]:
                raise ValueError("INSTRUMENTATION_UNSUPPORTED_DECLARATION:" + field)
        w, s = item["written_range"], item["sounding_range"]
        if bounds is None:
            if w is not None or s is not None:
                raise ValueError("INSTRUMENTATION_UNPITCHED_FAKE_RANGE")
        elif (type(w) is not list or type(s) is not list or len(w) != 2 or len(s) != 2
                or any(type(n) is not int for n in w + s) or not bounds[0] <= w[0] <= w[1] <= bounds[1]
                or s != [w[0] + offset, w[1] + offset]):
            raise ValueError("INSTRUMENTATION_RANGE_OR_TRANSPOSITION")
        result.append(item)
    if len({p["part_id"] for p in result}) != len(result) or sum(2 if p["instrument_id"] == "piano" else 1 for p in result) > limit:
        raise ValueError("INSTRUMENTATION_DUPLICATE_OR_STAFF_BUDGET")
    if result[0]["written_range"] is None:
        raise ValueError("INSTRUMENTATION_PRIMARY_PITCHED_PART_REQUIRED")
    if preset != "custom" and tuple(p["instrument_id"] for p in result) != PRESETS[preset]:
        raise ValueError("INSTRUMENTATION_PRESET_PART_MEMBERSHIP")
    return deepcopy({"policy_id": value["policy_id"], "preset": preset, "parts": result,
        **({'range_profile': value['range_profile']} if resource_profile else {})})
