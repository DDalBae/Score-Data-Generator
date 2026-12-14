"""Source-bound local visual choices; no musical or relationship mutation.

The finite R7 policy responds to measured filled-ink slur conflicts. It does
not infer a collision from bounding boxes or exempt ordinary contact classes.
MEI 5 separates curvedir and endpoint visual offsets from startid/endid/time:
https://music-encoding.org/guidelines/v5/elements/slur.html
"""
from dataclasses import asdict, dataclass
import xml.etree.ElementTree as ET

from score_data_generator.contracts import canonical_sha256

LOCAL_LAYOUT_POLICY = "bounded-owner-local-layout-v2"
LOCAL_CANDIDATES = (
    "baseline", "owner_side", "owner_bulge", "owner_side_bulge",
    "owner_departure_bulge", "owner_side_departure_bulge",
    "owner_clearance_bulge", "owner_side_clearance_bulge",
)
_SLUR_FAILURES = frozenset({"SLUR_NONANCHOR_NOTEHEAD_FILL_INTRUSION",
    "SLUR_REST_FILL_INTRUSION", "SLUR_PEDAL_FILL_INTRUSION"})
_VISUAL_ATTRIBUTES = {"curvedir", "startho", "endho", "startvo", "endvo", "bulge"}


def local_layout_candidates(max_attempts=4):
    if type(max_attempts) is not int or not 1 <= max_attempts <= 8:
        raise ValueError("INVALID_LOCAL_LAYOUT_ATTEMPT_BUDGET")
    return [{"policy_id": LOCAL_LAYOUT_POLICY, "candidate_id": identity,
        "native_options": {}} for identity in LOCAL_CANDIDATES[:max_attempts]]


def validate_local_layout_candidates(candidates, max_attempts=8):
    local_layout_candidates(max_attempts)
    if (type(candidates) is not list or not 1 <= len(candidates) <= max_attempts
            or canonical_sha256(candidates) != canonical_sha256(local_layout_candidates(len(candidates)))):
        raise ValueError("INVALID_ORDERED_LOCAL_LAYOUT_CANDIDATES")


@dataclass(frozen=True, slots=True)
class LocalSlurPlacementV1:
    relation_id: str
    obstacle_ids: tuple[str, ...]
    curvedir: str
    start_ho_vu: int | None = None
    end_ho_vu: int | None = None
    start_vo_vu: int | None = None
    end_vo_vu: int | None = None
    bulge_vu: int | None = None

    def attributes(self):
        result = {"curvedir": self.curvedir}
        if self.start_vo_vu is not None or self.end_vo_vu is not None:
            raise ValueError("UNQUALIFIED_LOCAL_VERTICAL_OFFSET")
        for field, attribute in (("start_ho_vu", "startho"), ("end_ho_vu", "endho")):
            value = getattr(self, field)
            if value is not None:
                if type(value) is not int or value not in {-6, -4, -2, 2, 4, 6}:
                    raise ValueError("UNSUPPORTED_LOCAL_VISUAL_OFFSET")
                result[attribute] = f"{value}vu"
        if self.curvedir not in {"above", "below"}:
            raise ValueError("UNSUPPORTED_LOCAL_SLUR_SIDE")
        if self.bulge_vu is not None:
            if type(self.bulge_vu) is not int or self.bulge_vu not in {12, 24}:
                raise ValueError("UNSUPPORTED_LOCAL_SLUR_BULGE")
            # Two fixed quarter-span constraints, not arbitrary Bezier control
            # points. Pinned 6.2.1 AdjustSlurFromBulge solves these visual units.
            result["bulge"] = f"{self.bulge_vu} 25 {self.bulge_vu} 75"
        return result


