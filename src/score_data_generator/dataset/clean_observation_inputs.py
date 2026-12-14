"""One sample's detached actual JSON inputs shared by its clean observers.

The snapshot starts from the values actually returned by the reader, including
custom JSON implementations. Payload descriptors alone never qualify a value.
Every new sample read rebuilds this boundary before reusing an observer result.
"""
from dataclasses import dataclass
import json

from score_data_generator.contracts import canonical_json_bytes
from .contract import digest, require


@dataclass(frozen=True, slots=True)
class CleanObservationInputs:
    payload: bytes

    def __post_init__(self):
        require(type(self.payload) is bytes, "CLEAN_OBSERVATION_INPUT_BYTES")

    @property
    def content_sha256(self):
        return digest(self.payload)

    def values(self):
        # No caller, validator or returned result can mutate the owned snapshot.
        return json.loads(self.payload)


def sample_clean_inputs(dataset, row, render, semantic, read_json):
    """Build from actual mutable reader values once, never from a trust marker."""
    session = getattr(dataset, "session", None)
    from .music_density import requested
    if (session is None or "engraving" not in render or "page_occupancy" not in render
            or "music_density" not in render or not requested(semantic)):
        return None
    clean = dataset.by_id[row["clean_parent_id"]]
    return own_clean_inputs(session, semantic, read_json(render["engraving"]),
        read_json(clean["roles"]["visual"]), read_json(clean["roles"]["staff_truth"]))


def own_clean_inputs(session, semantic, engraving, visual, staff):
    payload = canonical_json_bytes({"semantic": semantic, "engraving": engraving,
        "visual": visual, "staff": staff})
    # The existing shared session budget accounts for the immutable bytes and
    # key. Oversized inputs keep the original observer path and all its checks.
    key = ("clean_observation_inputs", digest(payload))
    from .validation_session import _weight
    if _weight(key) + _weight(payload) > session.max_bytes:
        session._count("clean_observation_input_oversize_fallbacks")
        return None
    retained = session._get(key)
    if retained is None:
        retained = session._put(key, payload)
    session._count("clean_observation_input_snapshots")
    return CleanObservationInputs(retained)
