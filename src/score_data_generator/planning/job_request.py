"""Opt-in recipe quantities; historical GenerationRequest remains unchanged."""
from copy import deepcopy
from dataclasses import dataclass
import re

from score_data_generator.contracts import canonical_sha256
from score_data_generator.filesystem.safety import PathSafetyError, safe_parts
from .factory import _integer
from .generation_request import GenerationRequest, _object, capture_worker_limit

SCHEMA = "omr_generation_job_v1"
POLICY = "bounded-recipe-candidate-stream-v1"
PER_CANDIDATE = ("max_workers", "max_retries", "max_layout_attempts",
                 "max_image_pixels", "max_worker_buffer_bytes")


def generation_input(recipe, root_seed, budgets, *, count=1):
    selected = {key: budgets[key] for key in PER_CANDIDATE}
    # A mixed job's maximum is a ceiling, not an instruction to enlarge every
    # legacy recipe. Explicit smaller ceilings continue to apply unchanged.
    selected["max_worker_buffer_bytes"] = min(selected["max_worker_buffer_bytes"], capture_worker_limit(recipe["capture"]))
    return {"schema_version": "sdg_generation_request", "root_seed": root_seed,
        "families": [{"family": recipe["family"], "count": count, "music": deepcopy(recipe["music"])}],
        "fonts": deepcopy(recipe["fonts"]), "capture": deepcopy(recipe["capture"]),
        "budgets": selected}


def recipe_upper_bound(recipe, budgets):
    """Conservative per-source expansion, without compiling any candidates."""
    music, fonts = recipe["music"], recipe["fonts"]
    font_count = len(fonts["ids"]) if fonts["mode"] == "explicit_list" else 1
    views = music.get("views", {})
    parts = len(views.get("part_indices", ())) + len(views.get("tab_part_indices", ())) + int(views.get("compact_satb", False)) + int('uncompressed_control_part' in views) + int('repeat_expanded_control_part' in views) + int('cue_overlay' in views) + len(views.get('ossia_views',())) + len(views.get('ensemble_views',()))
    clean = (max(music["page_counts"]) + parts * views.get("page_count", 1)) * font_count
    capture = recipe["capture"]
    children = len(capture["specs"]) if capture["matched_ladder_parents"] else capture["children_per_clean"]
    if capture.get("clean_only_parents"):
        children = 0
    images = clean * (1 + children)
    appearance = 5 * clean * children
    if any(slot.get("profile") == "single-page-optics-v1" for slot in capture["specs"]):
        from score_data_generator.optics.policy import appearance_roles, lens_roles, sensor_roles
        counts = []
        for slot in capture["specs"]:
            count = 5
            if slot.get("profile") == "single-page-optics-v1":
                policy = slot["optics"]
                count = 1 + len(appearance_roles(policy["appearance"])) + len(lens_roles(policy["lens"])) + len(sensor_roles(policy["sensor"]))
            counts.append(count)
        appearance = clean * sum(sorted(counts, reverse=True)[:children])
    return {"independent_sources": 1, "font_documents": font_count * (1 + parts),
        "score_views": 1 + parts, "clean_pages": clean, "capture_images": clean * children,
        "score_images": images, "mandatory_masks": 3 * images,
        "appearance_maps_upper_bound": appearance,
        "score_pixels_upper_bound": images * budgets["max_image_pixels"],
        "native_calls_upper_bound": 2 * font_count * (1 + parts) * budgets["max_layout_attempts"]
            * (budgets["max_retries"] + 1)}


