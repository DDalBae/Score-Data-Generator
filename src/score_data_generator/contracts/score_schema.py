"""Current semantic wire identity, independent of composer and native libraries.

Profiles describe musical capabilities, not historical schema generations.
Retired documents must be reconstructed explicitly; this boundary never upgrades
or reinterprets their bytes.
"""

SCHEMA = "sdg_semantic_score"
REVISION = 1
PROFILES = frozenset({"polyphonic", "notated", "vocal", "unpitched", "grouped", "musical", "local_time"})


def score_profile(value):
    if type(value) is not dict:
        raise ValueError("EXPECTED_JSON_OBJECT:score")
    schema = value.get("schema_version")
    if schema != SCHEMA or type(value.get("contract_revision")) is not int or value["contract_revision"] != REVISION:
        raise ValueError("UNSUPPORTED_CURRENT_SCORE_CONTRACT")
    profile = value.get("feature_profile")
    if type(profile) is not str or profile not in PROFILES:
        raise ValueError("UNSUPPORTED_SCORE_FEATURE_PROFILE")
    return profile


def score_metadata(profile):
    if profile not in PROFILES:
        raise ValueError("UNSUPPORTED_SCORE_FEATURE_PROFILE")
    return {"schema_version": SCHEMA, "contract_revision": REVISION, "feature_profile": profile}
