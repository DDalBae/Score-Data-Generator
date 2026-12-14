"""Linear metadata indexes; no payload reads or serialized validation authority."""
from collections import defaultdict
from copy import deepcopy
import re

from .contract import canonical_digest, require


def files_by_shard(files):
    result = defaultdict(dict)
    for path, item in files.items():
        storage = item.get("storage", {})
        if "member" in storage:
            result[storage["path"]][path] = item
    return dict(result)


class DatasetIndex:
    """References to validated metadata, with no corpus graph or payload copies."""
    def __init__(self, parents, rows):
        self.renders = {}
        for parent in parents.values():
            for view in (parent, *parent.get("score_views", [])):
                for render in view["renders"]:
                    key = (parent["parent_id"], view.get("view_id", "full_score"), render["font_id"])
                    require(key not in self.renders, "FONT_OR_PAGE_ORDER")
                    self.renders[key] = render
        self.clean_pages = {}
        for row in rows:
            self.add_clean(row)

    def add_clean(self, row):
        if row["sample_id"] == row["clean_parent_id"]:
            self.clean_pages.setdefault(self.key(row), []).append(row["page_id"])

    @staticmethod
    def key(row):
        return row["parent_id"], row.get("view_id", "full_score"), row["font_id"]

    def render(self, row):
        return self.renders[self.key(row)]


