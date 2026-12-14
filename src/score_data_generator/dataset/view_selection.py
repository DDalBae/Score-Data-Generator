"""Explicit product views after complete immutable accepted-source admission.

The original accepted parent catalogue and source origins retain their complete
view authority. This selector changes only which full-score clean pages and
their payloads enter a new folded-page product; it cannot weaken RUN admission.
"""
from __future__ import annotations

from copy import deepcopy
import re

from score_data_generator.contracts.json_codec import canonical_json_bytes
from .contract import portable_text, require

POLICY = "accepted-full-score-product-selection-v1"
PROFILE = "single-page-folds-v1"
MAX_SELECTED_PAGES = 96
MAX_CATALOGUE_BYTES = 32 * 1024 * 1024
_FIELDS = {"policy_id", "accepted_parents", "selected_sample_ids"}
_REMOVED = {"score_views", "source_view_bundle_policy"}


def _identifier(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,511}", value) is not None


def _catalogue(parents):
    require(type(parents) is list and 1 <= len(parents) <= MAX_SELECTED_PAGES
        and all(type(parent) is dict and _identifier(parent.get("parent_id")) for parent in parents),
        "VIEW_SELECTION_ACCEPTED_PARENTS")
    require(len(canonical_json_bytes(parents)) <= MAX_CATALOGUE_BYTES, "VIEW_SELECTION_CATALOGUE_BOUND")
    portable_text(parents)
    identifiers = [parent["parent_id"] for parent in parents]
    require(len({value.casefold() for value in identifiers}) == len(identifiers), "VIEW_SELECTION_PARENT_IDS")
    pages = {}
    for parent in parents:
        renders = parent.get("renders")
        require(type(renders) is list and bool(renders) and all(type(render) is dict for render in renders),
            "VIEW_SELECTION_FULL_SCORE_RENDERS")
        fonts = []
        for render in renders:
            font, order = render.get("font_id"), render.get("page_order")
            require(_identifier(font) and type(order) is list and bool(order)
                and all(_identifier(page) for page in order) and len(set(order)) == len(order),
                "VIEW_SELECTION_FULL_SCORE_PAGES")
            fonts.append(font)
            for number, page_id in enumerate(order, 1):
                pages[(parent["parent_id"], font, page_id)] = number
        require(len(set(fonts)) == len(fonts), "VIEW_SELECTION_FULL_SCORE_FONTS")
    require(1 <= len(pages) <= MAX_SELECTED_PAGES, "VIEW_SELECTION_PAGE_BOUND")
    return {parent["parent_id"]: parent for parent in parents}, pages


def _product_parents(accepted_parents):
    return [{key: deepcopy(value) for key, value in parent.items() if key not in _REMOVED}
        for parent in accepted_parents]


def _selected_pages(rows, parents, expected_pages, *, bindings=False):
    require(type(rows) is list and 1 <= len(rows) <= MAX_SELECTED_PAGES
        and all(type(row) is dict for row in rows), "VIEW_SELECTION_SELECTED_PAGES")
    sample_ids, actual_pages = [], []
    for row in rows:
        identity, parent_id = row.get("sample_id"), row.get("parent_id")
        require(_identifier(identity) and _identifier(parent_id) and parent_id in parents
            and row.get("view_id", "full_score") == "full_score",
            "VIEW_SELECTION_FULL_SCORE_ONLY")
        if not bindings:
            require(row.get("clean_parent_id") == identity and row.get("split_family") == parent_id
                and row.get("split") == parents[parent_id].get("split"), "VIEW_SELECTION_ACCEPTED_CLEAN_ONLY")
        require(_identifier(row.get("font_id")) and _identifier(row.get("page_id")),
            "VIEW_SELECTION_ORIGINAL_FULL_PAGE")
        key = parent_id, row["font_id"], row["page_id"]
        require(key in expected_pages and type(row.get("page_no")) is int
            and row["page_no"] == expected_pages[key], "VIEW_SELECTION_ORIGINAL_FULL_PAGE")
        # RunSource's historical full-score clean identity is bound to the
        # actual immutable parent/font/page. This checks a collected identity;
        # it never selects a predicted future RUN or invents its authority.
        require(identity == f'{parent_id}.{row["font_id"]}.p{row["page_no"]:03d}',
            "VIEW_SELECTION_ORIGINAL_SAMPLE_ID")
        sample_ids.append(identity)
        actual_pages.append(key)
    require(len({value.casefold() for value in sample_ids}) == len(sample_ids)
        and len(set(actual_pages)) == len(actual_pages), "VIEW_SELECTION_DUPLICATE_PAGE")
    # Parent records still declare every full-score font/page. The selector
    # cannot publish a cropped/incomplete source or retain an unrelated parent.
    require(set(actual_pages) == set(expected_pages), "VIEW_SELECTION_COMPLETE_FULL_SCORES")
    return sample_ids


def make_view_selection(accepted_parents, selected_rows):
    """Return product parents plus a defensive original-view descriptor.

    The caller must already have collected the complete accepted RUN source.
    Validation at the public provenance boundary independently replays its
    immutable source/request/plan authority using the preserved catalogue.
    """
    parents, pages = _catalogue(accepted_parents)
    identities = _selected_pages(selected_rows, parents, pages)
    selection = {"policy_id": POLICY, "accepted_parents": deepcopy(accepted_parents),
        "selected_sample_ids": identities}
    return _product_parents(accepted_parents), selection


def validate_view_selection(selection, base, product_parents, plan, clean_bindings):
    """Bind the unchanged full accepted views to a full-score-only product."""
    require(type(selection) is dict and set(selection) == _FIELDS and selection["policy_id"] == POLICY,
        "VIEW_SELECTION_SCHEMA")
    accepted = selection["accepted_parents"]
    parents, pages = _catalogue(accepted)
    require(type(base) is dict and base.get("kind") == "accepted_run_source_set_v1", "VIEW_SELECTION_ACCEPTED_SOURCE_SET")
    from .source_provenance import validate_source_provenance
    # This is the original all-view authority, with no alternate bypass or
    # reader/compiler import. Missing M1 parts still fail before selection.
    validate_source_provenance(base, accepted)
    require(type(product_parents) is list
        and canonical_json_bytes(product_parents) == canonical_json_bytes(_product_parents(accepted)),
        "VIEW_SELECTION_PRODUCT_PARENT_BINDING")
    require(type(plan) is dict and plan.get("profile") == PROFILE and plan.get("retain_existing_children") is False,
        "VIEW_SELECTION_PROFILE_SCOPE")
    identities = _selected_pages(clean_bindings, parents, pages, bindings=True)
    require(type(selection["selected_sample_ids"]) is list and selection["selected_sample_ids"] == identities,
        "VIEW_SELECTION_SAMPLE_BINDING")
    plan_pages = plan.get("pages")
    require(type(plan_pages) is list and len(plan_pages) == len(clean_bindings)
        and all(type(page) is dict and set(page) in ({"sample_id", "clean_image_sha256"},
            {"sample_id", "clean_image_sha256", "capture_ids"}) for page in plan_pages),
        "VIEW_SELECTION_PLAN_PAGES")
    selected = [{key: value for key, value in page.items() if key != "capture_ids"} for page in plan_pages]
    require(all(type(binding.get("clean_image_sha256")) is str
        and re.fullmatch(r"[a-f0-9]{64}", binding["clean_image_sha256"]) for binding in clean_bindings)
        and selected == [{"sample_id": binding["sample_id"], "clean_image_sha256": binding["clean_image_sha256"]}
            for binding in clean_bindings], "VIEW_SELECTION_PLAN_BINDING")
    return None
