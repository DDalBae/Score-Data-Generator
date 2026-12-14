"""Exact visibility intervals of stored piecewise-linear amodal geometry.

This reports boundary/curve length, never filled glyph-ink area. Triangle
boundaries and reciprocal-depth crossings partition every segment. Original
geometry and semantic owners remain unchanged; only affected paths are stored.
"""
import math


def _weights(mapping,tid,point):
    a,b,c,d,e,f=mapping.triangle_inverse_coefficients[tid]
    x,y=point
    first=c*(x-a)+d*(y-b);second=e*(x-a)+f*(y-b)
    return 1-first-second,first,second


def visible_intervals(a,b,query,owner):
    """Visible parameter intervals on the exact supplied scene-pixel segment."""
    rows=[];cuts={0.,1.}
    bounds=min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1])
    for sid,mapping in query.surfaces:
        for tid in mapping.projected_tile_candidates(*bounds):
            wa,wb=_weights(mapping,tid,a),_weights(mapping,tid,b)
            lo,hi=0.,1.
            for first,last in zip(wa,wb):
                slope=last-first
                if slope==0:
                    if first < -2e-12: hi=-1.;break
                elif slope>0: lo=max(lo,(-2e-12-first)/slope)
                else: hi=min(hi,(-2e-12-first)/slope)
            if hi<=lo: continue
            depths=[mapping.vertex_depths[i] for i in mapping.surface.triangle_indices[tid]]
            start=sum(w/z for w,z in zip(wa,depths))
            end=sum(w/z for w,z in zip(wb,depths))
            rows.append((sid,tid,lo,hi,start,end-start))
            cuts.update((lo,hi))
    own=[r for r in rows if r[0]==owner]
    for first in own:
        for second in rows:
            if second[0]==owner: continue
            slope=first[5]-second[5]
            if slope:
                t=(second[4]-first[4])/slope
                if max(first[2],second[2])<t<min(first[3],second[3]):cuts.add(t)
    selected=[]
    order=sorted(cuts)
    for lo,hi in zip(order,order[1:]):
        mid=(lo+hi)/2
        active=[r for r in rows if r[2]<=mid<=r[3]]
        if active and min(active,key=lambda r:(-(r[4]+r[5]*mid),r[0],r[1]))[0]==owner:
            if selected and abs(selected[-1][1]-lo)<1e-12:selected[-1]=(selected[-1][0],hi)
            else:selected.append((lo,hi))
    return selected


def geometric_visibility(truth,query,owner):
    """Complete sparse annotation of every typed geometry under page truth.

    Unlisted geometry is fully visible. For conservative envelopes the number
    is explicitly boundary visibility; exact filled-glyph visibility remains
    NOT_COMPUTED even when the envelope is completely covered.
    """
    exceptions=[];geometry_count=0
    def visit(value,path):
        nonlocal geometry_count
        if isinstance(value,dict):
            if "kind" in value and value.get("frame")=="DEGRADED_PX" and value["kind"]!="NOT_COMPUTED":
                contours=value.get("contours") or ([value["points"]] if value.get("points") else
                    ([[value["point"]]] if value.get("point") is not None else []))
                if not contours:return
                geometry_count+=1
                total=visible=0.;fragments=[]
                point_visible=[]
                for contour in contours:
                    if len(contour)==1:
                        point=contour[0]
                        hits=[(mapping.inverse_details(*point)[2],sid) for sid,mapping in query.surfaces]
                        chosen=min(hits)
                        point_visible.append(math.isfinite(chosen[0]) and chosen[1]==owner)
                    for a,b in zip(contour,contour[1:]):
                        length=math.dist(a,b)
                        if not length:continue
                        total+=length
                        intervals=visible_intervals(a,b,query,owner)
                        for lo,hi in intervals:
                            visible+=length*(hi-lo)
                            start=[a[k]+(b[k]-a[k])*lo for k in (0,1)]
                            end=[a[k]+(b[k]-a[k])*hi for k in (0,1)]
                            if fragments and math.dist(fragments[-1][-1],start)<=1e-9:fragments[-1].append(end)
                            else:fragments.append([start,end])
                fraction=visible/total if total else (sum(point_visible)/len(point_visible) if point_visible else 1.)
                if fraction<1-1e-10:
                    exceptions.append({"geometry_path":path,"state":"OCCLUDED" if fraction<=1e-10 else "PARTIAL",
                        "visible_boundary_or_curve_fraction":fraction,"visible_fragments":fragments,
                        "scope":"geometric_boundary_or_curve_not_filled_glyph_ink"})
                return
            for key,item in value.items():
                if key=="ordered_line_curves_px":
                    for index,curve in enumerate(item):
                        visit({"kind":"polyline","frame":"DEGRADED_PX","points":curve},[*path,key,index])
                elif key!="geometric_visibility":visit(item,[*path,key])
        elif isinstance(value,(list,tuple)):
            for index,item in enumerate(value):visit(item,[*path,index])
    for name in ("staff_truth","visual_truth","document_fragments"):
        visit(truth[name],[name])
    return {"policy":"exact_projected_triangle_depth_boundary_fragments_v1","surface_id":owner,
        "default_geometry_state":"VISIBLE","checked_geometry_count":geometry_count,"exceptions":exceptions,
        "amodal_graph":"UNCHANGED","visible_glyph_ink":"NOT_COMPUTED"}
