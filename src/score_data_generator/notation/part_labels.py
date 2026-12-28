"""Engraving labels for repeated strings and single-staff winds.

The score and its StaffGroup labels remain the musical source.  This module
resolves an engraving-only label against the original declarative part order;
it has no rendering or native dependency.
"""
from dataclasses import dataclass

from .instrument_registry import INSTRUMENTS, MAX_ENSEMBLE_PARTS


POLICY = "same-instrument-part-labels-v1"
MIXED_POLICY = "mixed-instrument-part-labels-v1"
_ROMAN = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII")
_STRINGS = frozenset(("violin", "viola", "cello", "double_bass"))


_NUMBERED = _STRINGS | frozenset(key for key, spec in INSTRUMENTS.items()
                                 if spec[2] in {'woodwind', 'brass'})


def repeated_instrument_labels(parts):
    """Name complete repeated groups in the original declared part order."""
    groups = {}
    for part in parts:
        groups.setdefault(part['instrument_id'], []).append(part)
    labels = {}
    for instrument, members in groups.items():
        if instrument not in _NUMBERED or len(members) < 2:
            continue
        if len(members) > len(_ROMAN):
            raise ValueError('PART_LABELS_PART_BUDGET')
        name, abbreviation = INSTRUMENTS[instrument][:2]
        for i, member in enumerate(members):
            labels[member['part_id']] = dict(part_id=member['part_id'], ordinal=i+1,
                label=name+' '+_ROMAN[i], abbreviation=abbreviation+' '+_ROMAN[i])
    if not labels:
        return None
    return dict(policy_id=POLICY if all(p['instrument_id'] in _STRINGS for p in parts)
        else MIXED_POLICY, parts=[labels[p['part_id']] for p in parts if p['part_id'] in labels])


def _field(value, name):
    return value.get(name) if type(value) is dict else getattr(value, name, None)


def _rows(value, name):
    rows = _field(value, name)
    if type(rows) not in (list, tuple):
        raise ValueError("PART_LABELS_" + name.upper() + "_ROWS")
    return rows


def _text(value, limit):
    return (type(value) is str and 0 < len(value) <= limit and value == value.strip()
        and all(32 <= ord(char) <= 126 for char in value) and bool(value.strip()))


@dataclass(frozen=True, slots=True)
class PartLabel:
    part_id: str
    ordinal: int
    label: str
    abbreviation: str

    def validate(self):
        if (type(self.part_id) is not str or not self.part_id
                or type(self.ordinal) is not int or not 1 <= self.ordinal <= len(_ROMAN)
                or not _text(self.label, 32) or not _text(self.abbreviation, 16)):
            raise ValueError("PART_LABELS_ROW")

    def as_mapping(self):
        self.validate()
        return {"part_id": self.part_id, "ordinal": self.ordinal,
            "label": self.label, "abbreviation": self.abbreviation}


@dataclass(frozen=True, slots=True)
class PartLabels:
    policy_id: str
    parts: tuple[PartLabel, ...]

    def validate(self):
        if (self.policy_id not in (POLICY, MIXED_POLICY) or type(self.parts) is not tuple
                or not 1 <= len(self.parts) <= MAX_ENSEMBLE_PARTS or any(type(row) is not PartLabel for row in self.parts)):
            raise ValueError("PART_LABELS_POLICY")
        for row in self.parts:
            row.validate()
        if len({row.part_id for row in self.parts}) != len(self.parts):
            raise ValueError("PART_LABELS_DUPLICATE_PART")

    def as_mapping(self):
        self.validate()
        return {"policy_id": self.policy_id, "parts": [row.as_mapping() for row in self.parts]}

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {"policy_id", "parts"}:
            raise ValueError("PART_LABELS_FIELDS")
        rows = value["parts"]
        if type(rows) is not list or not 1 <= len(rows) <= MAX_ENSEMBLE_PARTS:
            raise ValueError("PART_LABELS_PARTS")
        parts = []
        for row in rows:
            if type(row) is not dict or set(row) != {"part_id", "ordinal", "label", "abbreviation"}:
                raise ValueError("PART_LABELS_ROW_FIELDS")
            parts.append(PartLabel(**row))
        result = cls(value["policy_id"], tuple(parts))
        result.validate()
        return result


def _policy(value):
    if type(value) is PartLabels:
        value.validate()
        return value
    return PartLabels.from_mapping(value)


