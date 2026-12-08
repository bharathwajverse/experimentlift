"""Record the exact wheel closure retained for Linux/Python 3.12 deployment."""

import email
import hashlib
import json
from pathlib import Path, PurePosixPath
import platform
import sys
import zipfile


def manifest(directory: Path):
    records = []
    for path in sorted(directory.glob("*.whl")):
        with zipfile.ZipFile(path) as archive:
            names = [
                name for name in archive.namelist()
                if len(PurePosixPath(name).parts) == 2
                and PurePosixPath(name).parts[0].endswith(".dist-info")
                and PurePosixPath(name).parts[1] == "METADATA"
            ]
            if len(names) != 1:
                raise ValueError("Wheel metadata is ambiguous")
            metadata = email.message_from_bytes(archive.read(names[0]))
        records.append({"file": path.name, "name": metadata["Name"], "version": metadata["Version"],
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    if not records or len({record["name"].lower().replace("_", "-") for record in records}) != len(records):
        raise ValueError("Runtime wheel closure is empty or ambiguous")
    document = {"build_host_python": platform.python_version(), "build_host_platform": platform.platform(),
                "target": "Linux x86_64/Python 3.12/Debian bookworm",
                "python_base": "sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64",
                "scope": "Exact retained runtime closure, not a cross-platform source lock", "wheels": records}
    (directory / "runtime-dependencies.json").write_text(json.dumps(document, indent=2) + "\n")
    return document


if __name__ == "__main__":
    manifest(Path(sys.argv[1]))
