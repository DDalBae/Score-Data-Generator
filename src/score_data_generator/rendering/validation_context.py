"""Byte-bound results shared only within one producer invocation.

Nothing here is serialized or accepted from SUCCESS metadata. External readers
have no context and repeat the ordinary checks. A changed file, semantic/layout
value, provider qualification, raster policy or parsed index fails closed.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import json

from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.filesystem.safety import IntegrityError


def _wire(value):
    return canonical_json_bytes(value.as_mapping() if hasattr(value, "as_mapping") else value)


def _index_snapshot(index):
    """Freeze the actual tree and derived geometry, not a mutable hash label.

    SvgIndex is shared read-only by convention. Comparing its immutable value
    snapshot also detects accidental mutation of that convention without a new
    XML parse or another geometry/readability computation.
    """
    nodes = {node: number for number, node in enumerate(index.elements)}
    shape = lambda row: (nodes[row.element], row.node_number, row.shape_number,
                         row.points, row.bbox, row.visible)
    return (
        # Expanded XML names avoid ElementTree's process-global namespace
        # serialization registry (the MEI writer legitimately changes it).
        nodes[index.root], tuple((node.tag, tuple(node.attrib.items()), node.text,
            node.tail, tuple(nodes[child] for child in node)) for node in index.elements),
        index.payload_sha256, tuple(index.raster_size),
        tuple(index.root_viewbox),
        tuple((nodes[node], nodes[parent]) for node, parent in index.parents.items()),
        tuple((key, nodes[node]) for key, node in index.by_id.items()),
        tuple((key, tuple(nodes[node] for node in rows)) for key, rows in index.by_source_id.items()),
        tuple((nodes[node], number) for node, number in index.node_numbers.items()),
        tuple((nodes[node], matrix) for node, matrix in index.matrices.items()),
        tuple((nodes[node], value) for node, value in index.hidden.items()),
        tuple((nodes[node], value) for node, value in index.in_defs.items()),
        tuple(shape(row) for row in index.shapes),
        tuple((nodes[node], shape(row)) for node, row in index.shape_by_element.items()),
    )


@dataclass(frozen=True, slots=True)
class FinalizedPageContext:
    raw: bytes
    final: bytes
    score: bytes
    engraving: bytes
    text_qualification: bytes
    raster_evidence: bytes
    index_snapshot: tuple
    readability: bytes | None = None

    @classmethod
    def capture(cls, *, raw, final, score, engraving, text_qualification, raster_evidence, index):
        return cls(bytes(raw), bytes(final), _wire(score), _wire(engraving),
                   _wire(text_qualification), _wire(raster_evidence), _index_snapshot(index))

    def with_readability(self, index, score, evidence):
        if self.score != _wire(score) or self.index_snapshot != _index_snapshot(index):
            raise IntegrityError("IN_PROCESS_PAGE_CONTEXT_MISMATCH:readability_input")
        if evidence.get("status") != "PASSED" or evidence.get("hard_failures") != []:
            raise IntegrityError("IN_PROCESS_PAGE_CONTEXT_REQUIRES_PASSED_READABILITY")
        return replace(self, readability=_wire(evidence))

    def verify_inputs(self, *, raw, final, score, engraving, text_qualification, raster_evidence, index):
        values = {"raw": bytes(raw), "final": bytes(final), "score": _wire(score),
                  "engraving": _wire(engraving), "text_qualification": _wire(text_qualification),
                  "raster_evidence": _wire(raster_evidence), "index_snapshot": _index_snapshot(index)}
        for name, value in values.items():
            if value != getattr(self, name):
                raise IntegrityError("IN_PROCESS_PAGE_CONTEXT_MISMATCH:" + name)

    def readability_evidence(self):
        # A caller receives a fresh value, never the stored immutable result.
        return None if self.readability is None else json.loads(self.readability)
