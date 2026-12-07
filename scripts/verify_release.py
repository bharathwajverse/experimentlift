"""Verify downloaded or locally built assets before installation."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile


def verify(directory: Path, expected_sha: str | None = None, require_clean=False):
    manifest = json.loads((directory / "release-manifest.json").read_text())
    if expected_sha and manifest["sha"] != expected_sha:
        raise ValueError("Release commit mismatch")
    if require_clean and manifest["dirty"]:
        raise ValueError("Release inputs were not clean")
    expected = {record["file"]: record["sha256"] for record in manifest["artifacts"]}
    expected["release-manifest.json"] = hashlib.sha256((directory / "release-manifest.json").read_bytes()).hexdigest()
    sidecar = {}
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        if Path(name).name != name or name in sidecar:
            raise ValueError("Unsafe/duplicate checksum member")
        sidecar[name] = digest
    if sidecar != expected:
        raise ValueError("Checksum manifest differs")
    for name, digest in expected.items():
        path = directory / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Asset checksum mismatch")
        if path.suffix in {".zip", ".whl"}:
            with zipfile.ZipFile(path) as archive:
                if archive.testzip() is not None or any(
                    item.startswith("/") or ".." in Path(item).parts for item in archive.namelist()
                ):
                    raise ValueError("Unsafe or damaged archive")
                metadata_path = None
                if name.endswith('.whl'):
                    metadata_path = 'experimentlift/_build.json'
                elif name.startswith('experimentlift-source-'):
                    metadata_path = 'src/experimentlift/_build.json'
                elif name.startswith('experimentlift-web-'):
                    metadata_path = 'build-metadata.json'
                if metadata_path:
                    embedded = json.loads(archive.read(metadata_path))
                    if any(embedded[key] != manifest[key] for key in ('version', 'sha', 'dirty')):
                        raise ValueError('Embedded build identity differs from release manifest')
                if name.startswith('experimentlift-runtime-'):
                    runtime = json.loads(archive.read('runtime-dependencies.json'))
                    for record in runtime['wheels']:
                        if hashlib.sha256(archive.read(record['file'])).hexdigest() != record['sha256']:
                            raise ValueError('Runtime wheel hash mismatch')
                        if record['name'].lower() == 'experimentlift' and expected.get(record['file']) != record['sha256']:
                            raise ValueError('Runtime application wheel differs from release wheel')
    print(f"Verified {len(manifest['artifacts'])} assets for {manifest['version']} at {manifest['sha']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--sha")
    parser.add_argument("--require-clean", action="store_true")
    args = parser.parse_args()
    verify(args.directory, args.sha, args.require_clean)
