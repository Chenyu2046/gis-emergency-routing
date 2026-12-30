"""Independent real-data inbound coverage and greedy oracle.

Read stored fields via SQLite (not production graph construction), build SciPy
CSR directed reverse weights from scratch, collapse parallel edges by MIN not
SUM. Only then compare against the production graph algorithms. Exact private
IDs stay in the private trace; public summary has aggregate evidence.
"""
from __future__ import annotations
from contextlib import closing
import argparse,hashlib,json,math,sqlite3,time
from pathlib import Path
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra as scipy_dijkstra
from backend.app.dataset import Dataset
from backend.app.core.graph import Scenario
from backend.app.core.mclp import coverage_map,greedy,summarize


def read_tables(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as c, c:
        edges=c.execute("SELECT edge_id,segment_id,u,v,weight_time_base_s,default_blocked FROM edges WHERE network_mode='walk' ORDER BY edge_id").fetchall()
        demands=c.execute('SELECT demand_id,population,nearest_walk_node_id,walk_access_time_s FROM demand_points ORDER BY demand_id').fetchall()
        facilities=c.execute('SELECT fac_id,walk_node_id,walk_access_time_s FROM facilities WHERE selection_eligible=1 ORDER BY fac_id').fetchall()
        assert c.execute('pragma quick_check').fetchone()[0]=='ok'
    assert len({r[0] for r in edges})==len(edges) and len({r[0] for r in demands})==len(demands) and len({r[0] for r in facilities})==len(facilities)
    return edges,demands,facilities

def matrix_from_edges(edges,blocked_segments=(),blocked_edges=(),factors=None):
    factors=factors or {};blocked_segments=set(blocked_segments);blocked_edges=set(blocked_edges)
    # Include nodes of closed routes so a wholly isolated snapped facility
    # can still cover its local colocated demand if both connectors allow it.
    nodes=sorted({v for r in edges for v in r[2:4]});ix={v:i for i,v in enumerate(nodes)}
    minweights={};parallel_edges=0;active=0
    for eid,sid,u,v,w,default in edges:
        if default or sid in blocked_segments or eid in blocked_edges:continue
        weight=w/factors.get(eid,1.);assert weight>0 and math.isfinite(weight);active+=1
        k=(ix[v],ix[u]) # directed reverse: facility -> incoming road predecessors
        if k in minweights:parallel_edges+=1;minweights[k]=min(minweights[k],weight)
        else:minweights[k]=weight
    row,col=zip(*minweights)
    mat=csr_matrix((list(minweights.values()),(row,col)),shape=(len(ix),len(ix)),dtype=np.float64)
    return mat,ix,{'nodes':len(nodes),'input_active_directed_edges':active,'unique_matrix_arcs':len(minweights),'parallel_arcs_collapsed_by_minimum':parallel_edges}

def independent_times(edges,demands,facilities,blocked_segments,blocked_edges,factors):
    matrix,ix,counts=matrix_from_edges(edges,blocked_segments,blocked_edges,factors)
    ids=[ix[n] for _,n,a in facilities if n is not None and a is not None]
    paths=scipy_dijkstra(matrix,directed=True,indices=ids,return_predecessors=False)
    out=np.full((len(facilities),len(demands)),np.inf,dtype=np.float64)
    good_idx=[i for i,(_,_,n,a) in enumerate(demands) if n is not None and a is not None]
    src=[ix[demands[i][2]] for i in good_idx];access=np.asarray([demands[i][3] for i in good_idx])
    row=0
    for i,(_,n,a) in enumerate(facilities):
        if n is not None and a is not None:out[i,good_idx]=paths[row,src]+access+a;row+=1
    return out,counts

def independent_greedy(mask,weights,facility_ids):
    # Deterministic lexicographic tie_break on numeric facility_id, but not
    # production coverage_map, greedy or adjacency.
    remain=np.ones(len(weights),dtype=bool);available=list(range(len(facility_ids)));out=[];gains=[];cum=[]
    for _ in range(len(facility_ids)):
        options=[(math.fsum(weights[mask[i]&remain]),-facility_ids[i],i) for i in available]
        gain,_,row=max(options);out.append(row);gains.append(gain);remain &= ~mask[row]
        cum.append(math.fsum(weights[~remain]));available.remove(row)
    return out,gains,cum

def check_scenario(ds,edges,demands,facilities,name,segments,edge_ids,factors,baseline_selected):
    began=time.perf_counter()
    travel,counts=independent_times(edges,demands,facilities,segments,edge_ids,factors)
    weights=np.array([d[1] for d in demands],dtype=np.float64);ids=[d[0] for d in demands];fids=[f[0] for f in facilities]
    g=ds.graphs['walk'];blocked=frozenset(r[0] for r in edges if r[1] in segments or r[0] in edge_ids);s=Scenario(blocked,factors)
    detail=[];prev=None;actual_pairs=0;oracle_order=None;rows=[]
    for limit in (300,600,900,1200,3600):
        # Unsnap candidates/demands remain infinite. The 1ns tolerance reflects
        # the production inclusive final threshold, not an approximate search.
        mask=travel<=limit+1e-9
        if prev is not None:assert np.all(~prev|mask)
        prev=mask
        cov,times=coverage_map(g,ds.demands,ds.candidates,limit,s)
        maxdiff=0.;total_covered_pairs=int(mask.sum())
        for i,fid in enumerate(fids):
            wanted={ids[j] for j in np.flatnonzero(mask[i])}
            if wanted!=cov[fid]:
                raise AssertionError((name,limit,fid,'missing',len(wanted-cov[fid]),'extra',len(cov[fid]-wanted)))
            for j in np.flatnonzero(mask[i]):
                diff=abs(float(travel[i,j])-times[fid][ids[j]])
                maxdiff=max(maxdiff,diff)
                assert diff<=1e-7
        order,gains,cums=independent_greedy(mask,weights,fids);picked=[fids[i] for i in order]
        for k in (1,3,6,37):
            production=greedy(ds.demands,cov,times,k);chosen=order[:k]
            assert production['selected']==picked[:k]
            assert math.isclose(production['covered_population'],cums[k-1],abs_tol=1e-7)
            assert math.isclose(production['total_population'],math.fsum(weights),abs_tol=1e-7)
            for n,step in enumerate(production['rounds']):
                assert step['fac_id']==picked[n] and math.isclose(step['marginal_population'],gains[n],abs_tol=1e-7)
            if k==3:
                covered=mask[chosen].any(axis=0);expected_ids={ids[j] for j in np.flatnonzero(covered)}
                assert set(production['assigned'])==expected_ids
                for j in np.flatnonzero(covered):
                    did=ids[j];best=min(float(travel[i,j]) for i in chosen)
                    t,fac=production['assigned'][did];row=fids.index(fac)
                    assert row in chosen and abs(float(travel[row,j])-best)<=1e-7 and abs(t-best)<=1e-7
                    # If travel times have a unique 1ns margin the ID must also
                    # agree; near-tied paths may differ by FP summation order.
                    unique=[i for i in chosen if abs(float(travel[i,j])-best)<=1e-9]
                    if len(unique)==1:assert fids[unique[0]]==fac
                if limit==600:
                    if baseline_selected is None:baseline_selected=picked[:3]
                    fixed_indexes=[fids.index(fid) for fid in baseline_selected];fixed_mask=mask[fixed_indexes].any(axis=0)
                    fixed=float(math.fsum(weights[fixed_mask]));p=summarize(ds.demands,cov,times,baseline_selected)
                    assert math.isclose(p['covered_population'],fixed,abs_tol=1e-7)
                    oracle_order={'fixed_coverage_pct':100*fixed/math.fsum(weights),'reselected_coverage_pct':production['coverage_rate_pct']}
        actual_pairs+=mask.size
        rows.append({'threshold_s':limit,'candidate_demand_boolean_decisions':mask.size,'covered_candidate_demand_pairs':total_covered_pairs,'covered_pair_time_max_error_s':maxdiff,'all_candidate_sets_exact':True,'all_greedy_k_checks_exact':True,'greedy_coverage_rate_pct':{str(k):100*cums[k-1]/math.fsum(weights) for k in (1,3,6,37)}})
        detail.append({'threshold_s':limit,'oracle_facility_order':picked,'marginal_population_all_rounds':gains,'cumulative_population_all_rounds':cums,'matrix_membership_sha256':hashlib.sha256(np.packbits(mask).tobytes()).hexdigest()})
    return {'scenario':name,'matrix':counts,'physical_closures':len(segments),'directed_closures':len(edge_ids),'reduced_speed_directed_edges':len(factors),'thresholds':rows,'actual_boolean_decisions':actual_pairs,'k3_10min':oracle_order,'elapsed_ms':(time.perf_counter()-began)*1000},detail,baseline_selected

def main():
    p=argparse.ArgumentParser();p.add_argument('--database',type=Path,default=Path('data/processed/emergency_data.gpkg'));p.add_argument('--scenario-results',type=Path,default=Path('experiments/outputs/scenario_results.json'));p.add_argument('--out',type=Path,default=Path('experiments/published/independent_coverage_oracle.json'));p.add_argument('--private',type=Path,default=Path('docs/private/independent_coverage_trace.json'));a=p.parse_args()
    edges,demands,facilities=read_tables(a.database);ds=Dataset(a.database);history=json.loads(a.scenario_results.read_text(encoding='utf-8'))
    assert len(edges)==40002 and len(demands)==11096 and len(facilities)==37
    B=history[1]['segment_ids'];C=history[2]['segment_ids'];added=set(C)-set(B)
    d_edges=[r for r in edges if r[1] in added and not r[-1]]
    # Counterfactual partial directed closure+non-zero speed on other physical
    # directions of actual stress-side segments. No actual hazard event.
    directed=[d_edges[0][0]];factors={r[0]:0.25 for r in d_edges[1:]}
    cases=[('A_baseline',[],[],{}),('B_closure',B,[],{}),('C_access_stress',C,[],{}),('D_partial_direction_damage',B,directed,factors)]
    summaries=[];trace=[];base=None
    for name,segments,edge_ids,f in cases:
        result,details,base=check_scenario(ds,edges,demands,facilities,name,segments,edge_ids,f,base)
        if name!='D_partial_direction_damage':
            past=next(x for x in history if x['scenario']==name)
            for k,v in result['k3_10min'].items():assert math.isclose(v,past[k],abs_tol=1e-9)
        summaries.append(result);trace.append({'scenario':name,'segments':segments,'directed_edge_ids':edge_ids,'factors':f,'thresholds':details});print(name,'PASS',result['actual_boolean_decisions'],result['k3_10min'],flush=True)
    result={'status':'PASS','database_sha256':hashlib.sha256(a.database.read_bytes()).hexdigest(),'independence':'SQLite direct fields, reversed SciPy CSR shortest paths with parallel arcs MIN; independent subset/marginal math.fsum, then compare against production graph, greedy and assigned cost. Both straight-line connector costs included.','mode':'walk','candidate_count':len(facilities),'demand_count':len(demands),'total_population':math.fsum(x[1] for x in demands),'actual_boolean_decisions':sum(r['actual_boolean_decisions'] for r in summaries),'all_threshold_scenario_candidate_sets_exact':True,'all_greedy_selected_rounds_and_population_exact':True,'scenario_results':summaries,'claim_boundary':'Internal real-data model consistency only; no field population, shelter safety, capacity or travel-time validation. D is explicitly simulated.'}
    a.out.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8');a.private.write_text(json.dumps(trace,indent=2)+'\n', encoding='utf-8');print('PASS',result['actual_boolean_decisions'],flush=True)
if __name__=='__main__':main()