@dataclass(frozen=True, slots=True)
class NativeLocalVisualV1:
    policy_id: str
    candidate_id: str
    baseline_conflicts_sha256: str
    slurs: tuple[LocalSlurPlacementV1, ...]

    def validate(self, score=None):
        if (self.policy_id != LOCAL_LAYOUT_POLICY or self.candidate_id not in LOCAL_CANDIDATES[1:]
                or type(self.baseline_conflicts_sha256) is not str
                or len(self.baseline_conflicts_sha256) != 64
                or any(c not in "0123456789abcdef" for c in self.baseline_conflicts_sha256)):
            raise ValueError("INVALID_LOCAL_VISUAL_POLICY")
        identities = []
        for slur in self.slurs:
            if not isinstance(slur, LocalSlurPlacementV1):
                raise ValueError("INVALID_LOCAL_SLUR_PLACEMENT_TYPE")
            slur.attributes()
            if (type(slur.relation_id) is not str or not slur.relation_id
                    or not slur.obstacle_ids or any(type(s) is not str or not s for s in slur.obstacle_ids)
                    or tuple(sorted(set(slur.obstacle_ids))) != slur.obstacle_ids):
                raise ValueError("INVALID_LOCAL_SLUR_OWNERS")
            identities.append(slur.relation_id)
        if identities != sorted(set(identities)):
            raise ValueError("DUPLICATE_OR_UNORDERED_LOCAL_SLURS")
        if score is not None:
            relations = {row.relation_id: row for row in score.relations if row.kind == "slur"}
            owners = {event.event_id for event in score.events}
            owners |= {note.note_id for event in score.events for note in event.notes}
            owners |= {c.control_id for c in getattr(score, "notation_controls", ())}
            for slur in self.slurs:
                relation = relations.get(slur.relation_id)
                if relation is None:
                    raise ValueError("LOCAL_VISUAL_UNKNOWN_SLUR_SOURCE")
                anchors = relation.note_ids or relation.event_ids
                if not set(slur.obstacle_ids) <= owners or set(slur.obstacle_ids) & {anchors[0], anchors[-1]}:
                    raise ValueError("LOCAL_VISUAL_INVALID_NONANCHOR_OWNER")

    def as_mapping(self):
        self.validate()
        value = asdict(self)
        value["slurs"] = [{**row, "obstacle_ids": list(row["obstacle_ids"])} for row in value["slurs"]]
        return value

    @classmethod
    def from_mapping(cls, value):
        keys = {"policy_id", "candidate_id", "baseline_conflicts_sha256", "slurs"}
        if type(value) is not dict or set(value) != keys or type(value["slurs"]) is not list:
            raise ValueError("INVALID_LOCAL_VISUAL_KEYS")
        rows = []
        fields = {"relation_id", "obstacle_ids", "curvedir", "start_ho_vu", "end_ho_vu", "start_vo_vu", "end_vo_vu", "bulge_vu"}
        for row in value["slurs"]:
            if type(row) is not dict or set(row) != fields or type(row["obstacle_ids"]) is not list:
                raise ValueError("INVALID_LOCAL_SLUR_KEYS")
            rows.append(LocalSlurPlacementV1(**{**row, "obstacle_ids": tuple(row["obstacle_ids"])}))
        result = cls(value["policy_id"], value["candidate_id"], value["baseline_conflicts_sha256"], tuple(rows))
        result.validate()
        return result


