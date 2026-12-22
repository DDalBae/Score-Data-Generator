"""Read-only, self-contained capture products and their portable provenance."""
from copy import deepcopy
import re

from .contract import canonical_digest, digest, read_file, require, root_directory
from score_data_generator.filesystem.safety import files as tree_files, safe_parts

CAPTURE_SOURCE = "accepted_clean_capture_source_v1"
CAPTURE_PRODUCT = "omr_clean_capture_product_v1"


def validate_capture_provenance(source, parents):
    from .source_provenance import validate_source_provenance
    fold = source.get("capture_plan", {}).get("profile") == "single-page-folds-v1"
    require(set(source) == {"kind", "base", "capture_plan", "capture_plan_sha256",
        "clean_bindings", "derived_rows_sha256", "native_generation_loads"}
        | ({"view_selection"} if fold else set()), "CAPTURE_SOURCE_SCHEMA")
    require(source["kind"] == CAPTURE_SOURCE and source["native_generation_loads"] == 0,
        "CAPTURE_SOURCE_SCOPE")
    require(source["base"].get("kind") != CAPTURE_SOURCE, "CAPTURE_SOURCE_NESTING")
    if fold:
        from .view_selection import validate_view_selection
        validate_view_selection(source["view_selection"], source["base"], parents,
            source["capture_plan"], source["clean_bindings"])
    else:
        validate_source_provenance(source["base"], parents)
    require(source["capture_plan_sha256"] == canonical_digest(source["capture_plan"]), "CAPTURE_PLAN_DIGEST")
    plan = source["capture_plan"]
    if "profile" in plan:
        from score_data_generator.optics.capture_policy import PROFILE, normalize_slot
        if fold:
            from score_data_generator.geometry.fold_capture_policy import PROFILE, REQUEST, REQUEST_V2, REQUEST_SMALL, REQUESTS, normalize_slot
        require(plan["profile"] == PROFILE and plan["retain_existing_children"] is False,
            "SINGLE_PAGE_CAPTURE_PLAN_SCOPE")
        schema = plan.get("request_schema", REQUEST) if fold else None
        if fold:
            require(schema in REQUESTS and ("request_schema" not in plan or schema in (REQUEST_V2, REQUEST_SMALL)), "FOLD_PLAN_REQUEST_SCHEMA")
        require(set(plan) == {"profile", "pages", "captures", "budgets", "retain_existing_children", "derived_sample_ids"}
            | ({"request_schema"} if fold and schema in (REQUEST_V2, REQUEST_SMALL) else set()),
            "SINGLE_PAGE_CAPTURE_PLAN_FIELDS")
        require(all(slot == (normalize_slot(slot, request_schema=schema) if fold else normalize_slot(slot))
            for slot in plan["captures"]), "SINGLE_PAGE_NORMALIZED_SLOTS")
    bindings = source["clean_bindings"]
    require(type(bindings) is list and bool(bindings) and len({b["sample_id"] for b in bindings}) == len(bindings),
        "CAPTURE_CLEAN_BINDINGS")
    for binding in bindings:
        require(set(binding) == {"sample_id", "parent_id", "view_id", "font_id", "page_id", "page_no",
            "clean_image_sha256", "clean_roles_sha256", "source_semantic_sha256", "view_semantic_sha256", "paired_capture_seeds"},
            "CAPTURE_CLEAN_BINDING_SCHEMA")
        require(type(binding["paired_capture_seeds"]) is bool, "CAPTURE_PAIRED_SEED_BINDING")


