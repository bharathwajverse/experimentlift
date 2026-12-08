"""The supported API launcher selects its loop without global policy changes."""

import asyncio
import subprocess
import sys

from experimentlift.api.runtime import api_event_loop


def test_runtime_loop_is_compatible_and_does_not_replace_policy():
    policy = asyncio.get_event_loop_policy()
    loop = api_event_loop()
    try:
        if sys.platform == "win32":
            assert isinstance(loop, asyncio.SelectorEventLoop)
        assert asyncio.get_event_loop_policy() is policy
        assert not loop.is_running()
    finally:
        loop.close()
        asyncio.set_event_loop(None)


def test_supported_module_launcher_exposes_host_and_port():
    result = subprocess.run([sys.executable, "-m", "experimentlift.api.runtime", "--help"],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0
    assert "--host" in result.stdout and "--port" in result.stdout
