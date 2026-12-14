"""Independent source-only NC silence and exact chord-member bass replay."""
from fractions import Fraction
from .contract import require
from score_data_generator.notation.harmony_response import POLICY, selected, no_chord
from score_data_generator.notation.structured_harmony import recipe_tones, EXTENSIONS_POLICY


def ratio(row):
    require(type(row) is dict and set(row) == {"numerator", "denominator"}
        and type(row["numerator"]) is int and type(row["denominator"]) is int
        and row["denominator"] > 0, "HARMONY_RESPONSE_FRACTION")
    return Fraction(row["numerator"], row["denominator"])


def response_selection(source):
    composition = source.get("composition")
    require(composition is None or type(composition) is dict, "HARMONY_RESPONSE_COMPOSITION_TYPE")
    stages = (composition or {}).get("resolved_music", {}).get("stages", ())
    require(type(stages) in {list, tuple} and all(type(r) is dict for r in stages),
        "HARMONY_RESPONSE_STAGES_TYPE")
    traces = [r for r in stages if r.get("stage_id") == "harmony_response"
        or r.get("algorithm") == POLICY or "harmonic_activity" in r.get("produces", ())]
    enabled = selected(source)
    require(enabled == bool(traces), "HARMONY_RESPONSE_SOURCE_STAGE_PRESENCE")
    if not enabled:
        return False
    from score_data_generator.notation.music_features import presentation_for
    presentation_for(source)
    require(source.get("family") == "piano_grand_staff"
        and source.get("composition", {}).get("policy_id") == "composable-music-v1"
        and len(source.get("parts", ())) == 1 and source["parts"][0]["instrument_id"] == "piano"
        and len(source.get("staves", ())) == 2
        and sorted(v["role"] for v in source.get("voices", ())) == ["bass", "broken_chord", "melody"]
        and source.get("polyphony", {}).get("policy", {}).get("policy_id") in {
            "piano-accompaniment-patterns-v1", "grouped-piano-accompaniment-v1", "grouped-piano-accompaniment-v2"}
        and source.get("grammar_plan", {}).get("policy", {}).get("continuity", {}).get("register_radius") == 12,
        "HARMONY_RESPONSE_SOURCE_COMPONENT_SCOPE")
    require(traces == [{"stage_id": "harmony_response", "algorithm": POLICY,
        "owner": "composition.planned_grammar", "requires": ["harmony_intervals", "accompaniment_cells"],
        "produces": ["harmonic_activity"]}], "HARMONY_RESPONSE_EXACT_ACTIVITY_STAGE")
    for row in stages:
        if row["stage_id"] in {"extensions", "continuity", "hand_allocation", "events", "voicing"}:
            require("harmonic_activity" in row["requires"], "HARMONY_RESPONSE_ACTIVITY_DEPENDENCY")
    return True


