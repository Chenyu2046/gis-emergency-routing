from pipeline.rules import access_mode,directions,base_speed,barrier_allows
from pipeline.build_data import clip_segment

def test_mode_and_direction():
    t={'highway':'residential','oneway':'-1'}
    assert directions(t,'drive')==(-1,) and directions(t,'walk')==(1,-1)
    assert directions({'highway':'primary','junction':'roundabout'},'drive')==(1,)
    assert directions({'highway':'primary','junction':'roundabout','oneway':'no'},'drive')==(1,-1)
    assert not access_mode({'highway':'steps'},'drive')[0] and access_mode({'highway':'steps'},'walk')[0]
    assert not access_mode({'highway':'motorway'},'walk')[0]
    assert not access_mode({'highway':'residential','access':'private'},'walk')[0]
    assert access_mode({'highway':'residential','access':'private','foot':'yes'},'walk')[0]
    assert not access_mode({'highway':'construction'},'drive')[0]
    assert not barrier_allows({'barrier':'bollard'},'drive') and barrier_allows({'barrier':'bollard'},'walk')
    assert base_speed({'highway':'primary','maxspeed':'30'},'drive')==30
def test_clip():
    assert clip_segment((-1,0),(2,0),(0,-1,1,1))==(1/3,2/3)
    assert clip_segment((-1,2),(2,2),(0,-1,1,1)) is None
def test_real_counts(real):
    q=real.qa
    assert len(real.candidates)==37 and len(real.demands)==11096
    assert q['population_total']>464000 and q['population_unsnappable_cells']>0
    assert q['mode_stats']['drive']['edges']!=q['mode_stats']['walk']['edges']
    assert not q['turn_restrictions_enforced']
    for g in real.graphs.values():
        assert len(g.nodes)>1000
        for e in g.edges_by_id.values():
            assert e.u in g.nodes and e.v in g.nodes and e.length_m>0 and e.time_s>0

def test_undirected_dangling_and_crossing():
    import networkx as nx
    from shapely.geometry import LineString
    from backend.app.core.topology import topology_views,audit_intersections
    rows=[(1,10,0,1,10,2),(2,10,1,0,10,2),(3,11,1,2,10,3),(4,12,3,4,8,2)]
    d,u,q=topology_views(rows,boundary_nodes={0})
    assert isinstance(d,nx.MultiDiGraph) and isinstance(u,nx.MultiGraph) and not u.is_directed()
    assert d.number_of_edges()==4 and u.number_of_edges()==3
    assert q['degree_one_nodes']==4 and q['boundary_degree_one_nodes']==1
    assert q['dangling_physical_segments']==3 and q['weak_components']==2
    assert q['isolated_single_segment_components']==1 and nx.is_frozen(d) and nx.is_frozen(u)
    # two geometric crossings without a shared node: one tagged bridge, one unknown
    roads=[
      {'segment_id':1,'u':1,'v':2,'geometry':LineString([(0,0),(10,0)]),'tags_json':{}},
      {'segment_id':2,'u':3,'v':4,'geometry':LineString([(2,-1),(2,1)]),'tags_json':{'bridge':'yes'}},
      {'segment_id':3,'u':5,'v':6,'geometry':LineString([(8,-1),(8,1)]),'tags_json':{}}]
    a=audit_intersections(roads)
    assert a['crossing_pairs']==2 and a['grade_separation_tagged']==1 and a['unresolved_manual_review']==1

def test_real_networkx_and_dangling(real):
    import networkx as nx
    for mode,g in real.graphs.items():
        t=real.topology_summary[mode];q=real.qa['mode_stats'][mode]
        assert nx.is_frozen(g.nx_directed) and nx.is_frozen(g.nx_undirected)
        assert t['directed_edges']==q['edges'] and t['undirected_physical_segments']==q['segments']
        assert t['weak_components']==q['wcc_count'] and t['strong_components']==q['scc_count']
        assert t['degree_one_nodes']>0 and t['dangling_physical_segments']>0
        assert t['boundary_degree_one_nodes']+t['non_boundary_degree_one_nodes']==t['degree_one_nodes']

def test_utf8_model_config_with_non_utf8_default(monkeypatch):
    """Regression for the actual Windows CP1252 CI collection failure."""
    import importlib
    from pathlib import Path
    import pytest
    import pipeline.build_data as build_data
    cfg=build_data.ROOT/'config/model.json'
    # Negative control: the old default-decoding behavior fails on this real source.
    with pytest.raises(UnicodeDecodeError):cfg.read_bytes().decode('cp1252')
    original=Path.read_text
    def emulate_windows_default(self,encoding=None,errors=None):
        return original(self,encoding=encoding or 'cp1252',errors=errors)
    monkeypatch.setattr(Path,'read_text',emulate_windows_default)
    module=importlib.reload(build_data)
    assert '都江堰' in module.CFG['study_area'] and module.CFG['epsg']==32648