def validate_capture_rows(source, parents, rows, files):
    from .scene_contract import SCENE_SOURCE
    if source.get("kind") == SCENE_SOURCE:
        return validate_capture_rows(source["base"], parents, rows, files)
    if source.get("kind") != CAPTURE_SOURCE:
        return
    from .views_graph import selected_view
    parent_map = {p["parent_id"]: p for p in parents}
    row_map = {r["sample_id"]: r for r in rows}
    for binding in source["clean_bindings"]:
        row = row_map.get(binding["sample_id"])
        require(row is not None and row["sample_id"] == row["clean_parent_id"], "CAPTURE_BOUND_CLEAN_MISSING")
        require(all(binding[k] == row[k] for k in ("parent_id", "font_id", "page_id", "page_no"))
            and binding["view_id"] == row.get("view_id", "full_score"), "CAPTURE_BOUND_PAGE_IDENTITY")
        require(files[row["roles"]["image"]]["sha256"] == binding["clean_image_sha256"], "CAPTURE_BOUND_CLEAN_CONTENT")
        require(canonical_digest({k: files[v]["sha256"] if v else None for k, v in row["roles"].items()})
            == binding["clean_roles_sha256"], "CAPTURE_BOUND_TRUTH_CONTENT")
        parent = parent_map[row["parent_id"]]
        view = selected_view(parent, row.get("view_id"))
        require(files[parent["semantic"]]["sha256"] == binding["source_semantic_sha256"]
            and files[view["semantic"]]["sha256"] == binding["view_semantic_sha256"], "CAPTURE_BOUND_SOURCE_CONTENT")
    derived_ids = set(source["capture_plan"]["derived_sample_ids"])
    if source["capture_plan"].get("profile") in {"single-page-optics-v1", "single-page-folds-v1"}:
        require(all(row["sample_id"] == row["clean_parent_id"] or row["sample_id"] in derived_ids
            for row in rows), "SINGLE_PAGE_UNPLANNED_CHILD")
    require(len(derived_ids) == len(source["capture_plan"]["derived_sample_ids"]), "CAPTURE_DERIVED_IDS")
    derived = [row for row in rows if row["sample_id"] in derived_ids]
    require(len(derived) == len(derived_ids) and canonical_digest(derived) == source["derived_rows_sha256"],
        "CAPTURE_DERIVED_ROWS_BINDING")
    clean_ids = {b["sample_id"] for b in source["clean_bindings"]}
    require(all(row["sample_id"] != row["clean_parent_id"] and row["clean_parent_id"] in clean_ids for row in derived),
        "CAPTURE_DERIVED_CLEAN_BINDING")
    plan = source["capture_plan"]
    selected_pages = [{k: v for k, v in page.items() if k != "capture_ids"} for page in plan["pages"]]
    require(selected_pages == [{"sample_id": b["sample_id"], "clean_image_sha256": b["clean_image_sha256"]}
        for b in source["clean_bindings"]], "CAPTURE_SELECTED_PAGE_BINDING")
    from score_data_generator.optics.capture_policy import PROFILE, planned_children
    fold = plan.get("profile") == "single-page-folds-v1"
    if fold:
        from score_data_generator.geometry.fold_capture_policy import PROFILE, planned_children
    for page in plan["pages"]:
        if "capture_ids" in page:
            ids = page["capture_ids"]
            require(plan.get("profile") == PROFILE and type(ids) is list and bool(ids)
                and all(type(k) is str for k in ids) and len(set(ids)) == len(ids)
                and set(ids) <= {slot["capture_id"] for slot in plan["captures"]}, "SINGLE_PAGE_CAPTURE_SELECTION")
    require(plan["derived_sample_ids"] == planned_children(plan), "CAPTURE_PLANNED_CHILD_MEMBERSHIP")
    if fold:
        from .fold_contract import CAPTURE_KIND, validate_fold_row, validate_fold_clean_fields
        require({r["sample_id"] for r in rows if r["sample_id"] == r["clean_parent_id"]} == clean_ids,
            "FOLD_EXACT_CLEAN_SELECTION")
        for row in rows:
            if row["sample_id"] == row["clean_parent_id"]:
                validate_fold_clean_fields(row, files)
            else:
                require(row.get("capture_kind") == CAPTURE_KIND, "FOLD_EXPLICIT_CHILD_KIND")
                validate_fold_row(row, files)
        return
    # A backside is a clean source dependency, not an extra front truth layer.
    # Keep it in the product even when the ordinary selected-page filter would
    # otherwise omit that clean row. Its actual pixels are checked at decode.
    from score_data_generator.optics.capture_policy import page_slots
    from .show_through import expected_donor_binding
    for page in plan["pages"]:
        front = row_map[page["sample_id"]]
        for slot in page_slots(plan, page):
            selected = slot.get("optics", {}).get("appearance", {}).get("show_through")
            if selected is None:
                continue
            from score_data_generator.optics.paper_material_policy import supports_show_through_material
            expected = expected_donor_binding(front, selected, parent_map, row_map, files,
                distinct_family=supports_show_through_material(slot.get('optics', {})))
            require(expected["clean_sample_id"] in row_map, "SHOW_THROUGH_DONOR_NOT_RETAINED")
            child_id = front["sample_id"] + "." + slot["capture_id"]
            require(child_id in row_map and row_map[child_id]["clean_parent_id"] == front["sample_id"],
                "SHOW_THROUGH_CHILD_FRONT_BINDING")


