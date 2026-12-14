"""Exact source-owned grace removal for private metrical MIDI input only."""
from xml.etree import ElementTree as ET
from xml.parsers import expat

_ID="{http://www.w3.org/XML/1998/namespace}id"


def omit_private_grace_groups(payload,groups):
    """Delete only verified graceGrp byte spans; every other byte is retained.

    The typed score keeps its original grace ownership and policy assertions.
    This private input is never printed or published as a clean score.
    """
    expected={group.group_id:group for group in groups}
    if len(expected)!=len(groups):raise ValueError("PRIVATE_GRACE_SOURCE_IDS")
    spans=[];opened=[]
    parser=expat.ParserCreate(namespace_separator=" ")
    def start(name,attrs):
        if name.rsplit(" ",1)[-1]=="graceGrp":
            if opened:raise ValueError("PRIVATE_GRACE_NESTING")
            opened.append(parser.CurrentByteIndex)
    def end(name):
        if name.rsplit(" ",1)[-1]=="graceGrp":
            if not opened:raise ValueError("PRIVATE_GRACE_XML_BOUNDARY")
            stop=payload.find(b">",parser.CurrentByteIndex)
            if stop<0:raise ValueError("PRIVATE_GRACE_XML_BOUNDARY")
            spans.append((opened.pop(),stop+1))
    parser.StartElementHandler=start;parser.EndElementHandler=end
    parser.Parse(payload,True)
    observed=set()
    for first,last in spans:
        group=ET.fromstring(payload[first:last])
        identity=group.get(_ID)
        if identity not in expected or identity in observed:raise ValueError("PRIVATE_GRACE_XML_SOURCE_IDS")
        source=expected[identity]
        if (group.tag!="graceGrp" or group.get("attach")!="post"
            or group.get("grace")!=("unacc" if source.slashed else "acc")
            or any(note.tag!="note" or list(note) for note in group)
            or [note.get(_ID) for note in group]!=[note.note_id for note in source.notes]):
            raise ValueError("PRIVATE_GRACE_XML_NOTE_MEMBERSHIP")
        observed.add(identity)
    if observed!=set(expected):raise ValueError("PRIVATE_GRACE_XML_SOURCE_IDS")
    chunks=[];cursor=0
    for first,last in spans:
        chunks.append(payload[cursor:first]);cursor=last
    chunks.append(payload[cursor:])
    result=b"".join(chunks)
    # Parsing confirms the deletion did not disturb an enclosing metrical node.
    ET.fromstring(result)
    return result
