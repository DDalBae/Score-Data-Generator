"""Validate the actual native ancestor chain, never just a multiplied label."""
from .semantic_join import source_id


def validate_native_chain(index, element, event, groups, *, max_depth=2):
    expected = event["tuplet_group_id"]
    node = index.ancestor(element, "tuplet")
    numerator, denominator, depth = 1, 1, 0
    while expected is not None:
        depth += 1
        if depth > max_depth or expected not in groups or node is None or source_id(node) != expected:
            raise ValueError("NESTED_NATIVE_ANCESTRY")
        declared = groups[expected]
        actual = (int(node.get("data-num", "0")), int(node.get("data-numbase", "0")))
        if actual != tuple(declared["ratio"]):
            raise ValueError("NESTED_NATIVE_LOCAL_RATIO")
        numerator *= actual[0]; denominator *= actual[1]
        expected = declared["parent_tuplet_id"]
        node = index.ancestor(index.parents.get(node), "tuplet")
    if node is not None or (numerator, denominator) != tuple(event["notated_duration"]["tuplet_ratio"]):
        raise ValueError("NESTED_NATIVE_EFFECTIVE_RATIO")
