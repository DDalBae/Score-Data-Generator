"""Display-only touch references never become private metrical attacks."""
import xml.etree.ElementTree as ET
from score_data_generator.notation.harmonics import bindings


def omit_touch_references(score, payload):
    selected = bindings(score)
    if not selected:
        return payload
    from score_data_generator.dataset.harmonics import validate_mei
    validate_mei(score.as_mapping(), payload)
    root=ET.fromstring(payload);key="{http://www.w3.org/XML/1998/namespace}id"
    ids={r.control_id+"_touch" for r in selected}
    for parent in root.iter():
        for node in list(parent):
            if node.get(key) in ids:parent.remove(node)
    ET.register_namespace("","http://www.music-encoding.org/ns/mei")
    return ET.tostring(root,encoding="utf-8",xml_declaration=True)
