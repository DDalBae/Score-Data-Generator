"""Full portable sample consumer: no generator, renderer, CAS or frozen access."""
from __future__ import annotations

from contextlib import contextmanager

from .archive import index_shard, member_bytes
from .contract import (DEFINITIONS, MASK_ROLES, ROW_ROLES, SCHEMA, canonical_digest,
                       digest, portable_text, read_file, require,
                       root_directory, validate_descriptor)
from score_data_generator.contracts.json_codec import parse_json_strict
from .index import CaptureBindingsIndex, DatasetIndex, files_by_shard
from .validation_session import source_validation_scope


class Dataset:
    @source_validation_scope(fresh=True)
    def __init__(self, root, *, max_member_bytes=128 * 1024 * 1024, max_shard_bytes=256 * 1024 * 1024,
                 max_metadata_bytes=32 * 1024 * 1024, max_image_pixels=16_000_000,
                 _manifest_name="manifest.json"):
        self._initialize(root, max_member_bytes=max_member_bytes, max_shard_bytes=max_shard_bytes,
            max_metadata_bytes=max_metadata_bytes, max_image_pixels=max_image_pixels,
            _manifest_name=_manifest_name)

    @classmethod
    @contextmanager
    def open_operation(cls, root, **limits):
        """Fresh external package operation, including constructor validation.

        An operation owns its independent calculations from opening through
        sample traversal. No session may be supplied by a caller, restored from
        a receipt, or shared across a resource-denial boundary. Each payload is
        still read and bound to this package's descriptors before its first use.
        """
        from .validation_session import SessionDataset
        with source_validation_scope(fresh=True) as session:
            dataset = cls.__new__(cls)
            dataset._initialize(root, **limits)
            yield SessionDataset(dataset, session)

    def _initialize(self, root, *, max_member_bytes=128 * 1024 * 1024,
                    max_shard_bytes=256 * 1024 * 1024,
                    max_metadata_bytes=32 * 1024 * 1024, max_image_pixels=16_000_000,
                    _manifest_name="manifest.json"):
        require(all(type(limit) is int and limit > 0 for limit in
            (max_member_bytes, max_shard_bytes, max_metadata_bytes, max_image_pixels)), "INVALID_CONSUMER_MEMORY_BOUND")
        self.root = root_directory(root)
        self.max_member_bytes = max_member_bytes
        self.max_image_pixels = max_image_pixels
        manifest_bytes = read_file(self.root, _manifest_name, max_bytes=max_metadata_bytes)
        self.manifest = parse_json_strict(manifest_bytes)
        manifest_size = len(manifest_bytes)
        manifest = self.manifest
        from .temporal_product import PACKAGE_SCHEMA as TEMPORAL_PACKAGE,SOURCE_KIND as TEMPORAL_SOURCE,ROLE_DEFINITIONS as TEMPORAL_DEFINITIONS
        self.temporal_package=manifest.get('schema_version')==TEMPORAL_PACKAGE
        require(self.temporal_package==(manifest.get('source',{}).get('kind')==TEMPORAL_SOURCE),'TEMPORAL_WIRE_SOURCE')
        from .shared_storage import SHARED_SCHEMA, SHARED_MODE, SharedStorage
        shared_package = manifest.get("schema_version") == SHARED_SCHEMA
        require(shared_package == (manifest.get("storage_policy", {}).get("mode") == SHARED_MODE), "SHARED_STORAGE_WIRE")
        if shared_package:
            # Schema dispatch is learned from untrusted bytes. Reopen under the
            # new physical-file contract and bind that exact first document.
            checked = read_file(self.root, _manifest_name, max_bytes=max_metadata_bytes,
                expected_size=manifest_size, single_link=True)
            require(checked == manifest_bytes, "SHARED_MANIFEST_CHANGED_WHILE_OPENING")
            del checked
        del manifest_bytes
        from .scene_contract import SCENE_PACKAGE
        scene_package = manifest.get("schema_version") == SCENE_PACKAGE
        from .chord_grid_product import GRID_PACKAGE
        grid_package = manifest.get('schema_version') == GRID_PACKAGE
        if grid_package:
            require(type(manifest.get('chord_grids')) is list and manifest['chord_grids'], 'CHORD_GRID_NONEMPTY')
        from .fold_contract import FOLD_PACKAGE, FOLD_DEFINITIONS, CAPTURE_KIND
        from .capture_source import CAPTURE_SOURCE
        fold_package = manifest.get("schema_version") == FOLD_PACKAGE
        folded_source = (manifest.get("source", {}).get("kind") == CAPTURE_SOURCE
            and manifest.get("source", {}).get("capture_plan", {}).get("profile") == CAPTURE_KIND)
        require(fold_package == folded_source, "FOLD_WIRE_SOURCE")
        from .scene_contract import SCENE_SOURCE
        require(scene_package == (manifest.get("source", {}).get("kind") == SCENE_SOURCE), "SCENE_WIRE_SOURCE")
        if scene_package:
            require(type(manifest.get("scenes")) is list and len(manifest["scenes"]) > 0, "SCENE_PACKAGE_NONEMPTY")
        require(set(manifest) == {"schema_version", "package_id", "status", "status_definition", "source",
                "storage_policy", "role_definitions", "files", "shards", "parents", "index", "counts",
                "training_admitted", "recognition_prediction"} | ({"scenes"} if scene_package else set())
                | ({"chord_grids"} if grid_package else set())
                | ({"blobs", "physical_storage"} if shared_package else set()), "MANIFEST_SCHEMA")
        require(manifest["schema_version"] in {SCHEMA, SCENE_PACKAGE, GRID_PACKAGE, SHARED_SCHEMA, FOLD_PACKAGE,TEMPORAL_PACKAGE} and manifest["status"] == "PACKAGE_VERIFIED", "PACKAGE_SCHEMA_OR_STATUS")
        require(manifest["training_admitted"] is False and manifest["recognition_prediction"] is False, "SCOPE_BOUNDARY")
        require(manifest["package_id"] == "dataset-sha256-" + canonical_digest({k: v for k, v in manifest.items() if k != "package_id"}), "MANIFEST_DIGEST")
        require(manifest["role_definitions"] == (TEMPORAL_DEFINITIONS if self.temporal_package else FOLD_DEFINITIONS if fold_package else DEFINITIONS), "ROLE_DEFINITIONS")
        self.fold_package = fold_package
        portable_text(manifest)
        from .source_provenance import validate_source_provenance
        if self.temporal_package:
            from .temporal_product import validate_origin
            validate_origin(manifest['source'],manifest['parents'])
        else:
            validate_source_provenance(manifest["source"], manifest["parents"])
        self.shared_storage = SharedStorage(manifest, max_member_bytes=max_member_bytes) if shared_package else None
        self.blobs = self.shared_storage.blobs if shared_package else {}
        self.files = self.shared_storage.files if shared_package else {}
        regular_locations = set()
        for item in [] if shared_package else manifest["files"]:
            validate_descriptor(item, allow_binary=fold_package,allow_svg=self.temporal_package or grid_package)
            require(item["path"] not in self.files, "DUPLICATE_FILE")
            require(item["size_bytes"] <= max_member_bytes, "CONSUMER_MEMBER_MEMORY_BOUND")
            if "member" not in item["storage"]:
                require(item["storage"]["path"] not in regular_locations, "DUPLICATE_STORAGE_LOCATION")
                regular_locations.add(item["storage"]["path"])
            self.files[item["path"]] = item
        require(list(self.files) == sorted(self.files), "FILE_ORDER")
        self.positions = {}
        self.shard_sizes = {}
        shard_paths = set()
        physical_files = self.blobs if shared_package else self.files
        shard_members = files_by_shard(physical_files)
        for shard in manifest["shards"]:
            require(set(shard) == {"path", "size_bytes", "sha256", "codec", "member_count"}, "SHARD_SCHEMA")
            require(type(shard["size_bytes"]) is int and shard["size_bytes"] >= 10240, "SHARD_SIZE")
            require(shard["size_bytes"] <= max_shard_bytes, "CONSUMER_SHARD_MEMORY_BOUND")
            require(shard["path"] not in shard_paths and shard["size_bytes"] <= manifest["storage_policy"]["max_shard_bytes"], "SHARD_BOUNDARY_OR_DUPLICATE")
            expected = shard_members.get(shard["path"], {})
            require(len(expected) == shard["member_count"] and expected, "SHARD_MEMBERSHIP")
            self.positions.update({name: position for name, position in
                index_shard(self.root, shard, expected, single_link=shared_package).items()})
            shard_paths.add(shard["path"])
            self.shard_sizes[shard["path"]] = shard["size_bytes"]
        for item in physical_files.values():
            storage = item["storage"]
            require(("member" in storage) == (storage["path"] in shard_paths), "UNDECLARED_ARCHIVE")
        index = manifest["index"]
        require(set(index) == {"path", "size_bytes", "sha256", "rows"} and index["path"] == "index.jsonl", "INDEX_SCHEMA")
        payload = read_file(self.root, index["path"], max_bytes=max_metadata_bytes,
            expected_size=index["size_bytes"], single_link=shared_package)
        require(digest(payload) == index["sha256"] and len(payload) == index["size_bytes"], "INDEX_CONTENT")
        if shared_package:
            self.shared_storage.bind_locations(self.positions, self.shard_sizes,
                metadata_bytes=manifest_size + len(payload), policy=manifest["storage_policy"])
        self.rows = [parse_json_strict(line) for line in payload.splitlines()]
        require(len(self.rows) == index["rows"], "INDEX_COUNT")
        self.parents = {}
        self.by_id = {}
        self.scenes = manifest.get("scenes", [])
        self.chord_grids = manifest.get('chord_grids', [])
        self.scene_by_id = {}
        self._validate_links()

    def difficulty(self, parent_id):
        """Read requested grade and freshly recomputed full-source complexity.

        Uses only package source bytes; no native/image/producer imports.
        Full rendered geometry remains the sample reader's separate duty.
        """
        from .score_variation import validate_source
        from .difficulty import observe
        parent = self.parents[parent_id]
        source = self.json(parent['semantic'])
        validate_source(source)
        return observe(source)

    def diversity(self, parent_id):
        """Actual content fingerprints and versioned origin/split group."""
        from .music_diversity import observe
        return observe(self.json(self.parents[parent_id]['semantic']))

    def _reference(self, value, media=None):
        require(value in self.files, "MISSING_DEPENDENCY")
        if media:
            require(self.files[value]["media_type"] == media, "ROLE_MEDIA_MISMATCH")

    def _validate_links(self):
        if self.temporal_package:
            from .temporal_product import validate_links
            return validate_links(self)
        from .views_graph import selected_view
        fingerprints, semantic_splits, all_references = {}, {}, set()
        for parent in self.manifest["parents"]:
            identity = parent["parent_id"]
            source_prefix = "samples/" + identity + "/" if "source_origin_id" in parent else None
            require(identity not in self.parents and parent["split_family"] == identity, "PARENT_IDENTITY")
            require(parent["split"] in {"train", "validation", "test"}, "SPLIT")
            for key, seen in ((parent["semantic_fingerprint"], fingerprints), (self.files.get(parent["semantic"], {}).get("sha256"), semantic_splits)):
                require(key not in seen or seen[key] == parent["split"], "CROSS_SPLIT_SEMANTIC_DUPLICATE")
                seen[key] = parent["split"]
            self._reference(parent["semantic"], "application/json")
            # One locally owned, verified semantic snapshot per parent for
            # these read-only joins. No lookup survives a new package open.
            source = self.json(parent['semantic'])
            from .percussion_techniques import validate_requested as validate_percussion_techniques
            validate_percussion_techniques(source, parent.get('source_percussion_technique_request'))
            from .fretted_source import validate_requested as validate_fretted_request
            validate_fretted_request(source, parent.get('source_fretted_request'))
            if source_prefix:
                require(parent["semantic"].startswith(source_prefix), "SOURCE_PARENT_PAYLOAD_PATH")
            all_references.add(parent["semantic"])
            if "source_page_policy" in parent:
                from .page_policy import validate_page_policy
                validate_page_policy(parent["source_page_policy"])
            if "source_print_allocation" in parent:
                from .print_allocation import validate_render_allocations
                validate_render_allocations(parent)
                from .document_authority import validate_sample
                from .harmony_source_authority import identity_for_parent
                validate_sample(identity_for_parent(self.manifest['source'],parent),parent,
                    source)
            views = parent.get("score_views", [])
            bundle = "source_view_bundle_policy" in parent
            from .views_graph import validate_view_manifest_count
            validate_view_manifest_count(views,bundle,lambda:source,self.json)
            require(type(views) is list
                and len({v["view_id"] for v in views}) == len(views), "VIEW_MANIFEST_IDS")
            if bundle:
                from score_data_generator.notation.view_bundles import validate_manifest_selection
                validate_manifest_selection(parent, source)
                if parent['source_view_bundle_policy']['policy_id'] == 'quartet-all-parts-v1':
                    from .ensemble_interaction import validate_requested_interaction
                    validate_requested_interaction(source, source, parent.get("source_ensemble_interaction_request"))
                elif parent["source_view_bundle_policy"]["policy_id"] == "instrumental-all-parts-v1":
                    from .instrumental_authority import identity_for_parent, validate_sample_authority
                    validate_sample_authority(identity_for_parent(self.manifest['source'],parent),parent,source)
            if "source_ensemble_interaction_request" in parent:
                from .quartet_authority import identity_for_parent, validate_sample_authority
                validate_sample_authority(identity_for_parent(self.manifest["source"], parent), parent,
                    source)
            from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY
            harmony_request = parent.get("source_structured_harmony")
            if "source_composition" in parent:
                from .harmony_source_authority import identity_for_parent
                from .composition_source_authority import validate_sample_authority
                validate_sample_authority(identity_for_parent(self.manifest["source"], parent), parent,
                    source)
            if type(harmony_request) is dict and harmony_request.get("policy_id") == EXTENSIONS_POLICY:
                from .harmony_source_authority import identity_for_parent, validate_sample_authority
                validate_sample_authority(identity_for_parent(self.manifest["source"], parent), parent,
                    source)
            for view in [parent, *views]:
                if view is not parent:
                    require(set(view) - {"source_page_policy", "source_cue_overlay"} == {"view_id", "semantic", "part_order", "renders"}
                        and view["view_id"] != "full_score", "VIEW_MANIFEST_SCHEMA")
                    if 'source_cue_overlay' in view:
                        from .part_cue_overlay import validate_requested as validate_cue_requested
                        validate_cue_requested(source, self.json(view['semantic']), view['source_cue_overlay'])
                    if "source_page_policy" in view:
                        from .page_policy import validate_page_policy
                        validate_page_policy(view["source_page_policy"])
                        require("source_page_policy" in parent, "VIEW_PAGE_POLICY_PARENT_REQUIRED")
                    self._reference(view["semantic"], "application/json")
                    if source_prefix:
                        require(view["semantic"].startswith(source_prefix), "SOURCE_PARENT_PAYLOAD_PATH")
                    all_references.add(view["semantic"])
                fonts = set()
                for render in view["renders"]:
                    if source_prefix:
                        require(all(render[k].startswith(source_prefix) for k in ("mei", "document")), "SOURCE_PARENT_PAYLOAD_PATH")
                    require(render["font_id"] not in fonts and render["page_order"] and len(render["page_order"]) == len(set(render["page_order"])), "FONT_OR_PAGE_ORDER")
                    self._reference(render["mei"], "application/mei+xml")
                    self._reference(render["document"], "application/json")
                    all_references.update((render["mei"], render["document"]))
                    from .state_display import algorithm_version
                    from .harmony_source_authority import identity_for_parent
                    state_engraving = algorithm_version(identity_for_parent(
                        self.manifest['source'], parent).get('algorithms', {}))
                    require(("engraving" in render) == ("page_occupancy" in render
                        or "music_density" in render or state_engraving), "PAGE_OBSERVATION_ENGRAVING_REQUIRED")
                    require(("page_occupancy" in render) == (view.get("source_page_policy", parent.get("source_page_policy")) is not None), "SOURCE_PAGE_POLICY_REQUIRED")
                    from score_data_generator.notation.phrase_texture import selected as phrase_density
                    require(("music_density" in render) == ("source_polyphony_policy" in parent
                        or phrase_density(parent.get('source_score_variation'))), "SOURCE_POLYPHONY_POLICY_REQUIRED")
                    page_policy = view.get("source_page_policy", parent.get("source_page_policy"))
                    require(("page_fit" in render) == (type(page_policy) is dict and ('fit_policy' in page_policy or 'document_context' in page_policy)),
                        "PAGE_FIT_SELECTION_REQUIRED")
                    if "engraving" in render:
                        self._reference(render["engraving"], "application/json")
                        require(source_prefix is None or render["engraving"].startswith(source_prefix), "SOURCE_PARENT_PAYLOAD_PATH")
                        for field in ("page_occupancy", "music_density"):
                            if field in render:
                                require(type(render[field]) is list and len(render[field]) == len(render["page_order"]),
                                    "PAGE_OBSERVATION_DOCUMENT_MEMBERSHIP")
                        all_references.add(render["engraving"])
                        if "page_fit" in render:
                            from .page_policy import validate_page_engraving
                            validate_page_engraving(page_policy, self.json(render["engraving"]),
                                self.json(view["semantic"]), render)
                            from .page_fit import verify
                            verify(render['page_fit'],self.json(view['semantic']),self.json(render['engraving']),self.payload(render['mei']))
                    fonts.add(render["font_id"])
            self.parents[identity] = parent
        self.index = DatasetIndex(self.parents, ())
        for row in self.rows:
            optional = {"view_id", "paper_appearance"}
            if self.fold_package:
                optional |= {"capture_kind", "fold_arrays", "fold_truth", "fold_clean_fields"}
            require(type(row) is dict and set(row) - optional == {"sample_id", "parent_id", "clean_parent_id", "split_family", "split", "font_id",
                "page_id", "page_no", "variant", "coordinate_frame", "raster_size", "roles", "role_frames", "not_computed"}, "ROW_SCHEMA")
            require(row["sample_id"] not in self.by_id and row["parent_id"] in self.parents, "DUPLICATE_SAMPLE_OR_ORPHAN")
            parent = self.parents[row["parent_id"]]
            require(row["split"] == parent["split"] and row["split_family"] == parent["split_family"], "SPLIT_LINEAGE")
            view = selected_view(parent, row.get("view_id"))
            render = self.index.renders.get(self.index.key(row))
            require(render is not None and type(row["page_no"]) is int and 1 <= row["page_no"] <= len(render["page_order"]), "PAGE_LINEAGE")
            require(render["page_order"][row["page_no"] - 1] == row["page_id"], "PAGE_ORDER")
            clean = row["sample_id"] == row["clean_parent_id"]
            frame = "CLEAN_PX" if clean else "DEGRADED_PX"
            require(row["coordinate_frame"] == frame and (row["variant"] == "clean") == clean, "VARIANT_FRAME")
            require(set(row["roles"]) == ROW_ROLES and set(row["role_frames"]) == ROW_ROLES, "MALFORMED_ROLE")
            require(row["role_frames"] == {role: "CLEAN_PX" if role == "alignment" else frame for role in ROW_ROLES}, "ROLE_FRAME")
            require((row["roles"]["transform"] is None) == clean, "TRANSFORM_REQUIRED")
            require(type(row["raster_size"]) is list and len(row["raster_size"]) == 2 and all(type(n) is int and n > 0 for n in row["raster_size"]), "RASTER_SIZE")
            require(row["raster_size"][0] * row["raster_size"][1] <= self.max_image_pixels, "DECODED_IMAGE_PIXEL_BOUND")
            if self.fold_package:
                from .fold_contract import validate_fold_row, validate_fold_clean_fields
                require("paper_appearance" not in row, "FOLD_PAPER_ARRAYS_UNSUPPORTED")
                if clean:
                    require(not {"capture_kind", "fold_arrays", "fold_truth"} & set(row), "FOLD_CLEAN_CAPTURE_FIELDS")
                    all_references.update(validate_fold_clean_fields(row, self.files))
                else:
                    require("fold_clean_fields" not in row, "FOLD_CHILD_CLEAN_FIELDS")
                    all_references.update(validate_fold_row(row, self.files, max_image_pixels=self.max_image_pixels))
            for role, value in row["roles"].items():
                if value is not None:
                    if "source_origin_id" in parent:
                        require(value.startswith("samples/" + row["parent_id"] + "/"), "SOURCE_PARENT_PAYLOAD_PATH")
                    self._reference(value, "image/png" if role in {*MASK_ROLES, "image"} else "application/json")
                    all_references.add(value)
            if "paper_appearance" in row:
                from .paper_capture import PAPER_ROLES
                from score_data_generator.materials.policy import SHEET_ARRAY_ROLES
                expected_roles = set(SHEET_ARRAY_ROLES) | {"leaf_coverage"} if row["variant"] in {"thick_book_leaf", "macro_crumple"} else set(PAPER_ROLES)
                capture = self.json(row["roles"]["transform"]) if not clean else None
                if capture and capture.get("algorithm_id") == "single_page_optical_capture_v1":
                    from .optical_capture import optical_roles
                    expected_roles = set(optical_roles(capture["optics"]))
                require(not clean and type(row["paper_appearance"]) is dict and set(row["paper_appearance"]) == expected_roles, "PAPER_ARRAY_MANIFEST")
                for value in row["paper_appearance"].values():
                    require(value.startswith("samples/" + row["parent_id"] + "/"), "SOURCE_PAPER_PAYLOAD_PATH")
                    self._reference(value, "image/png")
                    all_references.add(value)
            self.by_id[row["sample_id"]] = row
            self.index.add_clean(row)
        if self.scenes:
            from .scene_contract import validate_scene_provenance_rows
            all_references.update(validate_scene_provenance_rows(self.manifest["source"], self.scenes,
                self.manifest["parents"], self.rows, self.files, max_image_pixels=self.max_image_pixels))
            self.scene_by_id = {scene["scene_id"]: scene for scene in self.scenes}
        if self.chord_grids:
            from .chord_grid_product import validate_links
            all_references.update(validate_links(self.chord_grids, self.parents, self.files))
        require(all_references == set(self.files), "UNREFERENCED_OR_MISSING_PAYLOAD")
        for row in self.rows:
            clean = self.by_id.get(row["clean_parent_id"])
            require(clean is not None and clean["sample_id"] == clean["clean_parent_id"] and all(clean[key] == row[key]
                for key in ("parent_id", "split", "font_id", "page_id", "page_no"))
                and clean.get("view_id") == row.get("view_id"), "CLEAN_PARENT_LINK")
        for parent in self.parents.values():
            for view in [parent, *parent.get("score_views", [])]:
                for render in view["renders"]:
                    actual = self.index.clean_pages.get((parent["parent_id"],
                        view.get("view_id", "full_score"), render["font_id"]), [])
                    require(actual == render["page_order"], "MISSING_OR_REORDERED_CLEAN_PAGE")
        counts = self.manifest["counts"]
        from .capture_source import validate_capture_rows
        validate_capture_rows(self.manifest["source"], self.manifest["parents"], self.rows, self.files)
        self.capture_index = CaptureBindingsIndex(self.manifest["source"], self.manifest["parents"])
        clean_count = sum(row["sample_id"] == row["clean_parent_id"] for row in self.rows)
        expected_counts = {"parents": len(self.parents), "clean_images": clean_count,
            "capture_children": len(self.rows) - clean_count, "score_images": len(self.rows),
            "staff_masks": len(self.rows) * 3, "payload_bytes": sum(item["size_bytes"] for item in self.files.values()),
            "score_png_bytes": sum(self.files[r["roles"]["image"]]["size_bytes"] for r in self.rows)}
        if self.fold_package:
            from .fold_contract import fold_counts
            extra = fold_counts(self.rows, self.files)
            expected_counts.update(extra)
            expected_counts["staff_masks"] += extra["fold_masks"]
        if self.scenes:
            from .scene_contract import scene_counts
            extra = scene_counts(self.scenes, self.files)
            expected_counts.update(extra)
            expected_counts["score_images"] += extra["raw_scenes"] + extra["page_crops"]
            expected_counts["staff_masks"] += extra["scene_staff_masks"]
            expected_counts["score_png_bytes"] += extra["scene_score_png_bytes"]
        if self.chord_grids:
            from .chord_grid_product import counts as grid_counts
            expected_counts.update(grid_counts(self.chord_grids))
        require(counts == expected_counts, "COUNT_BINDING")

    def _read_payload(self, path):
        item = self.files[path]
        if self.shared_storage is not None:
            item, _binding = self.shared_storage.resolve(path, item, self.positions, self.shard_sizes)
            path = item["path"]
        if "member" in item["storage"]:
            value = member_bytes(self.root, item["storage"], self.positions[path], self.shard_sizes[item["storage"]["path"]],
                single_link=self.shared_storage is not None)
        else:
            value = read_file(self.root, item["storage"]["path"], max_bytes=self.max_member_bytes, expected_size=item["size_bytes"])
        return value

    def payload(self, path):
        item = self.files[path]
        value = self._read_payload(path)
        require(len(value) == item["size_bytes"] and digest(value) == item["sha256"], "PAYLOAD_CONTENT")
        return value

    def json(self, path):
        value = parse_json_strict(self.payload(path))
        portable_text(value)
        return value

    def load_sample(self, sample_id, *, requested_targets=(), decode_images=True):
        return self.validation_session().load_sample(sample_id, requested_targets=requested_targets, decode_images=decode_images)

    def validation_session(self, **bounds):
        """Explicit bounded snapshot for one operation; later operations rehash."""
        from .validation_session import SessionDataset, ValidationSession
        return SessionDataset(self, ValidationSession(**bounds))

    def iter_samples(self, *, split=None, requested_targets=(), decode_images=True):
        yield from self.validation_session().iter_samples(split=split,
            requested_targets=requested_targets, decode_images=decode_images)

    def load_scene(self, scene_id, *, decode_images=True):
        return self.validation_session().load_scene(scene_id, decode_images=decode_images)

    def load_chord_grid(self, parent_id, *, decode_images=True):
        from .chord_grid_product import load_grid
        entry = next((c for c in self.chord_grids if c['parent_id'] == parent_id), None)
        require(entry is not None, 'CHORD_GRID_UNKNOWN_PARENT')
        return load_grid(self.validation_session(), entry, decode_images=decode_images)

    def iter_scenes(self, *, split=None, decode_images=True):
        yield from self.validation_session().iter_scenes(split=split, decode_images=decode_images)


