"""Dijkstra entry points."""
from .graph import EMPTY
from .search import path,search
def dijkstra(graph,source,target,impedance='time',scenario=EMPTY):
    return path(graph,source,target,impedance,scenario,use_astar=False)
def threshold_dijkstra(graph,source,cutoff,scenario=EMPTY,*,reverse=False):
    return search(graph,source,None,'time',scenario,reverse=reverse,cutoff=cutoff).distances
