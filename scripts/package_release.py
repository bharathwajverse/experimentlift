"""Build allowlisted release inputs; archives are byte-stable for identical inputs.

Dependency resolution is not hash-locked (KI-020); this is not a claim that two
online wheel/container builds resolve identical transitive dependencies.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from runtime_dependencies import manifest as runtime_manifest

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = {"README.md", "CONTRIBUTING.md", "AGENTS.md", "pyproject.toml", "alembic.ini",
              ".gitignore", ".dockerignore", ".env.example", "LICENSE"}
DIRECTORIES = {"src", "tests", "docs", "web", "migrations", "scripts", "deploy", ".github"}


def run(*args, cwd=ROOT, env=None):
    subprocess.run(args, cwd=cwd, env=env, check=True)


def source_files(root=ROOT):
    result = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root)
    names = sorted(set(result.decode().rstrip("\0").split("\0")))
    allowed = []
    for name in names:
        path = Path(name)
        if name not in ROOT_FILES and path.parts[0] not in DIRECTORIES:
            continue
        if any(part in {"node_modules", ".next", "__pycache__", ".git"} for part in path.parts):
            raise ValueError("Generated/private directory in release input")
        if path.name.startswith(".env") and path.name != ".env.example":
            raise ValueError("Environment secrets cannot be packaged")
        if path.suffix in {".pem", ".key", ".db", ".log", ".pyc"} or (root / path).is_symlink():
            raise ValueError("Private or linked file in release input")
        if (root / path).is_file():
            content = (root / path).read_bytes()
            if re.search(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|\b(?:gsk_|sk-proj-)[A-Za-z0-9_-]{24,}", content):
                raise ValueError("Credential-like content in release input")
            allowed.append(name)
    return allowed


def archive_tree(root, destination):
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                info = zipfile.ZipInfo(path.relative_to(root).as_posix(), (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, path.read_bytes())
    with zipfile.ZipFile(destination) as archive:
        if archive.testzip() is not None:
            raise ValueError("Archive integrity failure")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-only", action="store_true")
    parser.add_argument("--runtime-wheelhouse", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    import tomllib
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Full release Git SHA required")
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
    metadata = {"version": version, "sha": sha, "dirty": dirty, "data_source": "SYNTHETIC_DEMO_ONLY"}
    args.out.mkdir(parents=True, exist_ok=True)
    artifacts = []
    with tempfile.TemporaryDirectory() as temporary:
        stage = Path(temporary) / "source"
        for name in source_files():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        (stage / "src/experimentlift/_build.json").write_text(json.dumps(metadata, sort_keys=True) + "\n")
        (stage / "build-metadata.json").write_text(json.dumps(metadata, sort_keys=True) + "\n")
        source = args.out / f"experimentlift-source-v{version}.zip"
        archive_tree(stage, source)
        artifacts.append(source)
        if not args.source_only:
            build_env = {**os.environ, "SOURCE_DATE_EPOCH": "315532800"}
            run(sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--wheel-dir", str(args.out.resolve()), str(stage), env=build_env)
            artifacts.extend(args.out.glob(f"experimentlift-{version}-*.whl"))
            if args.runtime_wheelhouse:
                import platform
                if sys.version_info[:2] != (3, 12) or platform.system() != "Linux" or platform.machine() != "x86_64":
                    raise ValueError("Official offline runtime closure requires Linux x86_64/Python 3.12")
                wheelhouse = args.out / "runtime-wheelhouse"
                wheels = list(args.out.glob(f"experimentlift-{version}-*.whl"))
                if len(wheels) != 1:
                    raise ValueError("Exactly one application wheel is required")
                if wheelhouse.exists():
                    retained = json.loads((wheelhouse / "runtime-dependencies.json").read_text())
                    if not all(hashlib.sha256((wheelhouse / record["file"]).read_bytes()).hexdigest() == record["sha256"]
                               for record in retained["wheels"]):
                        raise ValueError("Retained runtime closure changed")
                    if (wheelhouse / wheels[0].name).read_bytes() != wheels[0].read_bytes():
                        raise ValueError("Application wheel differs from retained runtime closure; use a clean output directory")
                else:
                    wheelhouse.mkdir()
                    # Resolve in the exact Debian/Python base, not the Ubuntu
                    # runner whose newer glibc may select incompatible wheels.
                    run("docker", "run", "--rm", "--volume", f"{args.out.resolve()}:/artifacts",
                        "python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64",
                        "python", "-m", "pip", "download", "--only-binary=:all:", "--dest", "/artifacts/runtime-wheelhouse",
                        "pip==26.3", "setuptools==84.2.1", f"/artifacts/{wheels[0].name}")
                    runtime_manifest(wheelhouse)
                runtime_zip = args.out / f"experimentlift-runtime-linux-py312-v{version}.zip"
                archive_tree(wheelhouse, runtime_zip)
                artifacts.append(runtime_zip)
            web = Path(temporary) / "web"
            standalone = ROOT / "web/.next/standalone"
            if not (standalone / "server.js").is_file():
                raise ValueError("Build the standalone web app before packaging")
            shutil.copytree(standalone, web)
            shutil.copytree(ROOT / "web/.next/static", web / ".next/static", dirs_exist_ok=True)
            if (ROOT / "web/public").is_dir():
                shutil.copytree(ROOT / "web/public", web / "public", dirs_exist_ok=True)
            (web / "build-metadata.json").write_text(json.dumps(metadata, sort_keys=True) + "\n")
            shutil.copyfile(ROOT / "deploy/start-web.mjs", web / "start-web.mjs")
            output = args.out / f"experimentlift-web-v{version}.zip"
            archive_tree(web, output)
            artifacts.append(output)
    records = []
    for artifact in sorted(set(artifacts)):
        records.append({"file": artifact.name, "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                        "bytes": artifact.stat().st_size})
    manifest = args.out / "release-manifest.json"
    manifest.write_text(json.dumps({**metadata, "artifacts": records}, indent=2) + "\n")
    checksums = [f"{record['sha256']}  {record['file']}" for record in records]
    checksums.append(f"{hashlib.sha256(manifest.read_bytes()).hexdigest()}  {manifest.name}")
    (args.out / "SHA256SUMS").write_text("\n".join(checksums) + "\n")
    print(json.dumps({"version": version, "sha": sha, "dirty": dirty, "artifacts": records}))


if __name__ == "__main__":
    main()