@dataclass(frozen=True)
class GenerationJob:
    content: dict

    @property
    def job_id(self):
        return "generation-job-sha256-" + canonical_sha256(self.content)

    def as_mapping(self):
        return deepcopy(self.content)

    @classmethod
    def from_mapping(cls, source):
        return cls._from_mapping(source)

    @classmethod
    def from_canonical_mapping(cls, source):
        """Recheck a stored normalized job; external job JSON uses from_mapping."""
        result = cls._from_mapping(source, capture_canonical=True)
        if canonical_sha256(result.content) != canonical_sha256(source):
            raise ValueError("GENERATION_JOB_CANONICAL_MISMATCH")
        return result

    @classmethod
    def _from_mapping(cls, source, *, capture_canonical=False):
        _object(source, {"schema_version", "root_seed", "recipes", "fonts", "capture",
                         "budgets", "split", "comparison_jobs"}, "job")
        if source.get("schema_version") != SCHEMA:
            raise ValueError("GENERATION_JOB_VERSION_MISMATCH")
        seed = _integer(source.get("root_seed"), 0, 2**63 - 1, "job root seed")
        recipes = source.get("recipes")
        if type(recipes) is not list or not 1 <= len(recipes) <= 128:
            raise ValueError("JOB_REQUIRES_ONE_TO_128_RECIPES")
        from .grouped_request import capture_v2
        recipe_captures = []
        for row in recipes:
            _object(row, {"recipe_id", "family", "count", "count_mode", "max_candidates",
                "music", "fonts", "capture"}, "recipe")
            recipe_captures.append(capture_v2(row.get("capture", source.get("capture", {})),
                allow_clean_only=True, canonical_optics=capture_canonical))
        worker_limit = max(capture_worker_limit(capture) for capture in recipe_captures)
        defaults = {"chunk_size": 4, "max_workers": 4, "max_retries": 1,
            "max_layout_attempts": 4, "max_image_pixels": 4_500_000,
            "max_worker_buffer_bytes": worker_limit, "max_candidates": 1_000_000,
            "max_attempts": 3_000_000, "max_native_calls": 24_000_000,
            "max_wall_seconds": 3600, "max_clean_pages": 120, "max_images": 320,
            "max_payload_bytes": 2_500_000_000}
        _object(source.get("budgets", {}), defaults, "job budgets")
        budgets = defaults | deepcopy(source.get("budgets", {}))
        for key, value in budgets.items():
            _integer(value, 0 if key == "max_retries" else 1, 2**63 - 1, key)
        if budgets["max_worker_buffer_bytes"] > worker_limit:
            raise ValueError("UNSUPPORTED_EXECUTION_BOUND:max_worker_buffer_bytes")
        _integer(budgets["chunk_size"], 1, 128, "chunk_size")
        _integer(budgets["max_wall_seconds"], 1, 86_400, "max_wall_seconds")
        split = {"validation_per_thousand": 200} | deepcopy(source.get("split", {}))
        _object(split, {"validation_per_thousand"}, "job split")
        _integer(split["validation_per_thousand"], 0, 1000, "validation proportion")
        rows, ids = [], set()
        for row, capture in zip(recipes, recipe_captures, strict=True):
            _object(row, {"recipe_id", "family", "count", "count_mode", "max_candidates",
                          "music", "fonts", "capture"}, "recipe")
            name = row.get("recipe_id")
            if type(name) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name) or name.casefold() in ids:
                raise ValueError("UNIQUE_SAFE_RECIPE_ID_REQUIRED")
            try:
                safe_parts(name, "recipe ID")
            except PathSafetyError as exc:
                raise ValueError("PORTABLE_RECIPE_ID_REQUIRED") from exc
            ids.add(name.casefold())
            count = _integer(row.get("count"), 1, 1_000_000, "recipe count")
            mode = row.get("count_mode", "requested")
            if mode not in {"requested", "accepted"}:
                raise ValueError("UNSUPPORTED_RECIPE_COUNT_MODE")
            maximum = _integer(row.get("max_candidates", count if mode == "requested" else count + max(2, count // 2)),
                               count, 1_000_000, "recipe candidate bound")
            if mode == "requested" and maximum != count:
                raise ValueError("REQUESTED_MODE_HAS_EXACT_FIXED_CANDIDATES")
            recipe = {"family": row.get("family"), "music": row.get("music", {}),
                "fonts": row.get("fonts", source.get("fonts", {"ids": ["bravura"], "mode": "one"})),
                "capture": capture}
            # The recipe capture has already passed the raw or canonical
            # boundary above. The generated request still checks all music,
            # font and budget semantics before it becomes a stored job row.
            normal = GenerationRequest._from_mapping(generation_input(recipe, seed, budgets),
                capture_canonical=True).content
            if normal["fonts"]["mode"] == "paired_subset":
                raise ValueError("JOB_RECIPE_USES_EXPLICIT_OR_BALANCED_FONTS")
            if normal["families"][0]["music"].get("views", {}).get("parent_count") is not None:
                raise ValueError("JOB_VIEWS_APPLY_TO_EVERY_RECIPE_SOURCE")
            rows.append({"recipe_id": name, "family": recipe["family"], "count": count,
                "count_mode": mode, "max_candidates": maximum,
                "music": normal["families"][0]["music"], "fonts": normal["fonts"], "capture": normal["capture"]})
        total = sum(row["max_candidates"] for row in rows)
        if total > budgets["max_candidates"]:
            raise ValueError("JOB_DECLARED_CANDIDATE_BUDGET")
        comparisons = source.get("comparison_jobs", [])
        if (type(comparisons) is not list or len(comparisons) > 128
                or any(type(path) is not str or not path for path in comparisons)
                or len(set(comparisons)) != len(comparisons)):
            raise ValueError("INVALID_JOB_COMPARISON_PATHS")
        return cls({"schema_version": SCHEMA, "root_seed": seed, "recipes": rows,
            "budgets": budgets, "split": split, "comparison_jobs": list(comparisons)})

    def preview(self):
        rows = []
        for recipe in self.content["recipes"]:
            bound = recipe_upper_bound(recipe, self.content["budgets"])
            rows.append({"recipe_id": recipe["recipe_id"], "family": recipe["family"],
                "count_mode": recipe["count_mode"], "requested": recipe["count"],
                "max_candidates": recipe["max_candidates"], "fonts": recipe["fonts"],
                "music": recipe["music"], "capture": recipe["capture"],
                "per_candidate_upper_bound": bound,
                "all_candidates_upper_bound": {key: value * recipe["max_candidates"] for key, value in bound.items()}})
        return {"job_id": self.job_id, "policy_id": POLICY, "recipes": rows,
            "budgets": self.content["budgets"], "native_invocations": 0,
            "quantity_unit": "distinct_selected_musical_fingerprints",
            "memory_scope": "O(recipe_count + chunk_size); stored metadata O(candidate_count)",
            "cost_status": "CONSERVATIVE_EXPANSION; NO_THROUGHPUT_ESTIMATE",
            "budget_disposition": "STOP_BEFORE_NEXT_BATCH_RESERVATION; KEEP_PARTIAL_PRODUCTS"}
