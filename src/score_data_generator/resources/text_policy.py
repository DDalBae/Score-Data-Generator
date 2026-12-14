"""Exact active text-face and layout policy, not a historical authority."""
from score_data_generator.contracts.host_profile import BUNDLED_TEXT_CSS_SHA256

TEXT_POLICY = {
    "profile": "bundled-liberation-latin-outlines-v1",
    "logical_path": "Liberation.css",
    "sha256": BUNDLED_TEXT_CSS_SHA256,
    "family": "Liberation Serif", "native_alias": "Liberation",
    "faces": ["normal-normal", "normal-italic", "bold-normal", "bold-italic"],
    "characters": "Basic Latin U+0020-U+007E", "max_characters_per_string": 128,
    "shaping": "horizontal cmap+hmtx; no ligatures, kerning or complex shaping",
    "system_fonts": "FORBID",
}


def validate_text_policy(policy: dict) -> None:
    if policy != TEXT_POLICY:
        raise ValueError("UNSUPPORTED_ACTIVE_TEXT_POLICY")
