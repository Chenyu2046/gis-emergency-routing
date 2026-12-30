"""Inventory is optional, provenance pinned, and explicit teaching closures only."""
import hashlib
import json
import math
import shutil
from pathlib import Path
from collections import Counter
import pytest
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.ground_failure_reference import load_ground_failure_reference

BBOX=[103.58,30.96,103.70,31.05]
BUFFER=[103.565,30.95,103.715,31.06]

def test_optional_ground_failure_absence_and_untrusted_manifest(tmp_path):
    assert load_ground_failure_reference(tmp_path/'none',BBOX,BUFFER,set())==({'available':False},None)
    p=tmp_path/'invalid';p.mkdir()
    (p/'display_metadata.json').write_text(json.dumps({'risk_rule_use':True,'event_date':'2008-05-12'}), encoding='utf-8')
    with pytest.raises(ValueError,match='provenance, scope or use invalid'):
        load_ground_failure_reference(p,BBOX,BUFFER,set())

def actual(real):
    if not real.ground_failure_reference['available']:pytest.skip('optional authorized USGS inventory absent')

def test_ground_failure_pinned_integrity_negative_controls(real,tmp_path):
    actual(real)
    src=real.path.parent.parent/'private_input/ground_failure_inventory'
    dst=tmp_path/'inventory';shutil.copytree(src,dst)
    raw=dst/'source/points.geojson';original=raw.read_bytes();raw.write_bytes(original+b' ')
    with pytest.raises(ValueError,match='pinned source hash/metadata mismatch'):
        load_ground_failure_reference(dst,real.cfg['bbox'],real.cfg['buffer'],real.all_segment_ids)
    raw.write_bytes(original)
    display=dst/'display_features.geojson';original=display.read_bytes();display.write_bytes(original+b' ')
    with pytest.raises(ValueError,match='local derived SHA mismatch'):
        load_ground_failure_reference(dst,real.cfg['bbox'],real.cfg['buffer'],real.all_segment_ids)
    display.write_bytes(original)
    scenarios=dst/'scenario_segments.json';d=json.loads(scenarios.read_text(encoding='utf-8'))
    key='F1_xu_polygon_intersection';d['scenarios'][key][0]=-987
    scenarios.write_text(json.dumps(d), encoding='utf-8')
    metadata=dst/'display_metadata.json';m=json.loads(metadata.read_text(encoding='utf-8'));m['scenario_sha256']=hashlib.sha256(scenarios.read_bytes()).hexdigest();metadata.write_text(json.dumps(m), encoding='utf-8')
    with pytest.raises(ValueError,match='scenario segment identity mismatch'):
        load_ground_failure_reference(dst,real.cfg['bbox'],real.cfg['buffer'],real.all_segment_ids)

def test_real_ground_failure_reference_isolation_and_explicit_f1(real):
    actual(real)
    with TestClient(create_app(dataset=real)) as c:
        m=c.get('/api/v1/network/meta').json()['data']['ground_failure_reference']
        assert m['event_date']=='2008-05-12' and m['risk_rule_use'] is False and m['display_count']==430
        demo=real.ground_failure_payload['demo']
        req={'origin':demo['origin'],'destination':demo['destination'],'algorithm':'both'}
        before=c.post('/api/v1/route/plan',json=req).json()['data']
        a=c.get('/api/v1/network/ground-failure-reference')
        assert a.status_code==200
        payload=a.json()['data'];assert set(payload)=={'feature_collection','demo'}
        assert Counter(f['properties']['role'] for f in payload['feature_collection']['features'])=={'primary_xu':198,'secondary_li':156,'gorum_point':76}
        assert payload['demo']==demo and demo['simulation_only'] is True and len(demo['blocked_segment_ids'])==90
        after=c.post('/api/v1/route/plan',json=req).json()['data']
        assert after['summary']['edge_ids']==before['summary']['edge_ids']
        assert math.isclose(after['summary']['network_time_s'],1367.6685752495937,abs_tol=1e-8)
        f1=c.post('/api/v1/route/plan',json={**req,'blocked_segment_ids':demo['blocked_segment_ids']}).json()['data']
        assert f1['reachable'] and f1['metrics']['cost_consistent']
        assert math.isclose(f1['summary']['network_time_s'],3738.181753592891,abs_tol=1e-7)
        assert len(f1['summary']['edge_ids'])==521 and len(before['summary']['edge_ids'])==163
        assert len(f1['affected_blocked_edges'])==130 and not set(f1['affected_blocked_edges'])&set(f1['summary']['edge_ids'])
        cleared=c.post('/api/v1/route/plan',json=req).json()['data']
        assert cleared['summary']['edge_ids']==before['summary']['edge_ids']
        sr={'k':3,'service_threshold_sec':600,'include_geometries':False,'include_demands':False}
        a=c.post('/api/v1/siting/mclp',json=sr).json()['data']
        b=c.post('/api/v1/siting/mclp',json={**sr,'blocked_segment_ids':demo['blocked_segment_ids']}).json()['data']
        assert math.isclose(a['coverage_rate_pct'],7.269676972088221,abs_tol=1e-10)
        assert math.isclose(a['coverage_rate_pct'],b['coverage_rate_pct'],abs_tol=1e-10)
        assert hashlib.sha256(real.path.read_bytes()).hexdigest()=='117b132866f88d29255f7593661a05b225edae0bec975d92d55641848b6585a7'
