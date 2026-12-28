"""Bounded, operation-local reuse of immutable bytes actually read and hashed.

Fresh public operations create fresh sessions. A session is a snapshot of each
payload when first accessed, not a promise that its mutable path stayed intact.
No cache entry or validator result is serialized as external trust authority.
"""
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import MutableMapping
from copy import deepcopy
from dataclasses import fields, is_dataclass
import json
import sys

from .contract import canonical_digest, digest, portable_text, require
from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict

VALIDATOR_REVISION = "portable_source_document_links_v1"

_SOURCE_VALIDATION_SESSION = ContextVar("source_validation_session", default=None)


def _plain_json_containers(value):
    """Reject lossy container coercions without encoding and parsing twice.

    The canonical encoder still checks finite numbers and NFC text. Requiring
    actual JSON container types also excludes a tuple or custom equality hook
    from aliasing an already validated list/dict snapshot.
    """
    kind = type(value)
    if kind is dict:
        return all(type(key) is str and _plain_json_containers(child) for key,child in value.items())
    if kind is list:
        return all(_plain_json_containers(child) for child in value)
    return kind in (str,int,float,bool,type(None))


@contextmanager
def source_validation_scope(session=None, *, fresh=False):
    """Bound source-only proof reuse to one operation or its existing session.

    External package entry points select ``fresh``. Nested producer checks may
    share their operation's proof, but cannot supply persisted validation data.
    """
    require(type(fresh) is bool and not (fresh and session is not None),
        "SOURCE_VALIDATION_SCOPE")
    current = _SOURCE_VALIDATION_SESSION.get()
    owned = session is None and (fresh or current is None)
    if session is None:
        session = ValidationSession() if owned else current
    require(type(session) is ValidationSession, "SOURCE_VALIDATION_SESSION")
    token = _SOURCE_VALIDATION_SESSION.set(session)
    try:
        yield session
    finally:
        _SOURCE_VALIDATION_SESSION.reset(token)
        if owned:
            session.clear(reason="scope_exit")


def source_validation_result(authority, revision, source, validate):
    """Reuse independent success only for the actual complete JSON snapshot.

    The key never trusts a claimed semantic hash. Both input and result are
    private immutable bytes; each result is decoded into a new mutable object.
    A fresh public operation has no prior proof, and exceptions are not stored.
    """
    session = _SOURCE_VALIDATION_SESSION.get()
    if session is None:
        return validate(source)
    require(type(authority) is str and bool(authority) and type(revision) is str
        and bool(revision) and callable(validate), "SOURCE_VALIDATION_OWNER")
    require(type(source) is dict and _plain_json_containers(source), "SOURCE_VALIDATION_JSON_INPUT")
    raw = canonical_json_bytes(source)
    key = ("independent_source", authority, revision, digest(raw), len(raw))
    def compute():
        # These bytes were strictly encoded above. Decode only on a miss and
        # keep the private mutable graph isolated from the caller.
        snapshot = json.loads(raw)
        result = validate(snapshot)
        require(canonical_json_bytes(snapshot) == raw, "SOURCE_VALIDATION_INPUT_MUTATED")
        return canonical_json_bytes(result)
    result = session.invariant(key, compute)
    require(canonical_json_bytes(source) == raw, "SOURCE_VALIDATION_INPUT_CHANGED")
    return json.loads(result)


