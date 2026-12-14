"""Operation-owned immutable page inputs, never serialized validation authority."""
from dataclasses import dataclass, field
from hashlib import sha256
import json
import sys

from score_data_generator.contracts import canonical_json_bytes

MAX_GEOMETRY_INPUT_BYTES = 32 * 1024 * 1024
_TARGETS = ("amodal_staff_coverage", "nonstaff_foreground_coverage", "overlap_ignore", "sampling_valid_mask")


@dataclass(frozen=True, slots=True)
class GeometryInputs:
    """Detached canonical inputs; every mutable return is independently decoded.

    Creating this value does not assert that a source passed admission. The
    operation creates it after independent clean-page checks. Resume/external
    operations must reconstruct it from newly checked actual source content.
    """
    _payload: bytes
    _metadata: bytes
    _targets: tuple
    digest: str = field(init=False)
    retained_bytes: int = field(init=False)

    def __post_init__(self):
        if (type(self._payload) is not bytes or type(self._metadata) is not bytes
                or type(self._targets) is not tuple or len(self._targets) != len(_TARGETS)
                or any(type(value) is not bytes for value in self._targets)):
            raise ValueError("GEOMETRY_INPUT_IMMUTABLE_BYTES")
        size = sys.getsizeof(self._payload) + sys.getsizeof(self._metadata) + sys.getsizeof(self._targets)
        size += sum(sys.getsizeof(value) for value in self._targets) + 1024
        if size > MAX_GEOMETRY_INPUT_BYTES:
            raise ValueError("GEOMETRY_INPUT_RETENTION_BOUND")
        object.__setattr__(self, "retained_bytes", size)
        # The digest is always computed from owned bytes, never supplied as a
        # prevalidated claim by a caller or a resumed/serialized record.
        binding = sha256(canonical_json_bytes({"payload": sha256(self._payload).hexdigest(),
            "metadata": sha256(self._metadata).hexdigest(),
            "targets": {name: sha256(value).hexdigest() for name, value in zip(_TARGETS, self._targets, strict=True)}})).hexdigest()
        object.__setattr__(self, "digest", binding)

    @classmethod
    def from_inputs(cls, staff, visual, document, targets):
        payload = canonical_json_bytes({"staff": staff, "visual": visual, "document": document})
        metadata = canonical_json_bytes(targets.metadata)
        pngs = tuple(getattr(targets, name + "_png") for name in _TARGETS)
        if any(type(value) is not bytes for value in pngs):
            raise ValueError("GEOMETRY_INPUT_TARGET_BYTES")
        size = sys.getsizeof(payload) + sys.getsizeof(metadata) + sys.getsizeof(pngs) + sum(sys.getsizeof(value) for value in pngs)
        # Include the fixed object/digest header conservatively. Oversized
        # pages use the original per-call binding path without retaining this.
        if size + 1024 > MAX_GEOMETRY_INPUT_BYTES:
            return None
        return cls(payload, metadata, pngs)

    def inputs(self):
        """Fresh mutable source graphs, isolated from both source and cache."""
        return json.loads(self._payload)

    def targets(self):
        from score_data_generator.supervision.staff_targets import StaffTargets
        coverage, foreground, ignore, valid = self._targets
        return StaffTargets(coverage, ignore, valid, json.loads(self._metadata), foreground)

    def binding(self, transform, lineage):
        return sha256(canonical_json_bytes({"policy": "owned_geometry_inputs_v1", "source": self.digest,
            "transform": transform.as_mapping(), "lineage": lineage})).hexdigest()