def _source_parts(instrumentation, *, mixed=False):
    from .register_plan import INSTRUMENTATION as REGISTER_POLICY, INSTRUMENTS as REGISTER_INSTRUMENTS
    policy = _field(instrumentation, "policy_id")
    preset = _field(instrumentation, "preset")
    registered = mixed and policy == REGISTER_POLICY and preset == "custom"
    if not registered and (policy != "declarative-instruments-v1"
            or preset not in (("custom", "chamber_orchestra") if mixed else ("custom",))):
        raise ValueError("PART_LABELS_INSTRUMENTATION_SCOPE")
    parts = _rows(instrumentation, "parts")
    if not 1 <= len(parts) <= MAX_ENSEMBLE_PARTS:
        raise ValueError("PART_LABELS_PART_BUDGET")
    identities = []
    for part in parts:
        identity, instrument = _field(part, "part_id"), _field(part, "instrument_id")
        if mixed:
            spec = INSTRUMENTS.get(instrument)
            unpitched = spec is not None and spec[3] is None
            if (type(identity) is not str or not identity or spec is None
                    or (registered and instrument not in REGISTER_INSTRUMENTS)
                    or _field(part, "section") != spec[2]
                    or _field(part, "staff_type") != ("unpitched" if unpitched else "standard")
                    or _field(part, "line_count") != (1 if unpitched else 5)
                    or _field(part, "voice_count") != 1):
                raise ValueError("PART_LABELS_MIXED_SINGLE_STAFF_SCOPE")
            identities.append(identity)
            continue
        if (type(identity) is not str or not identity or type(instrument) is not str
                or instrument not in _STRINGS
                or _field(part, "section") != "strings"
                or _field(part, "staff_type") != "standard"
                or _field(part, "line_count") != 5
                or _field(part, "voice_count") != 1):
            raise ValueError("PART_LABELS_SINGLE_STRING_SCOPE")
        identities.append(identity)
    if len(set(identities)) != len(identities):
        raise ValueError("PART_LABELS_SOURCE_PART_DUPLICATE")
    return parts


def normalize_for_instrumentation(policy, instrumentation):
    """Canonicalize row order, while rejecting incorrect owners/text/ordinals."""
    policy = _policy(policy)
    parts = _source_parts(instrumentation, mixed=policy.policy_id == MIXED_POLICY)
    by_id = {_field(part, "part_id"): part for part in parts}
    groups = {}
    for part in parts:
        groups.setdefault(_field(part, "instrument_id"), []).append(_field(part, "part_id"))
    declared = {row.part_id: row for row in policy.parts}
    if not set(declared) <= set(by_id):
        raise ValueError("PART_LABELS_UNKNOWN_PART")
    if policy.policy_id == MIXED_POLICY and any(_field(by_id[identity], "instrument_id") not in _NUMBERED
            for identity in declared):
        raise ValueError("PART_LABELS_MIXED_INSTRUMENT_SCOPE")
    repeated = [members for members in groups.values() if len(members) >= 2]
    if not repeated or any(bool(set(members) & set(declared)) != (set(members) <= set(declared))
            for members in repeated):
        raise ValueError("PART_LABELS_INCOMPLETE_REPEATED_GROUP")
    if set(declared) != {identity for members in repeated if set(members) & set(declared)
            for identity in members}:
        raise ValueError("PART_LABELS_UNIQUE_PART_RENAME")
    for members in repeated:
        if not set(members) & set(declared):
            continue
        for ordinal, identity in enumerate(members, 1):
            part = by_id[identity]
            base, short = INSTRUMENTS[_field(part, "instrument_id")][:2]
            row = declared[identity]
            if (row.ordinal != ordinal or row.label != base + " " + _ROMAN[ordinal - 1]
                    or row.abbreviation != short + " " + _ROMAN[ordinal - 1]):
                raise ValueError("PART_LABELS_ORDINAL_OR_TEXT")
    return PartLabels(policy.policy_id, tuple(declared[_field(part, "part_id")] for part in parts
        if _field(part, "part_id") in declared))


