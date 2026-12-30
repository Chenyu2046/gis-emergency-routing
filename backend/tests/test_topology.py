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