def validate_capture_sample(source, parent, row, transform, *, index=None):
    """Independent seed, exact-clean and original resource binding for new children."""
    if index is None:
        from .scene_contract import SCENE_SOURCE
        if source.get("kind") == SCENE_SOURCE:
            source = source["base"]
        if source.get("kind") != CAPTURE_SOURCE or row["sample_id"] not in source["capture_plan"]["derived_sample_ids"]:
            return
        selected = (next(b for b in source["clean_bindings"] if b["sample_id"] == row["clean_parent_id"]),
            next(s for s in source["capture_plan"]["captures"] if row["sample_id"] == row["clean_parent_id"] + "." + s["capture_id"]),
            next(o for o in source["base"]["runs"] if o["origin_id"] == parent["source_origin_id"]))
    else:
        selected = index.child(parent, row)
    if selected is None:
        return
    from hashlib import sha256
    from score_data_generator.contracts.json_codec import canonical_json_bytes
    binding, slot, origin = selected
    if source.get("capture_plan", {}).get("profile") == "single-page-folds-v1":
        from .fold_capture import validate_fold_request
        from score_data_generator.geometry.fold_capture_policy import REQUEST
        validate_fold_request(transform, slot, request_schema=source["capture_plan"].get("request_schema", REQUEST))
        require(transform["resource_binding"] == origin["identity"]["resource_binding"]
            and transform["source_binding"]["clean_image_sha256"] == binding["clean_image_sha256"]
            and transform["source_binding"]["clean_roles_sha256"] == binding["clean_roles_sha256"], "FOLD_CHILD_SOURCE_BINDING")
        return slot
    font = "intentional_paired_font" if binding["paired_capture_seeds"] else row["font_id"]
    component = f'capture/{font}/page/{row["page_no"]}/{slot["preset"]}'
    payload = canonical_json_bytes({"algorithm": "sha256-domain-separated-u63-v1", "component": component, "root_seed": slot["seed"]})
    seed = int.from_bytes(sha256(payload).digest()[:8], "big") & ((1 << 63) - 1)
    require(transform is not None and transform["seed"] == seed and transform["preset"] == slot["preset"]
        and transform["severity"] == slot["severity"] and transform["clean_image_sha256"] == binding["clean_image_sha256"]
        and transform["paired_font_nuisance_seed"] == binding["paired_capture_seeds"], "CAPTURE_CHILD_REQUEST_BINDING")
    if "profile" in slot:
        from .optical_capture import validate_optical_request
        validate_optical_request(transform, slot)
        require(transform["resource_binding"] == origin["identity"]["resource_binding"], "CAPTURE_CHILD_RESOURCE_BINDING")
        return
    if slot["preset"] in {"thick_book_leaf", "macro_crumple"}:
        from .sheet_capture import SHEET_ALGORITHM, validate_sheet_request
        require(transform.get("algorithm_id") == SHEET_ALGORITHM, "SHEET_CHILD_ALGORITHM_BINDING")
        validate_sheet_request(transform, slot)
        require(transform["resource_binding"] == origin["identity"]["resource_binding"], "CAPTURE_CHILD_RESOURCE_BINDING")
        return
    liquid_effects = {"coffee_ring", "coffee_spill", "liquid_splash", "water_tide"}
    default_view = "rectified_residual" if slot["preset"] in liquid_effects else "raw_camera"
    require(transform.get("material_policy") == slot.get("material_policy")
        and transform.get("view", "raw_camera") == slot.get("view", default_view)
        and transform.get("ink_attenuation", 0) == slot.get("ink_attenuation", 0), "CAPTURE_CHILD_OPTION_BINDING")
    # Match the public request's declared material parameters independently of
    # the producer's spec compiler. No map/image/renderer implementation loads.
    material = slot.get("material_policy") in {"dried_fiber_paper_v2", "deep_residual_paper_v1"}
    liquids = slot.get("liquids", [])
    if not liquids and slot["preset"] in liquid_effects:
        liquids = [{"effect": slot["preset"]}]
    expected_liquids = []
    for liquid in liquids:
        effect = liquid["effect"]
        color = [216, 216, 207] if material and effect == "water_tide" else [146, 98, 52] if material else (
            [211, 218, 221] if effect == "water_tide" else [164, 133, 89])
        expected_liquids.append({"effect": effect, "strength": liquid.get("strength", 1.),
            "coverage": liquid.get("coverage", .16 if material else .22), "color_rgb": liquid.get("color_rgb", color),
            **({"morphology": liquid.get("morphology", {"coffee_ring": "cup_contact", "liquid_splash": "impact"}.get(effect, "coalesced"))} if material else {}),
            **{key: liquid[key] for key in ("seed", "center_uv") if key in liquid}})
    require(transform.get("liquids", []) == expected_liquids, "CAPTURE_CHILD_LIQUID_REQUEST_BINDING")
    require(transform["resource_binding"] == origin["identity"]["resource_binding"], "CAPTURE_CHILD_RESOURCE_BINDING")