def verify_package(root, *, decode_images=True, _manifest_name="manifest.json", _decode_chart_images=False):
    _, report = _inspect_package(root, decode_images=decode_images,
        _manifest_name=_manifest_name, _decode_chart_images=_decode_chart_images)
    return report


def _inspect_package(root, *, decode_images, _manifest_name="manifest.json", _decode_chart_images=False):
    """Return the checked index and report together for this single inspection."""
    with Dataset.open_operation(root, _manifest_name=_manifest_name) as scoped:
        dataset = scoped.dataset
        scoped.remaining = set(dataset.files)
        for _sample in scoped.iter_samples(decode_images=decode_images):
            pass
        for _scene in scoped.iter_scenes(decode_images=decode_images):
            pass
        if dataset.chord_grids:
            from .chord_grid_product import load_grid
            for entry in dataset.chord_grids:
                load_grid(scoped, entry, decode_images=decode_images or _decode_chart_images)
        # Include every declared payload, even roles not materialized by a sample.
        # Payloads already read by joins are not reopened for a separate byte pass.
        for path in sorted(scoped.remaining):
            scoped.payload(path)
        return dataset, {"status": "PACKAGE_VERIFIED", "package_id": dataset.manifest["package_id"],
            "parents": len(dataset.parents), "samples": len(dataset.rows), "files": len(dataset.files),
            "shards": len(dataset.manifest["shards"]), "decoded_images": decode_images,
            **({'staffless_chord_grids': len(dataset.chord_grids)} if dataset.chord_grids else {}),
            "training_admitted": False, "recognition_prediction": False,
            "definition": "bytes/schema/lineage verified; not global feature coverage or corpus admission",
            **({"physical_storage": {**dataset.shared_storage.counts,
                "physical_package_bytes": dataset.shared_storage.package_bytes},
                "validation_session": {"max_bytes": scoped.session.max_bytes, "max_entries": scoped.session.max_entries,
                    "retained_bytes": scoped.session.retained_bytes, "counters": dict(scoped.session.counters),
                    "unverified_payloads": len(scoped.remaining)}}
                if dataset.shared_storage is not None else {}),
            **({"raw_scenes": len(dataset.scenes), "scene_pages": sum(len(s["pages"]) for s in dataset.scenes)} if dataset.scenes else {})}
