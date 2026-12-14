"""Versioned bounds for extension constraints in the planned piano allocator.

The register radius stays twelve semitones. Legal recipes have distinct pitch
classes, so its inclusive window contains at most twenty-five spelled pitches.
Only a reserved offbeat attack enumerates all three-note combinations.
"""

ALGORITHM = "planned-extension-reservations-v1"
GROUPED_ALGORITHM = "grouped-planned-extension-reservations-v1"
MAX_LEGAL_POOL = 25
MAX_ENUMERATED_CANDIDATES = 2300  # choose(25, 3), before constraint filtering
MAX_REQUIRED_DEGREES = 2
REQUIRED_DEGREES = (11, 13)
