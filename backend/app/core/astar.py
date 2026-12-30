"""A* with consistent projected lower bound and fixed speed upper bound."""
from .graph import EMPTY
from .search import path
def astar(graph,source,target,impedance='time',scenario=EMPTY):
    return path(graph,source,target,impedance,scenario,use_astar=True)
