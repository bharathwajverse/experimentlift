"""Independent arithmetic checks on the installed artifact's synthetic CLI output.

Run outside the source tree with an isolated wheel environment. Does not import
the statistical implementation or use providers, credentials or real data.
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as temporary:
    output = subprocess.check_output([sys.executable, "-I", "-m", "experimentlift.cli", "run",
        "--scenario", "ab_known_effect", "--format", "json"], cwd=temporary, text=True)
    report = json.loads(output)
    assert report["data_source"] == "SYNTHETIC"
    assert report["status"] == "COMPLETE" and report["validity"] == "VALID"
    arms = report["arms"]
    difference = (arms["treatment"]["conversions"] / arms["treatment"]["assigned"]
                  - arms["control"]["conversions"] / arms["control"]["assigned"])
    assert abs(report["risk_difference"] - difference) < 1e-12
    assert abs(difference - .0306) < 1e-12
    markdown = subprocess.check_output([sys.executable, "-I", "-m", "experimentlift.cli", "run",
        "--scenario", "ab_known_effect", "--format", "markdown"], cwd=temporary, text=True)
    assert "SYNTHETIC DATA ONLY" in markdown
    print(json.dumps({"source": "SYNTHETIC", "independent_risk_difference": difference,
                      "artifact_cli": "passed", "markdown_label": "passed"}))