def resolve_part_labels(policy, score):
    """Resolve only leaves displayed in this full score or written part view."""
    if (_field(score, "tablature") is not None
            or _field(_field(score, "musical"), "tablature") is not None):
        raise ValueError("PART_LABELS_TAB_SCOPE")
    instrumentation = _field(score, "instrumentation")
    if instrumentation is None:
        musical = _field(score, "musical")
        instrumentation = _field(musical, "instrumentation")
    canonical = normalize_for_instrumentation(policy, instrumentation)
    if canonical != _policy(policy):
        raise ValueError("PART_LABELS_NONCANONICAL_ORDER")
    source_parts = _source_parts(instrumentation, mixed=canonical.policy_id == MIXED_POLICY)
    full_ids = [_field(part, "part_id") for part in source_parts]
    source_instrument = {_field(part, "part_id"): _field(part, "instrument_id")
        for part in source_parts}
    selected = _rows(score, "parts")
    selected_ids = [_field(part, "part_id") for part in selected]
    projection = _field(score, "view_projection")
    ensemble = _field(score, 'ensemble_context') is not None
    if projection is None:
        if selected_ids != full_ids:
            raise ValueError("PART_LABELS_FULL_SOURCE_PART_ORDER")
    elif ensemble and _field(projection,'kind')=='ensemble_display':
        if (selected_ids!=full_ids or list(_rows(projection,'selected_part_ids'))!=full_ids
                or list(_rows(projection,'source_part_ids'))!=full_ids):
            raise ValueError('PART_LABELS_ENSEMBLE_PART_ORDER')
    else:
        if (len(selected_ids) != 1 or selected_ids[0] not in full_ids
                or selected_ids != list(_rows(projection, "selected_part_ids"))
                or list(_rows(projection, "source_part_ids")) != full_ids
                or _field(projection, "kind") != "part_view"
                or _field(projection, "written_policy") != "written"
                or _field(projection, "multi_rest_policy") != "disabled"
                or _field(projection, "page_count") != 1
                or _field(projection, "view_id") != "part_" + f"{full_ids.index(selected_ids[0]) + 1:03d}"):
            raise ValueError("PART_LABELS_WRITTEN_VIEW_SCOPE")
    staves = _rows(score, "staves")
    groups = _rows(score, "staff_groups")
    by_staff = {identity: [_field(staff, "staff_id") for staff in staves
        if _field(staff, "part_id") == identity] for identity in selected_ids}
    result = {}
    for row in canonical.parts:
        if row.part_id not in selected_ids:
            continue
        part = selected[selected_ids.index(row.part_id)]
        instrument = _field(part, "instrument_id")
        base, short = INSTRUMENTS[instrument][:2]
        leaves = [group for group in groups if _field(group, "role") == "part"
            and list(_rows(group, "staff_ids")) == by_staff[row.part_id]]
        if (len(by_staff[row.part_id]) not in ((1,2,3) if ensemble else (1,)) or len(leaves) != 1
                or instrument != source_instrument[row.part_id]
                or _field(part, "label") != base or _field(part, "abbreviation") != short
                or _field(leaves[0], "label") != base or _field(leaves[0], "abbreviation") != short):
            raise ValueError("PART_LABELS_ORIGINAL_GROUP_BINDING")
        result[row.part_id] = {"part_id": row.part_id, "group_id": _field(leaves[0], "group_id"),
            "ordinal": row.ordinal, "label": row.label, "abbreviation": row.abbreviation}
    return result


def part_label_binding(policy, score):
    """Exact source/view engraving provenance for producer and portable joins."""
    resolved = resolve_part_labels(policy, score)
    instrumentation = _field(score, "instrumentation")
    if instrumentation is None:
        instrumentation = _field(_field(score, "musical"), "instrumentation")
    full_ids = [_field(part, "part_id") for part in _source_parts(instrumentation,
        mixed=_policy(policy).policy_id == MIXED_POLICY)]
    selected = [_field(part, "part_id") for part in _rows(score, "parts")]
    projection = _field(score, "view_projection")
    if projection is None:
        digest = _field(score, "semantic_sha256")
        if digest is None:
            from score_data_generator.contracts import canonical_sha256
            digest = canonical_sha256(score)
    else:
        digest = _field(projection, "source_semantic_sha256")
    return {"policy": _policy(policy).as_mapping(), "source_semantic_sha256": digest,
        "full_source_part_order": full_ids, "selected_part_ids": selected,
        "view_id": _field(projection, "view_id") if projection is not None else "full_score",
        "resolved": [resolved[identity] for identity in selected if identity in resolved]}
