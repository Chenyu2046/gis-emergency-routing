from typing import Literal
from pydantic import BaseModel,Field,ConfigDict,model_validator
class Model(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
class Coordinate(Model):
    lon:float=Field(ge=-180,le=180)
    lat:float=Field(ge=-90,le=90)
class ScenarioFields(Model):
    blocked_segment_ids:list[int]=Field(default_factory=list,max_length=2000)
    blocked_edge_ids:list[int]=Field(default_factory=list,max_length=4000)
    damage_factors:dict[int,float]=Field(default_factory=dict,max_length=4000)
    damage_segment_factors:dict[int,float]=Field(default_factory=dict,max_length=2000)
    avoid_polygons:list[dict]=Field(default_factory=list,max_length=20)
class RouteRequest(ScenarioFields):
    origin:Coordinate
    destination:Coordinate
    network_mode:Literal['drive','walk']='drive'
    algorithm:Literal['dijkstra','astar','both']='both'
    impedance:Literal['time','distance']='time'
class ServiceRequest(ScenarioFields):
    center:Coordinate|None=None
    facility_id:int|None=None
    network_mode:Literal['drive','walk']='walk'
    thresholds_sec:list[float]=Field(default_factory=lambda:[300.,600.,900.],min_length=1,max_length=6)
    direction:Literal['inbound','outbound']='inbound'
    include_reachable_edges:bool=True
    @model_validator(mode='after')
    def choice(self):
        if (self.center is None)==(self.facility_id is None):raise ValueError('provide exactly one center or facility_id')
        return self
class SitingRequest(ScenarioFields):
    k:int=Field(gt=0,le=37)
    service_threshold_sec:float=Field(gt=0,le=3600)
    network_mode:Literal['walk']='walk'
    candidate_type:Literal['shelter_candidate']='shelter_candidate'
    candidate_ids:list[int]|None=Field(default=None,max_length=37)
    include_geometries:bool=True
    include_demands:bool=True
class CompareRequest(ScenarioFields):
    route_request:RouteRequest|None=None
    siting_request:SitingRequest|None=None
    @model_validator(mode='after')
    def choice(self):
        if self.route_request is None and self.siting_request is None:raise ValueError('at least one comparison task required')
        for r in (self.route_request,self.siting_request):
            if r and (r.blocked_segment_ids or r.blocked_edge_ids or r.damage_factors or r.damage_segment_factors or r.avoid_polygons):raise ValueError('comparison scenario belongs in outer request only')
        return self
