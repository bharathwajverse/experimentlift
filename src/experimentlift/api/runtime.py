"""Portable API entry point; Psycopg async requires Selector on Windows."""

import argparse
import asyncio
import sys

import uvicorn


def api_event_loop():
    # Scope compatibility to this server's Runner; never alter global policy.
    if sys.platform == "win32":
        loop = asyncio.SelectorEventLoop()
    else:
        loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    return loop


def main():
    parser = argparse.ArgumentParser(description="Run the ExperimentLift API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    server = uvicorn.Server(uvicorn.Config(
        "experimentlift.api.app:create_app_from_env", factory=True,
        host=args.host, port=args.port, access_log=False,
    ))
    try:
        with asyncio.Runner(loop_factory=api_event_loop) as runner:
            runner.run(server.serve())
    finally:
        asyncio.set_event_loop(None)


if __name__ == "__main__":
    main()