class SourceDataset:
    """Portable sample joins over one already collected source; page-scoped bytes."""
    def __init__(self, source, *, session=None, capture_index=None, render_session=None):
        from .index import CaptureBindingsIndex, DatasetIndex
        from .validation_session import PayloadCache, ValidationSession
        self.source = source
        self.files = source.files
        self.parents = {p["parent_id"]: p for p in source.parents}
        self.by_id = {r["sample_id"]: r for r in source.rows}
        self.index = DatasetIndex(self.parents, source.rows)
        self.session = session if session is not None else ValidationSession()
        # A worker may keep common render checks within one immutable parent.
        # Its payload session is still page-local and cleared before replay.
        require(render_session is None or type(render_session) is ValidationSession,
            "CAPTURE_RENDER_SESSION")
        self.render_session = render_session if render_session is not None else self.session
        self._payload_namespace = object()
        self.cache = PayloadCache(self)
        self.manifest = {"source": source.identity() if hasattr(source, "identity") else {}}
        self.capture_index = capture_index if capture_index is not None else CaptureBindingsIndex(
            self.manifest["source"], source.parents)
        self.scenes = deepcopy(getattr(source, "scenes", []))
        self.scene_by_id = {scene["scene_id"]: scene for scene in self.scenes}

    def payload(self, path):
        return self.session.payload(self._payload_namespace, path, self.files[path], self.source.read_payload,
            code="CAPTURE_INPUT_CONTENT_CHANGED")

    def json(self, path):
        return self.session.json(self.payload(path), portable=False)

    def with_overlay(self, *, row, files, read_payload, provenance=None, capture_index=None):
        """One independently verified child over shared immutable base indexes.

        The resolver owns only the new child's payloads. Base roles and clean
        parents remain readable through this page's existing verified session.
        """
        from collections import ChainMap
        from .validation_session import PayloadCache
        require(row["sample_id"] not in self.by_id and not any(path in self.files for path in files), "CAPTURE_OVERLAY_REPLACES_BASE")
        overlay = object.__new__(_SourceOverlay)
        overlay.base = self
        overlay.source = self.source
        overlay.files = ChainMap(files, self.files)
        overlay.parents = self.parents
        overlay.by_id = ChainMap({row["sample_id"]: row}, self.by_id)
        overlay.index = self.index
        overlay.scenes, overlay.scene_by_id = self.scenes, self.scene_by_id
        overlay.session, overlay._payload_namespace = self.session, object()
        overlay.render_session = self.render_session
        overlay.cache = PayloadCache(overlay)
        overlay.manifest = self.manifest if provenance is None else {"source": provenance}
        overlay.capture_index = self.capture_index if capture_index is None else capture_index
        overlay.local_files, overlay.local_read = files, read_payload
        return overlay


class _SourceOverlay(SourceDataset):
    def payload(self, path):
        if path not in self.local_files:
            return self.base.payload(path)
        return self.session.payload(self._payload_namespace, path, self.files[path], self.local_read,
            code="CAPTURE_INPUT_CONTENT_CHANGED")


