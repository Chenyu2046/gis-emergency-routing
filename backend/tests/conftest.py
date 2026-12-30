import math
from pathlib import Path
import pytest
from backend.app.core.graph import Edge,RoadGraph
from backend.app.core.mclp import Demand,Candidate

@pytest.fixture
def toy():
    nodes={0:(0,0),1:(100,100),2:(100,-100),3:(250,100),4:(250,-100),5:(400,50),6:(500,0)}
    rows=[(0,1,150,15),(0,2,150,20),(1,3,150,15),(1,4,260,52),(2,4,150,15),(2,1,200,25),(3,5,160,20),(4,5,220,22),(4,6,270,54),(5,6,120,12)]
    def geom(u,v,L):
        a,b=nodes[u],nodes[v];dx,dy=b[0]-a[0],b[1]-a[1];d=math.hypot(dx,dy);off=math.sqrt(max(0.,(L/2)**2-(d/2)**2));m=((a[0]+b[0])/2-dy/d*off,(a[1]+b[1])/2+dx/d*off)
        return a,m,b
    edges=[Edge(i,i,u,v,L,T,geom(u,v,L)) for i,(u,v,L,T) in enumerate(rows,1)]
    ds=[Demand(str(i),p,i,0.,*nodes[i]) for i,p in enumerate([100,80,120,60,90,150,70])]
    return RoadGraph(nodes,edges,'walk'),ds,[Candidate(i,i,0.) for i in (1,2,4)]

@pytest.fixture(scope='session')
def real():
    from backend.app.dataset import Dataset
    p=Path('data/processed/emergency_data.gpkg')
    if not p.exists():pytest.skip('private authorized data not built')
    return Dataset(p)
