from hashlib import sha256
from scripts.doctor import check_hash_manifest


def test_delivery_manifest_fail_closed(tmp_path):
    data=tmp_path/'example.txt';data.write_bytes(b'actual file')
    manifest=tmp_path/'DELIVERY_SHA256SUMS.txt';manifest.write_text(sha256(data.read_bytes()).hexdigest()+'  example.txt\n')
    assert check_hash_manifest(tmp_path)==[]
    data.write_bytes(b'changed');assert any('hash mismatch' in x for x in check_hash_manifest(tmp_path))
    manifest.write_text('0'*64+'  ../outside\n');assert any('unsafe' in x for x in check_hash_manifest(tmp_path))
