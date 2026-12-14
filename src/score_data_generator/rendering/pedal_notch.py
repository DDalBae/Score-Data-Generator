"""Bounded V notch from coincident native timestamp pedal endpoint hooks."""
import json
import math
from xml.etree import ElementTree as ET
from score_data_generator.notation.pedal_policy import previous_action

NS="{http://www.w3.org/2000/svg}"
RECEIPT="data-omr-pedal-notch"
POLICY="native-timestamp-paired-hook-notch-v1"


def _id(node):
    return node.get("data-id",node.get("id"))


def _system(node,parents):
    while node is not None and "system" not in node.get("class","").split():
        node=parents.get(node)
    return node


def notch_points(x,y,width,height,*,half_span=None):
    if not all(type(n) in (float,int) and math.isfinite(n) for n in (x,y,width,height)) or not 0<width<height:
        raise ValueError("REPEDAL_NATIVE_HOOK_DIMENSIONS")
    center,baseline=x+width/2,y+height-width/2
    half_span=height/2 if half_span is None else half_span
    if type(half_span) not in (float,int) or not math.isfinite(half_span) or not width<half_span<=height/2:
        raise ValueError("REPEDAL_NATIVE_NOTCH_SPAN")
    return [(center-half_span,baseline),(center,baseline-2*half_span),(center+half_span,baseline)]


def _bounded_half_span(values,ranges):
    x,y,width,height=values;center=x+width/2
    if (type(ranges) is not list or len(ranges)!=2 or any(type(r) is not list or len(r)!=2
        or any(type(n) not in (float,int) or not math.isfinite(n) for n in r) or r[0]>=r[1] for r in ranges)
        or not ranges[0][0]<center<=ranges[0][1] or not ranges[1][0]<=center<ranges[1][1]):
        raise ValueError("REPEDAL_NATIVE_LINE_RANGES")
    # Leave one original stroke-width of horizontal ink in each interval.
    # In particular, a short continuation at a system start must not disappear.
    return min(height/2,center-ranges[0][0]-width,ranges[1][1]-center-width)


def finalize_pedal_notches(payload,score):
    timeline=getattr(getattr(score,"musical",None),"pedal_timeline",None)
    if timeline is None or timeline.part_id not in {p.part_id for p in score.parts}:
        return payload
    root=ET.fromstring(payload);parents={c:p for p in root.iter() for c in p}
    any_changed=False
    for i,action in enumerate(timeline.actions):
        if action.action!="change":continue
        nodes=[n for n in root.iter() if _id(n)==action.control_id and "pedal" in n.get("class","").split()
            and "spanning" not in n.get("class","").split()]
        if not nodes:continue
        if len(nodes)!=1:raise ValueError("REPEDAL_CHANGE_CARRIER_CARDINALITY")
        node=nodes[0]
        if node.get(RECEIPT):raise ValueError("REPEDAL_ALREADY_FINALIZED")
        previous=previous_action(timeline,action)
        before=[n for n in root.iter() if _id(n)==previous.control_id
            and "pedal" in n.get("class","").split() and _system(n,parents) is _system(node,parents)
            and "bounding-box" not in n.get("class","").split()]
        if len(before)!=1:raise ValueError("REPEDAL_PAIRED_NATIVE_INTERVAL_MISSING")
        left=before[0]
        def rectangles(group):return [n for n in group if n.tag==NS+"rect"]
        def vertical(group):return [n for n in rectangles(group) if float(n.get("height"))>2*float(n.get("width"))]
        start=min(vertical(node),key=lambda n:float(n.get("x")))
        end=max(vertical(left),key=lambda n:float(n.get("x")))
        values=[float(start.get(k)) for k in ("x","y","width","height")]
        if values != [float(end.get(k)) for k in ("x","y","width","height")]:
            raise ValueError("REPEDAL_NATIVE_HOOKS_NOT_COINCIDENT")
        ranges=[]
        for group in (left,node):
            lines=[r for r in rectangles(group) if float(r.get("height"))==values[2]]
            ranges.append([min(float(r.get("x")) for r in lines),
                max(float(r.get("x"))+float(r.get("width")) for r in lines)])
        half_span=_bounded_half_span(values,ranges)
        points=notch_points(*values,half_span=half_span);lo,hi=points[0][0],points[-1][0]
        for group,hook,side in ((left,end,"left"),(node,start,"right")):
            group.remove(hook)
            for rectangle in rectangles(group):
                if float(rectangle.get("height")) != values[2]:continue
                x=float(rectangle.get("x"));right=x+float(rectangle.get("width"))
                start_x,end_x=(x,min(right,lo)) if side=="left" else (max(x,hi),right)
                if end_x<=start_x:group.remove(rectangle)
                elif start_x!=x or end_x!=right:
                    rectangle.set("x",format(start_x,".12g"));rectangle.set("width",format(end_x-start_x,".12g"))
        ET.SubElement(node,NS+"polyline",{"points":" ".join(f"{x:.12g},{y:.12g}" for x,y in points),
            "fill":"none","stroke":"currentColor","stroke-width":format(values[2],".12g"),
            "stroke-linejoin":"miter","data-omr-pedal-notch-shape":"true"})
        receipt={"policy_id":POLICY,"change_id":action.control_id,
            "previous_id":previous.control_id,"native_hook_xywh":values}
        if half_span<values[3]/2:receipt["native_line_ranges"]=ranges
        node.set(RECEIPT,json.dumps(receipt,sort_keys=True,separators=(",",":")))
        any_changed=True
    if not any_changed:return payload
    ET.register_namespace("","http://www.w3.org/2000/svg")
    return ET.tostring(root,encoding="utf-8",xml_declaration=True)


def validate_pedal_notches(index,score):
    timeline=getattr(getattr(score,"musical",None),"pedal_timeline",None)
    declared={} if timeline is None else {a.control_id:(a,previous_action(timeline,a).control_id)
        for i,a in enumerate(timeline.actions) if a.action=="change"}
    for node in index.elements:
        raw=node.get(RECEIPT)
        if raw is None:continue
        receipt=json.loads(raw)
        fields={"policy_id","change_id","previous_id","native_hook_xywh"}
        if (_id(node) not in declared or set(receipt) not in (fields,fields|{"native_line_ranges"})
                or receipt["policy_id"]!=POLICY or receipt["change_id"]!=_id(node)
                or receipt["previous_id"]!=declared[_id(node)][1]):
            raise ValueError("REPEDAL_NOTCH_RECEIPT_SOURCE")
        half_span=None
        if "native_line_ranges" in receipt:
            half_span=_bounded_half_span(receipt["native_hook_xywh"],receipt["native_line_ranges"])
            if half_span>=receipt["native_hook_xywh"][3]/2:raise ValueError("REPEDAL_UNNEEDED_NOTCH_BOUND")
        points=notch_points(*receipt["native_hook_xywh"],half_span=half_span)
        shapes=[n for n in node if n.get("data-omr-pedal-notch-shape")=="true"]
        if (len(shapes)!=1 or shapes[0].tag!=NS+"polyline" or shapes[0].get("points")!=" ".join(f"{x:.12g},{y:.12g}" for x,y in points)
            or shapes[0].get("stroke-width")!=format(receipt["native_hook_xywh"][2],".12g")
            or any(shapes[0].get(k)!=v for k,v in {"fill":"none","stroke":"currentColor","stroke-linejoin":"miter"}.items())):
            raise ValueError("REPEDAL_NOTCH_ACTUAL_GEOMETRY")
