"""Versioned user product requests, independent of milestone pilot recipes."""
from copy import deepcopy
from dataclasses import dataclass

from score_data_generator.contracts import canonical_sha256
from score_data_generator.contracts.request_context import (
    attach_request_context, prefix_request_context)
from score_data_generator.planning.factory import _integer

BASE_FAMILIES = ("single_staff_melodic", "piano_grand_staff", "chamber_score", "vocal_solo",
               "drumset", "percussion_single_line")
PRODUCT = "generator_pretraining_full_v1"
DENSITIES = ("sparse", "medium", "dense")


def capture_worker_limit(capture):
    """Only the explicit optical profile admits the larger finite working set."""
    from score_data_generator.optics.capture_policy import PROFILE, MAX_WORKING_BYTES
    return MAX_WORKING_BYTES if any(slot.get("profile") == PROFILE
        for slot in capture.get("specs", ())) else 768_000_000


def _object(value, allowed, role):
    if type(value) is not dict or not set(value) <= set(allowed):
        raise ValueError("INVALID_GENERATION_REQUEST:" + role)


def _choices(value, allowed, role):
    if (type(value) is not list or not value or any(type(x) is not type(next(iter(allowed))) for x in value)
            or not set(value) <= set(allowed) or len(set(value)) != len(value)):
        raise ValueError("INVALID_REQUEST_CHOICES:" + role)


def music_defaults(family):
    return {'densities': ['medium'], 'register_profiles': ['normal'], 'concert_fifths': [0], 'meters': [[4, 4]], 'measure_counts': [4], 'page_counts': [1], 'measures_per_system': 2, 'targets': [] if family in BASE_FAMILIES[-2:] else ['dynamic:mf', 'relation:slur', 'hairpin:cres'], 'texture': 'melodic' if family in {'vocal_solo', 'single_staff_melodic'} else 'mixed', 'navigation': 'none', 'continuity_spans': [], 'tie_at_page_boundary': False, 'continuity_policy': 'all_selected_pages'}


def _music(value, family, *, canonical=False):
    if type(value) is dict and 'percussion' in value:
        from .percussion_request import percussion_music
        return percussion_music(value, family, canonical=canonical)
    defaults = music_defaults(family)
    _object(value, {*defaults, 'page_layout'}, 'music')
    result = {**defaults, **deepcopy(value)}
    if 'page_layout' in result:
        from .page_request import page_policy
        result['page_layout'] = page_policy(result['page_layout'])
    for key, choices in (('densities', DENSITIES), ('register_profiles', ('normal', 'low', 'high')), ('concert_fifths', range(-7, 8)), ('measure_counts', range(4, 129) if 'page_layout' in result else range(4, 17)), ('page_counts', range(1, 4))):
        _choices(result[key], choices, key)
    from score_data_generator.composition.intent import METERS
    meters = result['meters']
    if type(meters) is not list or not meters or any((type(m) is not list or len(m) != 2 or any((type(n) is not int for n in m)) or (tuple(m) not in METERS) for m in meters)) or (len({tuple(m) for m in meters}) != len(meters)):
        raise ValueError('INVALID_REQUEST_METERS')
    _integer(result['measures_per_system'], 1, 4, 'measures per system')
    if type(result['tie_at_page_boundary']) is not bool:
        raise ValueError('INVALID_REQUEST_CONTINUITY')
    for key in ('targets', 'continuity_spans'):
        values = result[key]
        if type(values) is not list or any((type(t) is not str or not t for t in values)) or len(set(values)) != len(values):
            raise ValueError('INVALID_REQUEST_' + key.upper())
    if not set(result['continuity_spans']) <= {'slur', 'hairpin', 'ottava', 'pedal'}:
        raise ValueError('UNSUPPORTED_CONTINUITY_SPAN')
    if result['continuity_policy'] not in {'all_selected_pages', 'multi_page_only'}:
        raise ValueError('INVALID_CONTINUITY_ALLOCATION_POLICY')
    if family in BASE_FAMILIES[-2:]:
        for key in ('register_profiles', 'concert_fifths', 'targets', 'texture', 'navigation', 'continuity_spans', 'tie_at_page_boundary', 'continuity_policy', 'measures_per_system'):
            if result[key] != defaults[key]:
                raise ValueError('UNSUPPORTED_PERCUSSION_REQUEST_OPTION:' + key)
        if result['densities'] != ['medium'] or result['meters'] != [[4, 4]]:
            raise ValueError('UNSUPPORTED_PERCUSSION_DENSITY_OR_METER')
    page_boundary = max if result['continuity_policy'] == 'multi_page_only' else min
    if page_boundary(result['page_counts']) == 1 and (result['continuity_spans'] or result['tie_at_page_boundary']):
        raise ValueError('DOCUMENT_CONTINUITY_REQUIRES_MULTIPLE_PAGES')
    return result


