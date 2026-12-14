"""Private linear metrical projection for the pinned native timing audit.

The published MEI keeps real nested containers and local printed ratios. The
pinned engine's printed nested playback is diagnostic only; every source attack
is independently timed here under one effective-ratio container per leaf.
"""
from copy import deepcopy
from xml.etree import ElementTree as ET
from score_data_generator.core.nested_tuplets import has_nested_tuplets

NS = "{http://www.music-encoding.org/ns/mei}"
ID = "{http://www.w3.org/XML/1998/namespace}id"


def metrical_tuplet_projection(mei, score):
    if not has_nested_tuplets(score):
        return mei
    score.validate()
    groups = [r for r in score.relations if hasattr(r, "parent_tuplet_id") and r.parent_tuplet_id is None]
    events = {e.event_id: e for e in score.events}
    root = ET.fromstring(mei)
    parents = {child: node for node in root.iter() for child in node}
    by_id = {node.get(ID): node for node in root.iter() if node.get(ID)}
    carriers=[]
    for group in groups:
        if hasattr(group,'logical_leaves'):
            for number in dict.fromkeys(events[i].measure_index for i in group.event_ids):
                carriers.append((f'{group.relation_id}__bar_{number:03d}',
                    tuple(i for i in group.event_ids if events[i].measure_index==number)))
        else:carriers.append((group.relation_id,group.event_ids))
    for identity,members in carriers:
        node = by_id.get(identity)
        if node is None or node.tag != NS + "tuplet":
            raise ValueError("NESTED_METRICAL_ROOT_REQUIRED")
        leaves = [child for child in node.iter() if child.tag in {NS + "note", NS + "rest"}]
        if [leaf.get(ID) for leaf in leaves] != list(members):
            raise ValueError("NESTED_METRICAL_LEAF_BINDING")
        parent = parents[node]; position = list(parent).index(node)
        replacements = []
        for leaf in leaves:
            event = events[leaf.get(ID)]; ratio = event.notated_duration.tuplet_ratio
            identity = event.event_id + "_metrical_tuplet"
            if identity in by_id:
                raise ValueError("NESTED_METRICAL_ID_COLLISION")
            wrapper = ET.Element(NS + "tuplet", {ID: identity, "num": str(ratio[0]),
                "numbase": str(ratio[1]), "num.visible": "false", "bracket.visible": "false"})
            wrapper.append(deepcopy(leaf)); replacements.append(wrapper)
        parent.remove(node)
        for offset, wrapper in enumerate(replacements):
            parent.insert(position + offset, wrapper)
    # The pinned native importer expects an unprefixed MEI default namespace.
    # SVG finalization changes ElementTree globals before this private pass.
    ET.register_namespace("", NS[1:-1])
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
