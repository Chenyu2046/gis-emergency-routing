"""Directed inbound weighted maximum coverage; deterministic greedy, no duplicate people."""
from dataclasses import dataclass
import math
from .dijkstra import threshold_dijkstra
from .graph import EMPTY

@dataclass(frozen=True,slots=True)
class Demand:
    id:str
    population:float
    node:int|None
    access_s:float|None
    x:float=0.
    y:float=0.

@dataclass(frozen=True,slots=True)
class Candidate:
    id:int
    node:int|None
    access_s:float|None

def coverage_map(graph,demands,candidates,threshold,scenario=EMPTY):
    if threshold<=0 or not math.isfinite(threshold):raise ValueError('invalid threshold')
    # All valid snapped cells participate in coverage membership, including
    # zero-population cells; their zero weight does not change the objective.
    # All valid cells, even unsnappable ones, remain in the denominator.
    cov={};times={}
    for fac in candidates:
        c={};remaining=threshold-(fac.access_s or 0.)
        if fac.node is not None and fac.access_s is not None and remaining>=0:
            ds=threshold_dijkstra(graph,fac.node,remaining,scenario,reverse=True)
            for d in demands:
                if d.node is None or d.access_s is None or d.node not in ds:continue
                t=ds[d.node]+d.access_s+fac.access_s
                if t<=threshold+1e-9:c[d.id]=t
        cov[fac.id]=set(c);times[fac.id]=c
    return cov,times

def summarize(demands,cov,times,selected,rounds=()):
    weights={d.id:d.population for d in demands}
    total=math.fsum(weights.values())
    assigned={}
    covered=set()
    for i in selected:
        covered.update(cov[i])
        for did,t in times[i].items():
            if did not in assigned or (t,i)<assigned[did]:assigned[did]=(t,i)
    amount=math.fsum(weights[i] for i in sorted(covered))
    return {'selected':list(selected),'rounds':list(rounds),'covered_ids':covered,'assigned':assigned,'total_population':total,
            'covered_population':amount,'uncovered_population':max(0.,total-amount),
            'coverage_rate_pct':100*amount/total if total>0 else None,'unsnappable_population':math.fsum(d.population for d in demands if d.node is None)}

def greedy(demands,cov,times,k):
    if k<=0 or k>len(cov):raise ValueError('k outside candidate count')
    weights={d.id:d.population for d in demands};total=math.fsum(weights.values())
    covered=set();selected=[];rounds=[]
    for r in range(k):
        scored=[(math.fsum(weights[j] for j in sorted(cov[i]-covered)),i) for i in sorted(cov) if i not in selected]
        gain,i=max(scored,key=lambda a:(a[0],-a[1]))
        selected.append(i);covered.update(cov[i]);amount=math.fsum(weights[j] for j in sorted(covered))
        rounds.append({'round':r+1,'fac_id':i,'marginal_population':gain,'cumulative_population':amount,'coverage_rate_pct':100*amount/total if total else None})
    return summarize(demands,cov,times,selected,rounds)

def mclp(graph,demands,candidates,k,threshold,scenario=EMPTY):
    cov,times=coverage_map(graph,demands,candidates,threshold,scenario)
    return greedy(demands,cov,times,k)