class CaptureSource:
    def __init__(self, root, parent_ids=None):
        require(parent_ids is None, "CAPTURE_SOURCE_SUBSET_REQUIRES_NEW_CAPTURE_PLAN")
        self.root = root_directory(root)
        from score_data_generator.contracts.json_codec import parse_json_strict
        record_bytes = read_file(self.root, "CAPTURE.json")
        self.record = parse_json_strict(record_bytes)
        self.snapshot = digest(record_bytes)
        value = self.record
        from .scene_contract import SCENE_PRODUCT, validate_scene_provenance_rows
        scene_product = value.get("schema_version") == SCENE_PRODUCT
        from .scene_contract import SCENE_SOURCE
        require(scene_product == (value.get("source", {}).get("kind") == SCENE_SOURCE), "SCENE_PRODUCT_SOURCE_WIRE")
        from .fold_contract import FOLD_PRODUCT, CAPTURE_KIND
        fold_product = value.get("schema_version") == FOLD_PRODUCT
        folded_source = (value.get("source", {}).get("kind") == CAPTURE_SOURCE
            and value.get("source", {}).get("capture_plan", {}).get("profile") == CAPTURE_KIND)
        require(fold_product == folded_source, "FOLD_PRODUCT_SOURCE_WIRE")
        require(set(value) == {"schema_version", "source", "parents", "rows", "files", "result", "record_sha256"}
            | ({"scenes"} if scene_product else set())
            and value["schema_version"] in {CAPTURE_PRODUCT, SCENE_PRODUCT, FOLD_PRODUCT}, "CAPTURE_PRODUCT_SCHEMA")
        require(value["record_sha256"] == canonical_digest({k: v for k, v in value.items() if k != "record_sha256"}),
            "CAPTURE_PRODUCT_DIGEST")
        self.parents = deepcopy(value["parents"])
        self.rows = deepcopy(value["rows"])
        self.scenes = deepcopy(value.get("scenes", []))
        self.files = {item["path"]: deepcopy(item) for item in value["files"]}
        require(len(self.files) == len(value["files"]) and list(self.files) == sorted(self.files), "CAPTURE_FILE_INVENTORY")
        for path, item in self.files.items():
            media = {"application/json", "application/mei+xml", "image/png"}
            if fold_product:
                from score_data_generator.contracts.binary_array import MEDIA_TYPE
                media.add(MEDIA_TYPE)
            parts = safe_parts(path, "capture product payload")
            require(len(parts) >= 3 and parts[0] == "samples"
                and set(item) == {"path", "size_bytes", "sha256", "media_type"}
                and type(item["size_bytes"]) is int and 0 <= item["size_bytes"] <= 128 * 1024 * 1024
                and type(item["sha256"]) is str and re.fullmatch(r"[a-f0-9]{64}", item["sha256"])
                and item["media_type"] in media, "CAPTURE_PAYLOAD_DESCRIPTOR")
        from .source_provenance import validate_source_provenance
        validate_source_provenance(value["source"], self.parents)
        validate_capture_rows(value["source"], self.parents, self.rows, self.files)
        self.inventory = self.files
        needed = referenced_paths(self.parents, self.rows)
        if scene_product:
            needed.update(validate_scene_provenance_rows(value["source"], self.scenes, self.parents, self.rows, self.files))
        if fold_product:
            from .fold_contract import validate_fold_row, validate_fold_clean_fields
            for row in self.rows:
                needed.update(validate_fold_clean_fields(row, self.files) if row["variant"] == "clean"
                    else validate_fold_row(row, self.files))
        require(needed <= self.files.keys(), "CAPTURE_REQUIRED_PAYLOAD_MISSING")
        self.files = {path: self.inventory[path] for path in sorted(needed)}

    def collect(self):
        actual = {path.relative_to(self.root).as_posix() for path in tree_files(self.root)}
        require(actual == {"CAPTURE.json", *self.inventory}, "CAPTURE_PRODUCT_MEMBERSHIP")
        for path, item in self.inventory.items():
            payload = self.read_payload(path)
            require(len(payload) == item["size_bytes"] and digest(payload) == item["sha256"], "CAPTURE_PRODUCT_CONTENT")
        self.identity()
        return self

    def read_payload(self, path):
        return read_file(self.root, path)

    def identity(self):
        require(digest(read_file(self.root, "CAPTURE.json")) == self.snapshot, "CAPTURE_PRODUCT_CHANGED")
        return deepcopy(self.record["source"])


def referenced_paths(parents, rows):
    paths = set()
    for parent in parents:
        for view in (parent, *parent.get("score_views", [])):
            paths.add(view["semantic"])
            for render in view["renders"]:
                paths.update((render["mei"], render["document"]))
                if "engraving" in render:
                    paths.add(render["engraving"])
    for row in rows:
        paths.update(path for path in row["roles"].values() if path)
        paths.update(row.get("paper_appearance", {}).values())
        paths.update(row.get("fold_arrays", {}).values())
        paths.update(row.get("fold_clean_fields", {}).values())
        if "fold_truth" in row:
            paths.add(row["fold_truth"])
    return paths