def operation_computation_result(authority, revision, inputs, compute, *, result_type='json'):
    """Reuse a successful finite calculation inside this operation only.

    This stores a calculation, never a source/package validation claim. Owners
    have disjoint namespaces and must bind every actual input to their pure
    calculation. Retain exact canonical input bytes, not a caller-claimed hash.
    The existing session's byte/entry bounds and fresh-operation rules apply.
    Each result is decoded afresh; exceptions and mutated inputs are not cached.
    """
    require(type(authority) is str and bool(authority) and type(revision) is str
        and bool(revision) and callable(compute), "OPERATION_COMPUTATION_OWNER")
    require(result_type in ('json', 'bytes'), "OPERATION_COMPUTATION_RESULT_TYPE")
    require(type(inputs) is dict and _plain_json_containers(inputs),
        "OPERATION_COMPUTATION_JSON_INPUT")
    raw = canonical_json_bytes(inputs)
    computed = False
    def calculate():
        nonlocal computed
        computed = True
        result = compute()
        require(canonical_json_bytes(inputs) == raw, "OPERATION_COMPUTATION_INPUT_MUTATED")
        if result_type == 'bytes':
            require(type(result) is bytes, "OPERATION_COMPUTATION_IMMUTABLE_BYTES")
            return result
        return canonical_json_bytes(result)
    session = _SOURCE_VALIDATION_SESSION.get()
    if session is None:
        result = calculate()
    else:
        key = ("operation_computation", VALIDATOR_REVISION, authority, revision, result_type, raw)
        result = session._get(key)
        if result is None:
            result = calculate()
            session._put(key, result)
        session._count("operation_computation_computes" if computed else "operation_computation_hits")
    require(canonical_json_bytes(inputs) == raw, "OPERATION_COMPUTATION_INPUT_CHANGED")
    # Private results were strictly encoded by calculate(), including on the
    # first call. Return fresh containers without repeating normalization.
    return (result if result_type == 'bytes' else json.loads(result)), not computed

def clean_observation_binding(dataset, row, render, semantic, engraving, visual, staff, recorded, *, inputs=None):
    """Bind the actual clean inputs plus their verified payload and request authority."""
    parent = getattr(dataset, "parents", {}).get(row.get("parent_id"), {})
    clean = dataset.by_id[row["clean_parent_id"]]
    files = getattr(dataset, "files", None)
    content = {}
    if files is not None:
        from .views_graph import selected_view
        paths = [render["engraving"], clean["roles"]["visual"], clean["roles"]["staff_truth"]]
        if "semantic" in parent:
            paths.extend((parent["semantic"], selected_view(parent, row.get("view_id"))["semantic"]))
        content = {path: {key: files[path][key] for key in ("sha256", "size_bytes")} for path in paths}
    if inputs is None:
        actual = {"semantic": semantic, "engraving": engraving, "visual": visual, "staff": staff}
    else:
        from .clean_observation_inputs import CleanObservationInputs
        require(type(inputs) is CleanObservationInputs, "CLEAN_OBSERVATION_INPUT_OWNER")
        actual = {"owned_clean_input_sha256": inputs.content_sha256}
    from .page_policy import selected_page_policy
    return canonical_digest({**actual,
        "recorded": recorded, "content": content, "clean": clean, "clean_parent_id": row["clean_parent_id"],
        "page_no": row["page_no"], "view_id": row.get("view_id"), "font_id": render["font_id"],
        "page_order": render["page_order"], "source_page_policy": selected_page_policy(parent, row.get("view_id")),
        **({"page_fit": render["page_fit"]} if "page_fit" in render else {}),
        "source_polyphony_policy": parent.get("source_polyphony_policy"),
        **({"source_composition": parent["source_composition"], "source_engraving_key": parent["source_engraving_key"]}
            if "source_composition" in parent else {}),
        **({"source_piano_layout": parent["source_piano_layout"]} if "source_piano_layout" in parent else {}),
        **({'source_harmony_response': parent['source_harmony_response']} if 'source_harmony_response' in parent else {}),
        **({'source_harmony_bass': parent['source_harmony_bass']} if 'source_harmony_bass' in parent else {}),
        **({'source_voicing': parent['source_voicing']} if 'source_voicing' in parent else {}),
        **({'source_pitch_motion': parent['source_pitch_motion']} if 'source_pitch_motion' in parent else {}),
        **({'source_register_plan': parent['source_register_plan']} if 'source_register_plan' in parent else {}),
        **({'source_score_variation': parent['source_score_variation']} if 'source_score_variation' in parent else {}),
        **({'source_piano_hand_plan': parent['source_piano_hand_plan']} if 'source_piano_hand_plan' in parent else {}),
        **({'source_fingering_plan': parent['source_fingering_plan']} if 'source_fingering_plan' in parent else {}),
        **({'source_ossia_plan': parent['source_ossia_plan']} if 'source_ossia_plan' in parent else {}),
        **({'source_percussion_technique_request': parent['source_percussion_technique_request']}
            if 'source_percussion_technique_request' in parent else {}),
        **({'source_phrase_distribution': parent['source_phrase_distribution']} if 'source_phrase_distribution' in parent else {}),
        **({'source_rhythm_slash': parent['source_rhythm_slash']} if 'source_rhythm_slash' in parent else {}),
        **({'source_tempo_timeline': parent['source_tempo_timeline']} if 'source_tempo_timeline' in parent else {}),
        **({"source_metered_continuity": parent["source_metered_continuity"]}
            if "source_metered_continuity" in parent else {})})


