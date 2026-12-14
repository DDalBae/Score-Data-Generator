"""Explicit version dispatch; preserved v3 decoders retain their exact scope."""
from .capture_map import capture_map_from_mapping
from .capture_spec import capture_spec_from_mapping
from .strong_map import STRONG_MAP_KIND, strong_map_from_mapping
from .strong_spec import STRONG_ALGORITHM_ID, StrongCaptureSpec


def decode_capture_map(value):
    from .deep_residual import DEEP_MAP_KIND, deep_map_from_mapping
    if value.get("kind") == DEEP_MAP_KIND:
        return deep_map_from_mapping(value)
    from .material_surface import MATERIAL_MAP_KIND, material_map_from_mapping
    if value.get("kind") == MATERIAL_MAP_KIND:
        return material_map_from_mapping(value)
    from .paper_surface import PAPER_MAP_KIND, paper_map_from_mapping
    if value.get("kind") == PAPER_MAP_KIND:
        return paper_map_from_mapping(value)
    if value.get("kind") == STRONG_MAP_KIND:
        return strong_map_from_mapping(value)
    return capture_map_from_mapping(value)


def decode_capture_spec(value):
    from .deep_residual import DEEP_ALGORITHM, deep_spec_from_mapping
    if value.get("algorithm_id") == DEEP_ALGORITHM:
        return deep_spec_from_mapping(value)
    from .paper_material_spec import MATERIAL_ALGORITHM_ID, material_spec_from_mapping
    if value.get("algorithm_id") == MATERIAL_ALGORITHM_ID:
        return material_spec_from_mapping(value)
    from .paper_spec import PAPER_ALGORITHM_ID, paper_spec_from_mapping
    if value.get("algorithm_id") == PAPER_ALGORITHM_ID:
        return paper_spec_from_mapping(value)
    if value.get("algorithm_id") == STRONG_ALGORITHM_ID:
        result = StrongCaptureSpec(**{key: value[key] for key in
            ("preset", "severity", "seed", "width", "height", "staff_space_px", "strength", "view")})
        from score_data_generator.contracts import canonical_json_bytes
        if canonical_json_bytes(result.as_mapping()) != canonical_json_bytes(dict(value)):
            raise ValueError("strong capture specification derived mapping mismatch")
        return result
    return capture_spec_from_mapping(value)
