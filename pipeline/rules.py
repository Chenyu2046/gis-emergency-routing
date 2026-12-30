"""Transparent conservative mode policies: not a complete legal navigation engine."""
from __future__ import annotations
import re, math

DRIVE={"motorway":80,"motorway_link":50,"trunk":60,"trunk_link":40,"primary":50,"primary_link":35,"secondary":40,"secondary_link":30,"tertiary":30,"tertiary_link":25,"residential":20,"unclassified":20,"living_street":20,"service":15,"track":12}
WALK={"primary":4.5,"primary_link":4.5,"secondary":4.5,"secondary_link":4.5,"tertiary":4.5,"tertiary_link":4.5,"residential":4.5,"unclassified":4.5,"living_street":4.5,"service":4.5,"footway":4.5,"pedestrian":4.5,"cycleway":4.5,"path":3.5,"track":3.5,"steps":2.5,"trunk":4.5,"trunk_link":4.5,"road":4.5}
PERMITTED={"yes","permissive","designated","official"}
YES={"yes","true","1"}
NO={"no","false","0"}
def tag(t,k):return str(t.get(k,"")).strip().lower()
def access_mode(t,mode):
    cls=tag(t,"highway")
    if cls in {"construction","proposed","abandoned"}:return False,"nonoperational"
    classes=DRIVE if mode=="drive" else WALK
    if cls not in classes:return False,"road_class"
    keys=("motorcar","motor_vehicle","vehicle","access") if mode=="drive" else ("foot","access")
    if any(tag(t,k+":conditional") for k in keys):return False,"conditional_access"
    value=next((tag(t,k) for k in keys if tag(t,k)),"")
    if value and value not in PERMITTED:return False,"access_"+value
    if mode=="drive" and cls=="track" and value not in PERMITTED:return False,"track_without_motor_permission"
    if mode=="walk" and cls in {"trunk","trunk_link","cycleway","road"} and tag(t,"foot") not in PERMITTED:return False,"foot_permission_unknown"
    return True,"ok"

def barrier_allows(t,mode):
    b=tag(t,"barrier")
    if not b:return True
    keys=("motorcar","motor_vehicle","vehicle","access") if mode=="drive" else ("foot","access")
    v=next((tag(t,k) for k in keys if tag(t,k)),"")
    if v:return v in PERMITTED
    if mode=="drive":return b not in {"bollard","block","stile","cycle_barrier","gate","lift_gate","swing_gate","kissing_gate","chain","fence","wall"}
    return b not in {"fence","wall","gate","chain","block"}

def directions(t,mode):
    if mode=="drive":
        raw=next((tag(t,k) for k in ("oneway:motorcar","oneway:motor_vehicle","oneway:vehicle","oneway") if tag(t,k)),"")
        implicit=tag(t,"junction") in {"roundabout","circular"} or tag(t,"highway")=="motorway"
    else:
        raw=tag(t,"oneway:foot")
        implicit=False
    if raw in YES:return (1,)
    if raw=="-1":return (-1,)
    if raw in NO:return (1,-1)
    if raw:return ()  # unparsed restrictive or conditional rule
    return (1,) if implicit else (1,-1)

def base_speed(t,mode):
    speed=(DRIVE if mode=="drive" else WALK)[tag(t,"highway")]
    if mode=="drive":
        raw=tag(t,"maxspeed")
        m=re.fullmatch(r"(\d+(?:\.\d+)?)\s*(km/h|kph|mph)?",raw)
        if m:
            v=float(m[1])*(1.609344 if m[2]=="mph" else 1)
            if v>0:speed=min(speed,v)
    return speed

def slope_factor(value):
    if value is None or not math.isfinite(value):return 1.
    return max(.45,1.-.035*max(0.,value-5.))