class CaptureBindingsIndex:
    """Internal, picklable exact-provenance lookups, optionally scoped to a parent.

    This is built from checked provenance, never loaded as a manifest assertion.
    A worker transfer must itself be bound to verified immutable context bytes.
    """
    def __init__(self, source, parents=()):
        from .capture_source import CAPTURE_SOURCE
        from .scene_contract import SCENE_SOURCE
        if source.get("kind") == SCENE_SOURCE:
            source = source["base"]
        self.active = source.get("kind") == CAPTURE_SOURCE
        self.source_sha256 = canonical_digest(source)
        self.parent_id = None
        self.derived_ids = frozenset()
        self.clean = {}
        self.slots = {}
        self.origins = {}
        self.parent_origins = {}
        self.clean_by_parent = {}
        self.derived_by_parent = {}
        if not self.active:
            return
        plan = source["capture_plan"]
        self.derived_ids = frozenset(plan["derived_sample_ids"])
        require(len(self.derived_ids) == len(plan["derived_sample_ids"]), "CAPTURE_DERIVED_IDS")
        self.clean = {binding["sample_id"]: binding for binding in source["clean_bindings"]}
        require(len(self.clean) == len(source["clean_bindings"]), "CAPTURE_CLEAN_BINDINGS")
        self.slots = {slot["capture_id"]: slot for slot in plan["captures"]}
        require(len(self.slots) == len(plan["captures"]), "CAPTURE_SLOT_IDS")
        # Complete external provenance separately binds pages/capture_ids to
        # derived_sample_ids. A scoped worker carries that exact hash-bound
        # derived subset, not a Cartesian allocation for every declared slot.
        optical = bool(self.slots) and all(slot.get("profile") == "single-page-optics-v1"
            for slot in self.slots.values())
        folded = plan.get("profile") == "single-page-folds-v1"
        sparse = optical or folded
        if sparse and "pages" in plan:
            from score_data_generator.optics.capture_policy import planned_children
            if folded:
                from score_data_generator.geometry.fold_capture_policy import planned_children
            require(plan["derived_sample_ids"] == planned_children(plan), "CAPTURE_PLANNED_CHILD_MEMBERSHIP")
        self.origins = {origin["origin_id"]: origin for origin in source["base"]["runs"]}
        require(len(self.origins) == len(source["base"]["runs"]), "CAPTURE_ORIGIN_IDS")
        self.parent_origins = {parent["parent_id"]: parent["source_origin_id"] for parent in parents}
        clean_by_parent, derived_by_parent = defaultdict(list), defaultdict(list)
        for identity, binding in self.clean.items():
            parent_id = binding["parent_id"]
            clean_by_parent[parent_id].append(identity)
            for capture_id in self.slots:
                child = identity + "." + capture_id
                if sparse and child not in self.derived_ids:
                    continue
                require(child in self.derived_ids, "CAPTURE_PLANNED_CHILD_MEMBERSHIP")
                derived_by_parent[parent_id].append(child)
        require(sum(map(len, derived_by_parent.values())) == len(self.derived_ids), "CAPTURE_PLANNED_CHILD_MEMBERSHIP")
        self.clean_by_parent = {key: tuple(value) for key, value in clean_by_parent.items()}
        self.derived_by_parent = {key: frozenset(value) for key, value in derived_by_parent.items()}

    def for_parent(self, parent_id):
        """O(one parent's pages/children), without rescanning global provenance."""
        require(self.parent_id in {None, parent_id}, "CAPTURE_INDEX_PARENT_SCOPE")
        scoped = object.__new__(type(self))
        scoped.active, scoped.source_sha256, scoped.parent_id = self.active, self.source_sha256, parent_id
        identities = self.clean_by_parent.get(parent_id, ())
        scoped.clean = {identity: self.clean[identity] for identity in identities}
        scoped.derived_ids = self.derived_by_parent.get(parent_id, frozenset())
        scoped.slots = self.slots
        origin_id = self.parent_origins.get(parent_id)
        scoped.origins = {origin_id: self.origins[origin_id]} if origin_id is not None else self.origins
        scoped.parent_origins = {parent_id: origin_id} if origin_id is not None else {}
        scoped.clean_by_parent = {parent_id: identities}
        scoped.derived_by_parent = {parent_id: scoped.derived_ids}
        return scoped

    def child(self, parent, row):
        require(self.parent_id in {None, row["parent_id"]}, "CAPTURE_INDEX_PARENT_SCOPE")
        if not self.active or row["sample_id"] not in self.derived_ids:
            return None
        binding = self.clean[row["clean_parent_id"]]
        prefix = row["clean_parent_id"] + "."
        require(row["sample_id"].startswith(prefix), "CAPTURE_DERIVED_CLEAN_BINDING")
        slot = self.slots[row["sample_id"][len(prefix):]]
        origin = self.origins[parent["source_origin_id"]]
        return binding, slot, origin

    def as_mapping(self):
        """Small JSON context; its receiver must verify the outer context digest."""
        require(self.active and self.parent_id is not None, "CAPTURE_INDEX_SERIALIZATION_SCOPE")
        return deepcopy({"schema_version": "capture_parent_bindings_index_v1",
            "source_sha256": self.source_sha256, "parent_id": self.parent_id,
            "clean_bindings": list(self.clean.values()), "captures": list(self.slots.values()),
            "derived_sample_ids": sorted(self.derived_ids), "origins": list(self.origins.values()),
            "parent_origin_id": self.parent_origins[self.parent_id]})

    @classmethod
    def from_mapping(cls, value, *, source_sha256):
        """Rebuild checked lookup shapes from hash-bound internal worker input.

        ``source_sha256`` comes from the authoritative operation binding, not
        from this mapping. This method does not admit external source products.
        """
        require(type(value) is dict and set(value) == {"schema_version", "source_sha256", "parent_id",
            "clean_bindings", "captures", "derived_sample_ids", "origins", "parent_origin_id"}
            and value["schema_version"] == "capture_parent_bindings_index_v1", "CAPTURE_INDEX_SCHEMA")
        require(type(source_sha256) is str and re.fullmatch(r"[a-f0-9]{64}", source_sha256)
            and value["source_sha256"] == source_sha256, "CAPTURE_INDEX_SOURCE_BINDING")
        parent_id = value["parent_id"]
        require(type(parent_id) is str and bool(parent_id), "CAPTURE_INDEX_PARENT_SCOPE")
        for key in ("clean_bindings", "captures", "derived_sample_ids", "origins"):
            require(type(value[key]) is list, "CAPTURE_INDEX_SCHEMA")
        require(all(binding["parent_id"] == parent_id for binding in value["clean_bindings"]), "CAPTURE_INDEX_PARENT_SCOPE")
        source = {"kind": "accepted_clean_capture_source_v1",
            "capture_plan": {"captures": value["captures"], "derived_sample_ids": value["derived_sample_ids"]},
            "clean_bindings": value["clean_bindings"], "base": {"runs": value["origins"]}}
        result = cls(source, [{"parent_id": parent_id, "source_origin_id": value["parent_origin_id"]}]).for_parent(parent_id)
        result.source_sha256 = source_sha256
        return result