def _expected_bass(harmony, policy, index):
    if policy['policy_id'] == 'structured-harmony-timeline-v1' and not no_chord(harmony):
        from .harmony_timeline import spelled_tones
        degree = policy['events'][index]['bass']['degree']
        if degree == 1:
            return None, 0
        recipe = policy['symbols'][policy['events'][index]['recipe_ref']]
        tones = dict(zip((d for d, _ in recipe_tones(recipe, policy_id=policy['policy_id'])),
            spelled_tones(harmony), strict=True))
        return tones[degree]
    if no_chord(harmony) or not policy["slash_bass"] or index % 3 != 1:
        return None, 0
    step = harmony["root_step"]
    diatonic = 28 + "cdefgab".index(step)
    root_midi = 60 + {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}[step] + harmony["root_alter"]
    recipe = {"kind": harmony["harmony_kind"], "quality": harmony["quality"], "degrees": harmony["degrees"]}
    for degree, interval in recipe_tones(recipe, policy_id=policy["policy_id"]):
        if degree == 1:
            continue
        target = diatonic + degree - 1
        natural_step = "cdefgab"[target % 7]
        natural_midi = 12 * (target // 7 + 1) + {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}[natural_step]
        alteration = root_midi + interval - natural_midi
        if alteration in {-1, 0, 1}:
            return natural_step, alteration
    raise ValueError("HARMONY_RESPONSE_SLASH_SPELLING_UNAVAILABLE")


def validate_response_source(source):
    from .harmony_bass import validate_bass_plan, expected_bass
    explicit_bass = validate_bass_plan(source)
    response = response_selection(source)
    policy = source.get("structured_harmony", {}).get("policy", {})
    h3_slash = (policy.get("policy_id") == EXTENSIONS_POLICY and policy.get("slash_bass") is True
        and source.get("composition", {}).get("policy_id") == "composable-music-v1"
        and source.get("family") == "piano_grand_staff")
    if not response and not h3_slash and explicit_bass is None:
        return None
    from .constrained_voicing import expected_passings
    passing, _ = expected_passings(source)
    voices = {v["voice_id"]: v for v in source["voices"]}
    roles = {v["role"]: v["voice_id"] for v in source["voices"]}
    require(set(roles) == {"melody", "broken_chord", "bass"} and len(voices) == 3,
        "HARMONY_RESPONSE_VOICE_OWNERS")
    nc_count, slash_count, reentry_count = 0, 0, 0
    previous_nc = False
    for index, harmony in enumerate(source["harmonies"]):
        number = harmony["anchor"]["measure_index"]
        start = ratio(harmony["anchor"]["onset"]); end = start + ratio(harmony["duration"])
        nc = no_chord(harmony)
        if nc:
            require(response and harmony["root_step"] is None and harmony["bass_step"] is None
                and harmony["root_alter"] == harmony["bass_alter"] == 0
                and harmony["quality"] == "none" and harmony["degrees"] == [],
                "HARMONY_RESPONSE_CANONICAL_NC")
            nc_count += 1
            for role in ("bass", "broken_chord"):
                clipped = []
                for event in source["events"]:
                    if event["voice_id"] != roles[role] or event["measure_index"] != number:
                        continue
                    a = ratio(event["onset"]); b = a + ratio(event["duration"])
                    if a < end and start < b:
                        require(event["kind"] == "rest" and event["notes"] == []
                            and event["beam_group_id"] is None and event["tuplet_group_id"] is None,
                            "HARMONY_RESPONSE_NC_SOUND_OR_BEAM")
                        clipped.append((max(a, start), min(b, end)))
                cursor = start
                for a, b in sorted(clipped):
                    require(a == cursor and a < b, "HARMONY_RESPONSE_NC_REST_GAP_OR_OVERLAP")
                    cursor = b
                require(cursor == end, "HARMONY_RESPONSE_NC_REST_CLOSURE")
        elif previous_nc:
            reentry_count += 1
        expected = (expected_bass(harmony, explicit_bass['policy'], index) if explicit_bass is not None
            else _expected_bass(harmony, policy, index))
        require((harmony["bass_step"], harmony["bass_alter"]) == expected,
            "HARMONY_RESPONSE_SLASH_SURVIVING_DEGREE_SEQUENCE")
        if expected[0] is not None:
            slash_count += 1
        if not nc:
            step = harmony["bass_step"] or harmony["root_step"]
            alter = harmony["bass_alter"] if harmony["bass_step"] else harmony["root_alter"]
            bass_rows = []
            for event in source["events"]:
                if event["voice_id"] == roles["bass"] and event["measure_index"] == number:
                    onset = ratio(event["onset"])
                    if start <= onset < end:
                        require(event['kind'] == 'note' and len(event['notes']) == 1,
                            'HARMONY_RESPONSE_CHORD_BASS_REALIZED')
                        bridge = passing.get((event['voice_id'], number, onset))
                        spelling = ('cdefgab'[bridge[1] % 7], bridge[2]) if bridge else (step, alter)
                        require(all((n["written_pitch"]["step"], n["written_pitch"]["alter"]) == spelling
                            for n in event["notes"]), "HARMONY_RESPONSE_BASS_EXACT_SPELLING")
                        require(onset + ratio(event["duration"]) <= end,
                            "HARMONY_RESPONSE_BASS_HARMONIC_END")
                        bass_rows.append((onset, onset + ratio(event['duration'])))
            cursor = start
            for a, b in sorted(bass_rows):
                require(a == cursor and a < b, 'HARMONY_RESPONSE_CHORD_BASS_COVERAGE')
                cursor = b
            require(cursor == end, 'HARMONY_RESPONSE_CHORD_BASS_COVERAGE')
        previous_nc = nc
    return {"response_selected": response, "no_chord_intervals": nc_count,
        "chord_reentries": reentry_count, "slash_intervals": slash_count,
        "silence": "ACTUAL_SOURCE_REST_COVERAGE_EXACT", "MIDI": "NOT_CHECKED_SOURCE_ONLY"}
