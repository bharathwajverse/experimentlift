"""Archive identity and metadata contracts independent from provider/database paths."""

import importlib.util
import json
from pathlib import Path
import tomllib
import zipfile
import subprocess
import sys

from experimentlift.deployment import VERSION

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))


def test_versions_agree():
    assert tomllib.loads((ROOT / 'pyproject.toml').read_text())['project']['version'] == VERSION
    package = json.loads((ROOT / 'web/package.json').read_text())
    lock = json.loads((ROOT / 'web/package-lock.json').read_text())
    assert package['version'] == lock['version'] == lock['packages']['']['version'] == VERSION


def test_archive_is_byte_stable_and_has_fixed_safe_paths(tmp_path):
    spec = importlib.util.spec_from_file_location('packaging_script', ROOT / 'scripts/package_release.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'metadata.json').write_text('{"synthetic":true}')
    first, second = tmp_path / 'first.zip', tmp_path / 'second.zip'
    module.archive_tree(source, first)
    module.archive_tree(source, second)
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as archive:
        assert archive.namelist() == ['metadata.json']
        assert archive.getinfo('metadata.json').date_time == (1980, 1, 1, 0, 0, 0)


def test_source_inputs_reject_private_material(tmp_path):
    spec = importlib.util.spec_from_file_location('packaging_script', ROOT / 'scripts/package_release.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    subprocess.run(['git', 'init', str(tmp_path)], check=True, capture_output=True)
    target = tmp_path / 'deploy'
    target.mkdir()
    (target / 'unsafe.txt').write_text('-----BEGIN ' + 'PRIVATE KEY-----')
    import pytest
    with pytest.raises(ValueError, match='Credential-like'):
        module.source_files(tmp_path)
    (target / 'unsafe.txt').unlink()
    (target / '.env.local').write_text('SECRET=private')
    with pytest.raises(ValueError, match='Environment secrets'):
        module.source_files(tmp_path)


def test_verifier_rejects_corrupted_asset(tmp_path):
    import hashlib
    import pytest
    from verify_release import verify
    asset = tmp_path / 'fixture.txt'
    asset.write_text('synthetic')
    digest = hashlib.sha256(asset.read_bytes()).hexdigest()
    manifest = {'version': VERSION, 'sha': 'a' * 40, 'dirty': False,
                'artifacts': [{'file': asset.name, 'sha256': digest}]}
    metadata = tmp_path / 'release-manifest.json'
    metadata.write_text(json.dumps(manifest))
    (tmp_path / 'SHA256SUMS').write_text(f'{digest}  fixture.txt\n' +
        hashlib.sha256(metadata.read_bytes()).hexdigest() + '  release-manifest.json\n')
    verify(tmp_path, 'a' * 40, True)
    asset.write_text('tampered')
    with pytest.raises(ValueError, match='checksum mismatch'):
        verify(tmp_path, 'a' * 40, True)