def derive_local_visual(score, candidate, baseline_conflicts):
    """Stable owner-order alternatives from the baseline's actual fill witnesses."""
    from score_data_generator.mei.readability_hints import derive_readability_hints
    identity = candidate["candidate_id"]
    expected = next((r for r in local_layout_candidates(8) if r["candidate_id"] == identity), None)
    if canonical_sha256(candidate) != canonical_sha256(expected):
        raise ValueError("UNBOUND_LOCAL_LAYOUT_CANDIDATE")
    if identity == "baseline":
        return None
    hints = {row["relation_id"]: row["curvedir"] for row in derive_readability_hints(score)["slur_overrides"]}
    relations = {r.relation_id: r for r in score.relations if r.kind == "slur"}
    note_ids = {note.note_id for event in score.events for note in event.notes}
    rest_ids = {event.event_id for event in score.events if event.kind in {"rest", "mrest"}}
    pedal_ids = {row.control_id for row in getattr(score, "notation_controls", ()) if row.kind == "pedal"}
    targets = {"SLUR_NONANCHOR_NOTEHEAD_FILL_INTRUSION": note_ids,
        "SLUR_REST_FILL_INTRUSION": rest_ids, "SLUR_PEDAL_FILL_INTRUSION": pedal_ids}
    obstacles = {}
    for row in baseline_conflicts:
        if row.get("failure_class") not in _SLUR_FAILURES:
            continue
        owners = row.get("owner_ids")
        if type(owners) is not list or len(owners) != 2 or owners[0] not in relations:
            raise ValueError("UNBOUND_LOCAL_CONFLICT_OWNER")
        if owners[1] not in targets[row["failure_class"]]:
            raise ValueError("LOCAL_VISUAL_INVALID_NONANCHOR_OWNER")
        obstacles.setdefault(owners[0], set()).add(owners[1])
    placements = []
    for relation_id, foreign in sorted(obstacles.items()):
        source_side = hints.get(relation_id, relations[relation_id].value or "above")
        side = ("below" if source_side == "above" else "above") if "side" in identity else source_side
        ho = (4, -2) if any(k in identity for k in ("departure", "clearance")) else (None, None)
        bulge = (24 if "clearance" in identity else 12) if "bulge" in identity else None
        placements.append(LocalSlurPlacementV1(relation_id, tuple(sorted(foreign)), side,
            ho[0], ho[1], None, None, bulge))
    result = NativeLocalVisualV1(LOCAL_LAYOUT_POLICY, identity, canonical_sha256(baseline_conflicts), tuple(placements))
    result.validate(score)
    return result


def verify_visual_only_mei(original, actual, visual):
    """Exact tree/order/text/owner/time equality except declared visual attributes.

    This is an explicit element-by-element comparison, not recursive deletion
    of keys called pitch/time. Encoded page/system breaks are ordinary tokens.
    """
    if visual is None:
        if actual != original:
            raise ValueError("LOCAL_BASELINE_CHANGED_SOURCE_MEI")
        allowed = {}
    else:
        visual.validate()
        allowed = {row.relation_id: row.attributes() for row in visual.slurs}
    left, right = ET.fromstring(original), ET.fromstring(actual)
    left_nodes, right_nodes = list(left.iter()), list(right.iter())
    if len(left_nodes) != len(right_nodes):
        raise ValueError("LOCAL_LAYOUT_CHANGED_MEI_STRUCTURE")
    witnessed, tokens = set(), []
    for a, b in zip(left_nodes, right_nodes, strict=True):
        source = a.get("{http://www.w3.org/XML/1998/namespace}id", a.get("xml:id"))
        if (a.tag != b.tag or a.text != b.text or a.tail != b.tail or len(a) != len(b)):
            raise ValueError("LOCAL_LAYOUT_CHANGED_MEI_MUSIC_OR_STRUCTURE")
        expected = dict(a.attrib)
        if source in allowed:
            if a.tag.rsplit("}", 1)[-1] != "slur" or not set(allowed[source]) <= _VISUAL_ATTRIBUTES:
                raise ValueError("LOCAL_LAYOUT_VISUAL_ATTRIBUTE_OWNER_MISMATCH")
            expected.update(allowed[source])
            witnessed.add(source)
        if b.attrib != expected:
            raise ValueError("LOCAL_LAYOUT_CHANGED_MEI_MUSIC_OWNERS_OR_TIME")
        tokens.append([a.tag, sorted(a.attrib.items()), a.text, a.tail, len(a)])
    if witnessed != set(allowed):
        raise ValueError("LOCAL_LAYOUT_UNSERIALIZED_VISUAL_OWNER")
    return canonical_sha256(tokens)
