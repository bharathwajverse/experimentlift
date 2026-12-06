"""Canonical digest contract for immutable stored analysis reports."""

import hashlib
import json

import pytest

from experimentlift.report_digest import report_hash


def test_report_hash_is_canonical_and_sensitive_to_content():
    report = {"data_source": "SYNTHETIC", "arms": {"control": 1, "treatment": 2}}
    expected = hashlib.sha256(json.dumps(
        report, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()
    assert report_hash(report) == expected
    assert report_hash({"arms": {"treatment": 2, "control": 1},
                        "data_source": "SYNTHETIC"}) == expected
    assert report_hash({**report, "data_source": "OBSERVED"}) != expected


def test_report_hash_rejects_non_json_numbers():
    with pytest.raises(ValueError):
        report_hash({"risk_difference": float("nan")})
