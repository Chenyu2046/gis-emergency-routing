"""Standard-library archive prep tests; synthetic fixtures, no Windows execution."""
import hashlib,zipfile
from pathlib import Path
import pytest
from scripts.prepare_wheel_archive import prepare,parse_manifest,MANIFEST,EXPECTED_SHA256

def fixture(tmp_path,*,extra=None,lock_bytes=b'fake==1\n',archive_lock=None,corrupt=False):
    wheel='fake-1-py3-none-any.whl';content=b'unit-test-synthetic-wheel-bytes';digest=hashlib.sha256(content).hexdigest()
    lock=tmp_path/'lock.txt';lock.write_bytes(lock_bytes);archive=tmp_path/'tiny-fixture.zip'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('wheels/'+MANIFEST,f'{digest}  {wheel}\n');z.writestr('wheels/'+wheel,content+b'modified' if corrupt else content)
        z.writestr('requirements-runtime-lock.txt',archive_lock if archive_lock is not None else lock_bytes)
        z.writestr('WHEEL_VERIFICATION.json','{}');z.writestr('README_离线安装.md','synthetic fixture')
        if extra is not None:z.writestr(extra,b'unsafe')
    return archive,lock,hashlib.sha256(archive.read_bytes()).hexdigest(),wheel

def call(archive,dest,lock,sha):
    return prepare(archive,dest,lock,expected_sha=sha,expected_count=1)

def test_archive_synthetic_success_reuse_and_bad_existing(tmp_path):
    a,l,h,w=fixture(tmp_path);d=tmp_path/'中文 空格'/'wheels'
    r=call(a,d,l,h);assert r['status']=='PASS' and not r['reused_existing'] and r['wheel_count']==1
    assert call(a,d,l,h)['reused_existing']
    (d/w).write_bytes(b'tampered')
    with pytest.raises(ValueError,match='existing wheel mismatch'):call(a,d,l,h)
    assert (d/w).read_bytes()==b'tampered'  # No destructive overwrite.

def test_archive_rejects_unpinned_zip_and_wrong_lock(tmp_path):
    a,l,h,w=fixture(tmp_path,archive_lock=b'different==1\n');d=tmp_path/'wheels'
    with pytest.raises(ValueError,match='archive SHA256 mismatch'):prepare(a,d,l)
    with pytest.raises(ValueError,match='runtime lock mismatch'):call(a,d,l,h)
    assert not d.exists()

def test_archive_traversal_and_extra_member_rejected(tmp_path):
    a,l,h,w=fixture(tmp_path,extra='../outside.whl');d=tmp_path/'wheels'
    with pytest.raises(ValueError,match='unlisted or missing'):call(a,d,l,h)
    assert not d.exists() and not (tmp_path/'outside.whl').exists()

def test_archive_wheel_hash_negative_no_partial_publish(tmp_path):
    a,l,h,w=fixture(tmp_path,corrupt=True);d=tmp_path/'wheels'
    with pytest.raises(ValueError,match='wheel hash mismatch'):call(a,d,l,h)
    assert not d.exists() and not list(tmp_path.glob('.gis-wheels-*'))

def test_manifest_case_collision_and_windows_batch_static_contract():
    h='0'*64
    with pytest.raises(ValueError,match='case-colliding'):parse_manifest(f'{h}  A.whl\n{h}  a.whl\n'.encode(),2)
    b=Path('start_demo.bat').read_bytes();assert b.count(b'\r\n')==b.count(b'\n')
    assert all(c>=32 or c in (9,10,13) for c in b)
    for key in (b':fallbackpython',b':install_deps',b':localwheels',b'scripts\\prepare_wheel_archive.py',b'scripts\\verify_wheel_bundle.py',b'--no-index --find-links=wheels',b'PROJ_NETWORK=OFF'):
        assert key in b
    s=Path('start_demo.sh').read_text(encoding='utf-8');assert 'export PROJ_NETWORK=OFF' in s
