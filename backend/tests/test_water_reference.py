import hashlib,json,math
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.water_reference import load_water_reference

def test_optional_water_reference_absence_and_invalid_manifest(tmp_path):
    missing=tmp_path/'none'
    m,p=load_water_reference(missing,(103.58,30.96,103.70,31.05))
    assert m=={'available':False} and p is None
    # Explicit synthetic integrity negative control, not geographic test data.
    wrong=tmp_path/'wrong';wrong.mkdir()
    (wrong/'source_metadata.json').write_text(json.dumps({'source_tile_sha256':'0'*64,'risk_rule_use':True}), encoding='utf-8')
    with pytest.raises(ValueError,match='provenance or use mismatch'):
        load_water_reference(wrong,(103.58,30.96,103.70,31.05))

def test_real_water_reference_local_png_and_route_model_unchanged(real):
    if not real.water_reference['available']:pytest.skip('optional actual JRC input not supplied')
    m=real.water_reference
    assert m['risk_rule_use'] is False and m['native_clip_positive_pixels']==5748 and m['source_attribution']=='Source: EC JRC/Google'
    with TestClient(create_app(dataset=real)) as c:
        meta=c.get('/api/v1/network/meta').json()['data']['water_reference']
        assert meta==m
        demo=real.demo['drive'];req={'origin':demo['origin'],'destination':demo['destination'],'algorithm':'both'}
        before=c.post('/api/v1/route/plan',json=req).json()['data']
        a=c.get('/api/v1/network/water-reference');b=c.get('/api/v1/network/water-reference?v='+m['png_sha256'])
        assert a.status_code==b.status_code==200 and a.headers['content-type']=='image/png'
        assert a.content==b.content and hashlib.sha256(a.content).hexdigest()==m['png_sha256']
        after=c.post('/api/v1/route/plan',json=req).json()['data']
        assert after['summary']['edge_ids']==before['summary']['edge_ids'] and math.isclose(after['summary']['network_time_s'],demo['baseline_time_s'],abs_tol=1e-7)
        assert hashlib.sha256(real.path.read_bytes()).hexdigest()=='117b132866f88d29255f7593661a05b225edae0bec975d92d55641848b6585a7'
