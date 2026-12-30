from hashlib import sha256
from scripts.doctor import check_hash_manifest


def test_delivery_manifest_fail_closed(tmp_path):
    data=tmp_path/'example.txt';data.write_bytes(b'actual file')
    manifest=tmp_path/'DELIVERY_SHA256SUMS.txt';manifest.write_text(sha256(data.read_bytes()).hexdigest()+'  example.txt\n', encoding='utf-8')
    assert check_hash_manifest(tmp_path)==[]
    data.write_bytes(b'changed');assert any('hash mismatch' in x for x in check_hash_manifest(tmp_path))
    manifest.write_text('0'*64+'  ../outside\n', encoding='utf-8');assert any('unsafe' in x for x in check_hash_manifest(tmp_path))


def test_launch_dependency_lock_strict_pins(tmp_path):
    import importlib.metadata
    import pytest
    from scripts.check_runtime_dependencies import parse_lock,check_lock
    p=tmp_path/'lock.txt';p.write_text('# comment\nPillow==13.0.0\nfastapi==0.141.1\n', encoding='utf-8')
    assert parse_lock(p)=={'pillow':'13.0.0','fastapi':'0.141.1'}
    assert check_lock(p,lambda n:{'pillow':'13.0.0','fastapi':'0.141.1'}[n])==[]
    assert 'requires' in check_lock(p,lambda _: '0.0')[0]
    def absent(_):raise importlib.metadata.PackageNotFoundError()
    assert len(check_lock(p,absent))==2
    p.write_text('Pillow==13.0.0\npillow==13.0.0\n', encoding='utf-8');assert pytest.raises(ValueError,parse_lock,p)
    p.write_text('Pillow>=11\n', encoding='utf-8');assert pytest.raises(ValueError,parse_lock,p)


def test_offline_wheel_manifest_fail_closed(tmp_path):
    from scripts.verify_wheel_bundle import verify
    f=tmp_path/'example-1.0-py3-none-any.whl';f.write_bytes(b'synthetic hash fixture')
    manifest=tmp_path/'WHEEL_SHA256SUMS.txt';manifest.write_text(sha256(f.read_bytes()).hexdigest()+'  '+f.name+'\n', encoding='utf-8')
    assert verify(tmp_path)==[]
    f.write_bytes(b'changed');assert any('hash mismatch' in x for x in verify(tmp_path))
    manifest.write_text('0'*64+'  ../outside.whl\n', encoding='utf-8');assert any('unsafe' in x for x in verify(tmp_path))
