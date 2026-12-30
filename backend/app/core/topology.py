"""NetworkX physical topology and directional audit; routing algorithms remain self-implemented.

Do not equate weak physical connectivity with legal directed reachability.
A degree-1 OSM node can be a valid cul-de-sac, clipped boundary or mode-filtered
endpoint. Diagnose and retain it instead of silently deleting valid roads.
"""
from __future__ import annotations
import json
import networkx as nx
from shapely.strtree import STRtree

def topology_views(edges, *, boundary_nodes=()):
    """edges: iterable of (edge_id, segment_id, u, v, length_m, base_time_s)."""
    directed=nx.MultiDiGraph()
    physical=nx.MultiGraph()
    segments={}
    for eid,sid,u,v,length,time in edges:
        if u==v:raise ValueError("topology self-loop must be handled during source cleaning")
        if directed.has_edge(u,v,key=eid):raise ValueError("duplicate directed edge")
        directed.add_edge(u,v,key=eid,segment_id=sid,length_m=length,time_s=time)
        endpoints=tuple(sorted((u,v)))
        if sid in segments:
            if segments[sid]!=endpoints:raise ValueError("inconsistent physical segment endpoints")
        else:
            segments[sid]=endpoints
            physical.add_edge(u,v,key=sid,length_m=length)
    leaves={n for n,degree in physical.degree if degree==1}
    dead_segments={sid for a,b,sid in physical.edges(keys=True) if a in leaves or b in leaves}
    isolated_segments=sum(a in leaves and b in leaves for a,b in segments.values())
    wcc=[len(c) for c in nx.connected_components(physical)]
    scc=[len(c) for c in nx.strongly_connected_components(directed)]
    boundary=set(boundary_nodes)&leaves
    summary={
      "directed_nodes":directed.number_of_nodes(),"directed_edges":directed.number_of_edges(),
      "undirected_nodes":physical.number_of_nodes(),"undirected_physical_segments":physical.number_of_edges(),
      "weak_components":len(wcc),"largest_weak_component":max(wcc,default=0),
      "strong_components":len(scc),"largest_strong_component":max(scc,default=0),
      "degree_one_nodes":len(leaves),"boundary_degree_one_nodes":len(boundary),
      "non_boundary_degree_one_nodes":len(leaves-boundary),
      "dangling_physical_segments":len(dead_segments),"isolated_single_segment_components":isolated_segments,
      "dangling_policy":"preserve valid OSM cul-de-sacs, boundary endpoints and mode-filtered ends; reject invalid/zero-length input; no fabricated joins",
      "undirected_purpose":"physical connectivity and topology QA only; route searches use the directed legal network"
    }
    return nx.freeze(directed),nx.freeze(physical),summary

def audit_intersections(rows):
    """Inspect one geometry per physical segment. No automatic cross-level joins.

    Rows give segment_id, u, v, geometry, tags_json. Audit geometric intersections
    with no topological endpoint in common. Source bridge/tunnel/layer tags are
    separation proxies only; unknown-level cases need source/field confirmation.
    """
    unique={}
    for row in rows:
        unique.setdefault(int(row["segment_id"]),row)
    values=list(unique.values())
    geoms=[r["geometry"] for r in values]
    if not geoms:
        return {"physical_segments_audited":0,"unconnected_geometric_pairs":0,
                "grade_separation_tagged":0,"unresolved_manual_review":0,
                "crossing_pairs":0,"touching_pairs":0,"overlapping_other_pairs":0}
    idx=STRtree(geoms)
    pairs=idx.query(geoms,predicate="intersects")
    counts={"physical_segments_audited":len(values),"unconnected_geometric_pairs":0,
            "grade_separation_tagged":0,"unresolved_manual_review":0,
            "crossing_pairs":0,"touching_pairs":0,"overlapping_other_pairs":0}
    tags=[json.loads(r["tags_json"]) if isinstance(r["tags_json"],str) else r["tags_json"] for r in values]
    def special(t):return any(str(t.get(k,"")).lower() not in ("","no","false","0") for k in ("bridge","tunnel"))
    def layer(t):return str(t.get("layer","0"))
    for i,j in zip(*pairs):
        i,j=int(i),int(j)
        if i>=j:continue
        a,b=values[i],values[j]
        if {a["u"],a["v"]}&{b["u"],b["v"]}:continue
        counts["unconnected_geometric_pairs"]+=1
        if geoms[i].crosses(geoms[j]):counts["crossing_pairs"]+=1
        elif geoms[i].touches(geoms[j]):counts["touching_pairs"]+=1
        else:counts["overlapping_other_pairs"]+=1
        if special(tags[i]) or special(tags[j]) or layer(tags[i])!=layer(tags[j]):
            counts["grade_separation_tagged"]+=1
        else:
            counts["unresolved_manual_review"]+=1
    assert counts["unconnected_geometric_pairs"]==counts["grade_separation_tagged"]+counts["unresolved_manual_review"]
    return counts
