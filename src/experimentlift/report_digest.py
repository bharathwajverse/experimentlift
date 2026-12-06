"""Stable SHA-256 digest of a stored analysis report JSON value."""

import hashlib
import json


def report_hash(report: dict) -> str:
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
