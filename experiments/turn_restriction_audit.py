"""Review actual source OSM turn relations against the routed graph.
Do not invent or silently enforce unknown restriction semantics.
"""
from __future__ import annotations
from contextlib import closing
import argparse,hashlib,json,math,sqlite3,xml.etree.ElementTree as ET
from pathlib import Path
from backend.app.dataset import Dataset
from backend.app.core.astar import astar
from backend.app.core.dijkstra import dijkstra
from experiments.benchmark_efficiency import stratify


def audit(data,osm,pair_count):
    root=ET.parse(osm);relations=[]
    for rel in root.findall('relation'):
        tags={t.attrib['k']:t.attrib['v'] for t in rel.findall('tag')}
        if tags.get('type')!='restriction':continue
        members=[{k:m.attrib[k] for k in ('type','role','ref')} for m in rel.findall('member')]
        relations.append({'id':rel.attrib.get('id'),'tags':tags,'members':members})
    result=[];transitions=set();pending=0
    with closing(sqlite3.connect(data.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:
        for rel in relations:
            def role(k):return [m for m in rel['members'] if m['role']==k]
            a,b,v=role('from'),role('to'),role('via')
            # Do not assume any general via-way/turn semantics. Only prove one
            # class of relation (same-way reciprocal no-u-turn) where it maps to
            # an immediate strictly positive cycle in the actual directed graph.
            if not(rel['tags'].get('restriction')=='no_u_turn' and len(a)==len(b)==len(v)==1 and a[0]['type']==b[0]['type']=='way' and a[0]['ref']==b[0]['ref'] and v[0]['type']=='node'):
                pending+=1;result.append({**rel,'classification':'unsupported_general_restriction'});continue
            nodes=c.execute('select node_id from nodes where osm_node_id=?',(int(v[0]['ref']),)).fetchall()
            if len(nodes)!=1:
                pending+=1;result.append({**rel,'classification':'via_node_not_unique'});continue
            n=nodes[0][0];rows=c.execute('select edge_id,segment_id,u,v,weight_time_base_s,length_m from edges where network_mode=? and osm_way_id=? and (u=? or v=?)',('drive',int(a[0]['ref']),n,n)).fetchall()
            incoming=[r for r in rows if r[3]==n];outgoing=[r for r in rows if r[2]==n];actual=[]
            for i in incoming:
                for j in outgoing:
                    # Same physical segment, reciprocal road endpoints, positive
                    # time/distance. A path containing this immediate cycle never
                    # beats deleting those two edges under this static model.
                    if i[1]==j[1] and i[2]==j[3] and min(i[4],i[5],j[4],j[5])>0:
                        transitions.add((int(i[0]),int(j[0])));actual.append({'incoming_edge':i[0],'outgoing_edge':j[0],'total_cycle_time_s':i[4]+j[4],'total_cycle_length_m':i[5]+j[5]})
            # If multiple other entering/exiting from the same way, a broader
            # relation interpretation needs explicit rule, not simple-cycle proof.
            if len(incoming)!=1 or len(outgoing)!=1 or len(actual)!=1:
                pending+=1;decision='ambiguous_or_not_mapped'
            else:decision='reciprocal_positive_cycle_proof_under_current_model'
            result.append({**rel,'classification':decision,'mapped_drive_transition_count':len(actual),'details':actual})
    ds=Dataset(data);g=ds.graphs['drive'];checked=0;reachable=0;violations=0;cycle_paths=0
    for u,v,bin_id,_ in stratify(ds,'drive',pair_count,20261230):
        for impedance in ('time','distance'):
            d=dijkstra(g,u,v,impedance);a=astar(g,u,v,impedance)
            assert d.reachable==a.reachable and (not a.reachable or math.isclose(d.cost,a.cost,rel_tol=1e-9,abs_tol=1e-6))
            for r in (d,a):
                checked+=1
                if not r.reachable:continue
                reachable+=1;ids=list(r.edge_ids);nodes=[u]+[g.edges_by_id[e].v for e in ids]
                cycle_paths+=len(nodes)!=len(set(nodes))
                violations+=sum(x in transitions for x in zip(ids,ids[1:]))
    assert cycle_paths==violations==0
    public={'status':'PASS' if pending==0 else 'PARTIAL','database_sha256':hashlib.sha256(data.read_bytes()).hexdigest(),'source_osm_restriction_relations':len(relations),'relations_mapped_to_reciprocal_positive_cycle':sum(x['classification']=='reciprocal_positive_cycle_proof_under_current_model' for x in result),'relations_requiring_manual_or_general_stateful_rule':pending,'mapped_reciprocal_drive_transition_count':len(transitions),'stratified_actual_OD_pairs':pair_count,'time_and_distance_Dijkstra_Astar_searches_checked':checked,'reachable_routes_checked':reachable,'routes_with_repeated_node':cycle_paths,'routes_using_mapped_prohibited_transition':violations,'proof':'A positive-cost route with immediate reciprocal-edge U-turn returns to the preceding node. Removing that 2-edge cycle strictly reduces both modeled impedance costs. Thus it cannot be in an optimum of the present static edge-weight model. It does not prove general legal turn-aware routing or directed per-edge isochrone statistics with stateful turn rules.'}
    return public,result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--osm',type=Path,default=Path('data/raw/roads_complete.osm'));p.add_argument('--pairs',type=int,default=120);p.add_argument('--out',type=Path,default=Path('experiments/published/turn_restriction_audit.json'));p.add_argument('--private',type=Path,default=Path('docs/private/turn_restriction_trace.json'));a=p.parse_args();r,t=audit(a.data,a.osm,a.pairs);a.out.write_text(json.dumps(r,indent=2)+'\n', encoding='utf-8');a.private.write_text(json.dumps(t,indent=2)+'\n', encoding='utf-8');print(json.dumps(r,indent=2))
