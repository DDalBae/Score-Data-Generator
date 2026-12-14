"""Portable normalized intent for the explicit world triangle sheet profiles."""
from __future__ import annotations
import math

SHEET_POLICY="world_triangle_sheet_v1"
SHEET_PRESETS=("thick_book_leaf","macro_crumple")
CORNER_PRESET="local_corner_curl"
CORNER_SHEET_POLICY="local_corner_sheet_v1"
CORNERS=("top_left","top_right","bottom_left","bottom_right")
_CORNER_FIELDS={"policy","width_mm","height_mm","corner","curl_width_mm","curl_extent_mm","curl_angle_degrees"}


def _corner_number(value, low, high, name):
    # Converting a huge integer can itself overflow; public policy rejection
    # must still be a ValueError rather than a Python arithmetic exception.
    if type(value) not in (int,float):
        raise ValueError("LOCAL_CORNER_PARAMETER:"+name)
    try:
        number=float(value)
    except (OverflowError,ValueError):
        raise ValueError("LOCAL_CORNER_PARAMETER:"+name) from None
    if not math.isfinite(number) or not low<=number<=high:
        raise ValueError("LOCAL_CORNER_PARAMETER:"+name)
    return 0. if number==0. else number


def _normalize_local_corner(value):
    if type(value) is not dict or set(value)!=_CORNER_FIELDS:
        raise ValueError("LOCAL_CORNER_FIELDS")
    if value["policy"]!=CORNER_SHEET_POLICY or type(value["corner"]) is not str or value["corner"] not in CORNERS:
        raise ValueError("LOCAL_CORNER_POLICY_OR_CORNER")
    width=_corner_number(value["width_mm"],210.,210.,"width_mm")
    height=_corner_number(value["height_mm"],297.,297.,"height_mm")
    return {"policy":CORNER_SHEET_POLICY,"width_mm":width,"height_mm":height,
        "corner":value["corner"],
        "curl_width_mm":_corner_number(value["curl_width_mm"],40.,70.,"curl_width_mm"),
        "curl_extent_mm":_corner_number(value["curl_extent_mm"],80.,140.,"curl_extent_mm"),
        "curl_angle_degrees":_corner_number(value["curl_angle_degrees"],0.,40.,"curl_angle_degrees")}


def normalize_sheet_policy(preset,value=None,severity="medium"):
    if preset==CORNER_PRESET:
        if severity not in ("mild","medium","challenge","strong","dramatic"):
            raise ValueError("SHEET_POLICY_PROFILE")
        return _normalize_local_corner(value)
    if preset not in SHEET_PRESETS or severity not in ("mild","medium","challenge","strong","dramatic"):
        raise ValueError("SHEET_POLICY_PROFILE")
    if value is None: value={}
    if not isinstance(value,dict): raise ValueError("SHEET_POLICY_OBJECT")
    common={"policy":SHEET_POLICY,"width_mm":210.,"height_mm":297.}
    level={"mild":.45,"medium":.65,"challenge":.8,"strong":1.,"dramatic":1.15}[severity]
    if preset=="thick_book_leaf":
        defaults={**common,"gutter_side":"left","opening_angle_degrees":180-40*level,"gutter_angle_degrees":46*level,
                  "gutter_width_mm":9.,"bulge_angle_degrees":14.*level,"free_edge_angle_degrees":16.*level,"mesh_resolution":96}
    else:
        defaults={**common,"fold_strength":level,"mesh_resolution":64}
    if set(value)-set(defaults): raise ValueError("SHEET_POLICY_UNKNOWN_FIELD")
    result={**defaults,**value}
    if result["policy"]!=SHEET_POLICY: raise ValueError("SHEET_POLICY_VERSION")
    limits={"width_mm":(50,600),"height_mm":(50,900),"opening_angle_degrees":(110,180),"gutter_angle_degrees":(0,65),
            "gutter_width_mm":(3,35),"bulge_angle_degrees":(0,24),"free_edge_angle_degrees":(0,35),"fold_strength":(0,1.25)}
    for k,(lo,hi) in limits.items():
        if k in result:
            x=result[k]
            if isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or not lo<=x<=hi:
                raise ValueError("SHEET_POLICY_PARAMETER:"+k)
            result[k]=float(x)
    if type(result["mesh_resolution"]) is not int or not 24<=result["mesh_resolution"]<=128:
        raise ValueError("SHEET_POLICY_MESH_RESOLUTION")
    if preset=="thick_book_leaf" and (result["gutter_side"] not in ("left","right") or (180-result["opening_angle_degrees"])/2+result["gutter_angle_degrees"]>79):
        raise ValueError("SHEET_BOOK_TANGENT_DOMAIN")
    return result