@dataclass(frozen=True)
class GenerationRequest:
    content: dict

    @property
    def request_id(self):
        return "generation-request-sha256-" + canonical_sha256(self.content)

    @classmethod
    def from_mapping(cls, source):
        return cls._from_mapping(source)

    @classmethod
    def from_canonical_mapping(cls, source):
        """Recheck a stored normalized request; never use for a public raw wire."""
        result = cls._from_mapping(source, capture_canonical=True)
        if canonical_sha256(result.content) != canonical_sha256(source):
            raise ValueError("GENERATION_REQUEST_CANONICAL_MISMATCH")
        return result

    @classmethod
    def _from_mapping(cls, source, *, capture_canonical=False):
        _object(source, {"schema_version", "root_seed", "families", "fonts", "capture", "split",
                         "budgets", "product_profile"}, "root")
        version = source.get("schema_version")
        if version != "sdg_generation_request":
            raise attach_request_context(ValueError("GENERATION_REQUEST_VERSION_MISMATCH"),
                request_path="schema_version",
                owner="planning.generation_request.GenerationRequest._from_mapping")
        from score_data_generator.planning.grouped_request import GROUPED_FAMILIES, grouped_music, capture_v2
        from score_data_generator.planning.musical_request import MUSICAL_FAMILIES, musical_music, uses_musical_engine
        seed = _integer(source.get("root_seed"), 0, 2**63 - 1, "root seed")
        families = source.get("families")
        if type(families) is not list or not families:
            raise ValueError("GENERATION_REQUEST_FAMILIES_REQUIRED")
        rows, names = [], set()
        for family_index, row in enumerate(families):
            _object(row, {"family", "count", "music"}, "family")
            family = row.get("family")
            if type(family) is not str or family not in (*BASE_FAMILIES, *MUSICAL_FAMILIES) or family in names:
                raise ValueError("INVALID_REQUEST_FAMILY")
            names.add(family)
            family_count = _integer(row.get("count"), 1, 1_000_000, "family count")
            if 'score_variation' in row.get('music', {}):
                from score_data_generator.notation.score_variation import normalize
                row = deepcopy(row)
                row['music']['score_variation'] = normalize(row['music']['score_variation'],
                    root_seed=seed, canonical=capture_canonical)
            try:
                music = (musical_music(row.get('music', {}), family, canonical=capture_canonical) if uses_musical_engine(family, row.get('music', {})) else grouped_music(row.get('music', {}), family, canonical=capture_canonical) if family in GROUPED_FAMILIES else _music(row.get('music', {}), family, canonical=capture_canonical))
            except (ValueError, TypeError, KeyError) as error:
                prefix_request_context(error, request_path=f"families[{family_index}].music",
                    owner="planning.generation_request.GenerationRequest._from_mapping")
                raise
            rows.append({"family": family, "count": family_count, "music": music})
        markers = ["composition" in row["music"] for row in rows]
        if any(markers) and not all(markers):
            raise ValueError("COMPOSABLE_AND_LEGACY_PARENTS_CANNOT_MIX")
        fonts = source.get("fonts", {})
        _object(fonts, {"ids", "mode", "paired_count"}, "fonts")
        fonts = {"ids": ["bravura", "leland"], "mode": "balanced_qualified", "paired_count": 0, **deepcopy(fonts)}
        invalid_font_ids = (type(fonts["ids"]) is not list or not fonts["ids"] or
            any(type(f) is not str or not f for f in fonts["ids"])
            or len(set(fonts["ids"])) != len(fonts["ids"]))
        if invalid_font_ids or fonts["mode"] not in {"one", "explicit_list", "balanced_qualified", "paired_subset"}:
            raise attach_request_context(ValueError("INVALID_REQUEST_FONTS"),
                request_path="fonts.ids" if invalid_font_ids else "fonts.mode",
                owner="planning.generation_request.GenerationRequest._from_mapping")
        count = sum(r["count"] for r in rows)
        _integer(fonts["paired_count"], 0, count, "paired parent count")
        if fonts["mode"] == "one" and len(fonts["ids"]) != 1 or fonts["mode"] != "paired_subset" and fonts["paired_count"]:
            raise attach_request_context(ValueError("INVALID_REQUEST_FONT_MODE"),
                request_path="fonts.mode",
                owner="planning.generation_request.GenerationRequest._from_mapping",
                dependencies=[{"request_path": "fonts.ids", "required_by_path": "fonts.mode",
                    "state": "SELECTED", "selected": list(fonts["ids"])},
                    {"request_path": "fonts.paired_count", "required_by_path": "fonts.mode",
                    "state": "SELECTED", "selected": fonts["paired_count"]}])
        capture_source = source.get("capture", {})
        capture = capture_v2(capture_source, allow_clean_only=True,
            canonical_optics=capture_canonical)
        if capture["matched_ladder_parents"] > count:
            raise ValueError("MATCHED_LADDER_PARENT_BUDGET")
        if capture["matched_ladder_parents"] + capture.get("clean_only_parents", 0) > count:
            raise ValueError("DISJOINT_CAPTURE_AND_CLEAN_ONLY_PARENT_BUDGET")
        split = source.get("split", {})
        _object(split, {"validation_per_thousand"}, "split")
        split = {"validation_per_thousand": 200, **deepcopy(split)}
        _integer(split["validation_per_thousand"], 0, 1000, "validation proportion")
        if source.get("product_profile", PRODUCT) != PRODUCT:
            raise ValueError("UNSUPPORTED_PRODUCT_PROFILE")
        maximum_clean = sum(r["count"] * max(r["music"]["page_counts"]) for r in rows) * len(fonts["ids"])
        for row in rows:
            views = row["music"].get("views")
            if views is None:
                continue
            selected = row["count"] if views["parent_count"] is None else views["parent_count"]
            if selected > row["count"]:
                raise ValueError("VIEW_PARENT_ALLOCATION_EXCEEDS_FAMILY_COUNT")
            maximum_clean += selected * (len(views["part_indices"]) + len(views.get("tab_part_indices", ())) + int(views.get("compact_satb", False)) + int('uncompressed_control_part' in views) + int('repeat_expanded_control_part' in views) + int('cue_overlay' in views) + len(views.get('ossia_views',())) + len(views.get('ensemble_views',()))) * views["page_count"] * len(fonts["ids"])
        max_children = len(capture['specs']) if capture['matched_ladder_parents'] else capture['children_per_clean']
        maximum_images = maximum_clean * (1 + max_children)
        worker_limit = capture_worker_limit(capture)
        budgets = {'max_parents': count, 'max_images': maximum_images, 'max_clean_pages': maximum_clean, 'max_pages_per_parent': 4, 'max_workers': 4, 'max_retries': 1, 'max_attempts': 2 * count, 'max_layout_attempts': 4, 'max_image_pixels': 4500000, 'max_total_score_pixels': maximum_images * 4500000, 'max_payload_bytes': maximum_images * 16000000, 'max_worker_buffer_bytes': worker_limit, 'metadata_chunk_parents': 128, 'max_plan_metadata_bytes': 64 * 1024 * 1024}
        _object(source.get("budgets", {}), budgets, "budgets")
        budgets.update(deepcopy(source.get("budgets", {})))
        for key, value in budgets.items():
            _integer(value, 0 if key == "max_retries" else 1, 2**63 - 1, key)
        for key, maximum in (('max_workers', 4), ('max_retries', 2), ('max_layout_attempts', 8), ('max_pages_per_parent', 4), ('max_image_pixels', 16000000), ('max_worker_buffer_bytes', worker_limit)):
            if budgets[key] > maximum:
                raise attach_request_context(ValueError("UNSUPPORTED_EXECUTION_BOUND:" + key),
                    request_path="budgets." + key,
                    owner="planning.generation_request.GenerationRequest._from_mapping")
        if count > budgets["max_parents"] or count > budgets["max_attempts"]:
            raise ValueError("REQUEST_PARENT_OR_ATTEMPT_BUDGET")
        return cls({"schema_version": version, "root_seed": seed, "families": rows,
            "fonts": fonts, "capture": capture, "split": split, "budgets": budgets, "product_profile": PRODUCT})

    def as_mapping(self):
        return deepcopy(self.content)