def _weight(value):
    """Conservative retained Python size, counting shared children repeatedly."""
    size = sys.getsizeof(value)
    if isinstance(value, dict):
        size += sum(_weight(key) + _weight(item) for key, item in value.items())
    elif isinstance(value, (list, tuple, set, frozenset)):
        size += sum(_weight(item) for item in value)
    elif is_dataclass(value) and not isinstance(value, type):
        # Include retained cached properties as well as declared fields. These
        # finite acyclic internal geometry objects are never external receipts.
        if hasattr(value, "__dict__"):
            size += _weight(vars(value))
        else:
            size += sum(_weight(getattr(value, field.name)) for field in fields(value))
    return size


class ValidationSession:
    # Only expensive independently computed results get a protected share.
    # Raw snapshots and inexpensive JSON markers compete with payload bytes.
    # Both classes may borrow unused capacity; neither class can pin an entry.
    _PROOF_NAMESPACES = frozenset({"invariant", "validated_json", "render_observations", "operation_computation",
        "independent_feature_reference_v1", "optical_geometry_v1"})

    def __init__(self, *, max_bytes=64 * 1024 * 1024, max_entries=256, counters=None):
        require(type(max_bytes) is int and max_bytes > 0 and type(max_entries) is int and max_entries > 0,
            "VALIDATION_SESSION_BOUND")
        self.max_bytes, self.max_entries = max_bytes, max_entries
        self.entries = OrderedDict()
        self.retained_bytes = 0
        self._class_bytes = {"payload": 0, "proof": 0}
        self._class_entries = {"payload": 0, "proof": 0}
        self.counters = counters if counters is not None else {}

    def _count(self, name, value=1):
        self.counters[name] = self.counters.get(name, 0) + value

    @classmethod
    def _entry_class(cls, key):
        return "proof" if key[0] in cls._PROOF_NAMESPACES else "payload"

    _READER_PATHS = frozenset(('reader_constrained_voicing_graph',
                               'dataset.tonal_grammar.melody_path'))
    _EXPENSIVE_PATHS = _READER_PATHS | {'producer_constrained_voicing_graph',
                                         'producer.tonal_melody.path'}
    # One bar can generate dozens of short rhythm problems. They are useful
    # to adjacent groups, but their keys have no cross-page ownership.
    _PACKET_OPERATIONS = frozenset(('notation.reference_packet',
                                    'dataset.music_development.expected_latent_packet',
                                    'dataset.accompaniment_patterns.expected_bass_rhythm'))

    def transfer_music_calculations(self, target):
        """Move only exact, immutable reader arithmetic within one capture.

        The page reads and validates its own bytes, reassembles the graph
        problem, looks up the exact key and checks the actual path receipt.
        No payload, source success, geometry or producer entry crosses over.
        """
        require(type(target) is ValidationSession and target is not self,
                "VALIDATION_GRAPH_DESTINATION")
        prefix = ('operation_computation', VALIDATOR_REVISION)
        for key in tuple(self.entries):
            if (len(key) == 6 and key[:2] == prefix and key[2] in self._READER_PATHS
                    and key[4] == 'json'):
                value, _ = self._remove(key)
                target._put(key, value)

    def clear(self, *, reason="explicit"):
        require(reason in {"explicit", "scope_exit", "payload_clear"}, "VALIDATION_CACHE_CLEAR_REASON")
        self._count("validation_cache_clears_" + reason)
        for kind in self._class_entries:
            self._count("validation_cache_" + kind + "_cleared_entries", self._class_entries[kind])
            self._count("validation_cache_" + kind + "_cleared_bytes", self._class_bytes[kind])
            self._class_entries[kind] = self._class_bytes[kind] = 0
        self.entries.clear()
        self.retained_bytes = 0

    def _remove(self, key):
        value, size = self.entries.pop(key)
        kind = self._entry_class(key)
        self.retained_bytes -= size
        self._class_bytes[kind] -= size
        self._class_entries[kind] -= 1
        return value, size

    def _eviction_key(self, incoming_kind, incoming_size, *, bytes_full, entries_full):
        # Shares apply only under pressure. A lone class can use the entire
        # existing byte/entry budget. Include the incoming item when deciding
        # which class is borrowing, then evict its oldest retained item.
        borrowing = set()
        for kind in self._class_entries:
            added = int(kind == incoming_kind)
            if (bytes_full and self._class_bytes[kind] + added * incoming_size > self.max_bytes // 2
                    or entries_full and self._class_entries[kind] + added > self.max_entries // 2):
                borrowing.add(kind)
        # Under entry pressure, recycle the oldest short packet before a
        # proof needed by the next child or page. Fall through to ordinary
        # entries, then expensive paths. Byte pressure still uses class LRU.
        oldest = ordinary = None
        for key in self.entries:
            if self._entry_class(key) not in borrowing:
                continue
            if bytes_full or not entries_full:
                return key
            if oldest is None:
                oldest = key
            op = key[2] if len(key)>2 and key[0] == 'operation_computation' else None
            if op in self._PACKET_OPERATIONS:
                self._count('validation_cache_packet_replacements')
                return key
            if ordinary is None and op not in self._EXPENSIVE_PATHS:
                ordinary = key
            if self._entry_class(key) == 'payload':
                break
        return ordinary or oldest or next(iter(self.entries))

    def _get(self, key):
        entry = self.entries.get(key)
        self._count("validation_cache_" + self._entry_class(key) + ("_hits" if entry is not None else "_misses"))
        if entry is not None:
            self.entries.move_to_end(key)
            return entry[0]
        return None

    def _put(self, key, value):
        size = _weight(key) + _weight(value)
        kind = self._entry_class(key)
        if key in self.entries:
            self._remove(key)
            self._count("validation_cache_" + kind + "_replacements")
        if size > self.max_bytes:
            self._count("validation_cache_" + kind + "_oversize_bypasses")
            return value
        while self.entries and (len(self.entries) >= self.max_entries or self.retained_bytes + size > self.max_bytes):
            bytes_full = self.retained_bytes + size > self.max_bytes
            entries_full = len(self.entries) >= self.max_entries
            victim = self._eviction_key(kind, size, bytes_full=bytes_full, entries_full=entries_full)
            victim_kind = self._entry_class(victim)
            _, removed = self._remove(victim)
            self._count("validation_cache_evictions")
            # Reasons are exclusive, so they add to the total eviction count.
            reason = "bytes_and_entries" if bytes_full and entries_full else "bytes" if bytes_full else "entries"
            self._count("validation_cache_evictions_" + reason)
            self._count("validation_cache_" + victim_kind + "_evictions")
            self._count("validation_cache_" + victim_kind + "_evicted_bytes", removed)
        self.entries[key] = value, size
        self.retained_bytes += size
        self._class_bytes[kind] += size
        self._class_entries[kind] += 1
        self._count("validation_cache_" + kind + "_insertions")
        self.counters["validation_cache_peak_bytes"] = max(
            self.counters.get("validation_cache_peak_bytes", 0), self.retained_bytes)
        self.counters["validation_cache_peak_entries"] = max(
            self.counters.get("validation_cache_peak_entries", 0), len(self.entries))
        return value

    @staticmethod
    def payload_key(namespace, path, item):
        return "payload", namespace, path, item["sha256"], item["size_bytes"]

    def payload(self, namespace, path, item, read, *, code="PAYLOAD_CONTENT"):
        key = self.payload_key(namespace, path, item)
        value = self._get(key)
        if value is not None:
            self._count("verified_payload_cache_hits")
            return value
        value = read(path)
        require(type(value) is bytes and len(value) == item["size_bytes"] and digest(value) == item["sha256"], code)
        self._count("verified_payload_reads")
        self._count("verified_payload_bytes", len(value))
        return self._put(key, value)

    def json(self, payload, *, portable=True):
        # Retain only a bounded proof for these exact immutable JSON bytes.
        # A C decoder creates independent mutable containers at the return
        # boundary; retaining and recursively copying a second graph is slower
        # and can evict the verified source bytes needed by sibling children.
        require(type(payload) is bytes, "VALIDATION_JSON_BYTES")
        key = "json", digest(payload), len(payload), portable
        if self._get(key) is None:
            value = parse_json_strict(payload)
            if portable:
                portable_text(value)
            self._put(key, True)
            self._count("validated_json_parses")
        else:
            # Duplicate keys, finite numbers, UTF-8/NFC and portable-text rules
            # were checked on these same bytes. No externally supplied receipt
            # can create this marker; eviction restores all strict checks.
            value = json.loads(payload)
            self._count("validated_json_cache_hits")
        return value

    def validate_json_bytes(self, payload, *, portable=True):
        """Validation-only callers need no mutable graph from an exact-byte hit."""
        require(type(payload) is bytes, "VALIDATION_JSON_BYTES")
        key = "json", digest(payload), len(payload), portable
        if self._get(key) is None:
            value = parse_json_strict(payload)
            if portable:
                portable_text(value)
            self._put(key, True)
            self._count("validated_json_parses")
        else:
            self._count("validated_json_proof_hits")

    def invariant(self, key, compute):
        """Only immutable results of source/document-only validation belong here."""
        full_key = "invariant", VALIDATOR_REVISION, key
        value = self._get(full_key)
        if value is None:
            value = compute()
            self._put(full_key, value)
            self._count("source_document_validation_computes")
        else:
            self._count("source_document_validation_hits")
        return value

    def render_observations(self, inputs, mei, compute):
        """Bind a render's common checks to actual reader values and MEI.

        Each caller has already resolved its own source, projection and
        engraving payloads. A custom reader can supply changed JSON even
        when its file descriptors are unchanged. Fingerprint its actual
        arguments separately so peak encoding space is bounded by the
        largest single graph. Non-JSON values never alias a valid hit.
        """
        if type(mei) is not bytes or not _plain_json_containers(inputs):
            return compute()

        def binding():
            # Already decoded JSON. Keep even key order for a conservative
            # identity, without producing a second normalized graph.
            return tuple((name, digest(json.dumps(value, ensure_ascii=False,
                allow_nan=False, separators=(',', ':')).encode('utf-8')))
                for name, value in inputs.items())

        signature = binding()
        key = ('render_observations', VALIDATOR_REVISION, signature, len(mei), digest(mei))
        value = self._get(key)
        if value is not None:
            self._count('render_validation_hits')
            return deepcopy(value)
        value = compute()
        require(_plain_json_containers(inputs) and binding() == signature,
            'RENDER_VALIDATION_INPUT_MUTATED')
        self._put(key, deepcopy(value))
        self._count('render_validation_computes')
        return value

    def validated_json(self, key, compute):
        """Own successful clean-observation results without exposing cached graphs."""
        full_key = "validated_json", VALIDATOR_REVISION, key
        value = self._get(full_key)
        if value is None:
            value = compute()
            # The first result may itself alias the caller's input geometry.
            self._put(full_key, deepcopy(value))
            self._count("clean_observation_validation_computes")
            return value
        self._count("clean_observation_validation_hits")
        return deepcopy(value)


class PayloadCache(MutableMapping):
    """Compatibility for internal page cache clear/verified-byte seeding."""
    def __init__(self, dataset):
        self.dataset = dataset

    def _key(self, path):
        data = self.dataset
        return data.session.payload_key(data._payload_namespace, path, data.files[path])

    def __getitem__(self, path):
        value = self.dataset.session._get(self._key(path))
        if value is None:
            raise KeyError(path)
        return value

    def __setitem__(self, path, value):
        item = self.dataset.files[path]
        require(type(value) is bytes and len(value) == item["size_bytes"] and digest(value) == item["sha256"],
            "CAPTURE_INPUT_CONTENT_CHANGED")
        self.dataset.session._put(self._key(path), value)

    def __delitem__(self, path):
        self.dataset.session._remove(self._key(path))
        self.dataset.session._count("validation_cache_payload_explicit_removals")

    def __iter__(self):
        namespace = self.dataset._payload_namespace
        return (key[2] for key in self.dataset.session.entries if key[0] == "payload" and key[1] == namespace)

    def __len__(self):
        return sum(1 for _ in self)

    def clear(self):
        self.dataset.session.clear(reason="payload_clear")


class SessionDataset:
    """A read-only scoped view sharing indexes, never cloning corpus metadata."""
    def __init__(self, dataset, session=None):
        self.dataset = dataset
        self.session = session if session is not None else ValidationSession()
        self._payload_namespace = object()
        self.remaining = None

    def __getattr__(self, key):
        return getattr(self.dataset, key)

    def payload(self, path):
        shared = getattr(self.dataset, "shared_storage", None)
        if shared is None:
            value = self.session.payload(self._payload_namespace, path, self.files[path], self.dataset._read_payload)
        else:
            item, binding = shared.resolve(path, self.files[path], self.positions, self.shard_sizes)
            value = self.session.payload(self._payload_namespace, binding, item,
                lambda _binding: self.dataset._read_payload(path))
        if self.remaining is not None:
            self.remaining.discard(path)
        return value

    def json(self, path):
        return self.session.json(self.payload(path))

    def load_sample(self, sample_id, *, requested_targets=(), decode_images=True):
        from .sample import load_sample
        with source_validation_scope(self.session):
            return load_sample(self, self.by_id[sample_id], requested_targets=requested_targets, decode_images=decode_images)

    def iter_samples(self, *, split=None, requested_targets=(), decode_images=True):
        require(split is None or split in {"train", "validation", "test"}, "SPLIT")
        for row in self.rows:
            if split is None or row["split"] == split:
                yield self.load_sample(row["sample_id"], requested_targets=requested_targets, decode_images=decode_images)

    def load_scene(self, scene_id, *, decode_images=True):
        from .scene_sample import load_scene
        return load_scene(self, self.scene_by_id[scene_id], decode_images=decode_images)

    def iter_scenes(self, *, split=None, decode_images=True):
        require(split is None or split in {"train", "validation", "test"}, "SPLIT")
        for scene in self.scenes:
            if split is None or scene["split"] == split:
                yield self.load_scene(scene["scene_id"], decode_images=decode_images)
