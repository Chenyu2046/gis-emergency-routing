"""Explicit candidate-screening uses independently validated actual mapped footprints."""
from collections import Counter
from copy import copy
import json,math
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from backend.app.candidate_review import load_candidate_review
from backend.app.main import create_app

def test_candidate_review_optional_absence_and_bad_hash(tmp_path):
    assert load_candidate_review(tmp_path/'none',tmp_path/'none.gpkg',{},[])==({'available':False},None)
    p=tmp_path/'invalid';p.mkdir()
    (p/'candidate_review.json').write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError,match='pinned source/database hash mismatch'):
        load_candidate_review(p,tmp_path/'none',{},[])

def real_available(real):
    if not real.candidate_review['available']:pytest.skip('optional actual candidate footprint review absent')

def test_actual_candidate_review_identity_geometry_policy(real):
    real_available(real)
    meta=real.candidate_review
    assert meta['baseline_eligible_count']==37 and meta['mapped_footprint_count']==33 and meta['point_only_count']==4 and meta['source_reference_count']==44
    policies=meta['policies'];assert [x['count'] for x in policies]==[37,32,36,29]
    assert set(policies[0]['candidate_ids'])=={x.id for x in real.candidates}
    data=real.candidate_review_payload['feature_collection'];assert len(data['features'])==44
    features={x['properties']['fac_id']:x for x in data['features']}
    assert Counter(f['properties']['geometry_kind'] for f in features.values())=={'mapped_footprint':33,'point_only':11}
    assert all(f['properties']['official_status_verified'] is False and f['properties']['capacity_people'] is None and f['properties']['usable_shelter_area_m2'] is None for f in features.values())
    with TestClient(create_app(dataset=real)) as c:
        assert c.get('/api/v1/network/meta').json()['data']['candidate_review']==meta
        assert c.get('/api/v1/network/candidate-review').json()['data']['feature_collection']==json.loads(json.dumps(data))
    absent=copy(real);absent.candidate_review={'available':False};absent.candidate_review_payload=None
    with TestClient(create_app(dataset=absent)) as c:
        assert c.get('/api/v1/network/candidate-review').status_code==404
        assert c.get('/api/v1/network/meta').json()['data']['available_candidate_count']==37

def test_actual_four_policy_siting_and_comparison_fixed_denominator(real):
    real_available(real)
    trace=json.loads((real.path.parent.parent/'private_input/candidate_review/candidate_review.json').read_text(encoding='utf-8'))['scenario_results']
    expected={(x['scenario'],x['threshold_s'],x['k']):x for x in trace}
    den=real.qa['population_total']
    with TestClient(create_app(dataset=real)) as c:
        for policy in real.candidate_review['policies']:
            for threshold,k in [(600,3),(900,6)]:
                req={'candidate_ids':policy['candidate_ids'],'k':k,'service_threshold_sec':threshold,'include_geometries':False,'include_demands':False}
                r=c.post('/api/v1/siting/mclp',json=req);assert r.status_code==200,r.text
                d=r.json()['data'];x=expected[(policy['id'],threshold,k)]
                assert d['available_candidate_count']==policy['count'] and [p['fac_id'] for p in d['selected_facilities']]==x['picked_fac_ids']
                assert math.isclose(d['coverage_rate_pct'],x['coverage_rate_pct'],abs_tol=1e-10) and math.isclose(d['total_population'],den,abs_tol=1e-7)
        p=real.candidate_review['policies'][-1];req={'candidate_ids':p['candidate_ids'],'k':6,'service_threshold_sec':900,'include_geometries':False,'include_demands':False}
        cmp=c.post('/api/v1/scenario/compare',json={'siting_request':req}).json()['data']['siting']
        for k in ('baseline','fixed_after','reselected'):
            d=cmp[k];assert d['available_candidate_count']==29 and math.isclose(d['coverage_rate_pct'],expected[(p['id'],900,6)]['coverage_rate_pct'],abs_tol=1e-10) and math.isclose(d['total_population'],den,abs_tol=1e-7)
        assert c.post('/api/v1/siting/mclp',json={**req,'k':30}).status_code==400
        assert c.post('/api/v1/siting/mclp',json={**req,'candidate_ids':[p['candidate_ids'][0]]*2}).status_code==400
        assert c.post('/api/v1/siting/mclp',json={**req,'candidate_ids':[-999]}).status_code==400
