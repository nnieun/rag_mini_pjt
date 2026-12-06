"""Start the API server: `uv run python -m app [--port 8000] [--reload]`.

Same as `uvicorn app.main:app`, but on Windows it runs on a SelectorEventLoop so
PostgreSQL (answer cache, traces, checkpoints, analytics) works. uvicorn's own
default on Windows is the ProactorEventLoop, which async psycopg cannot use.
"""

import argparse

import uvicorn

from common.event_loop import IS_WINDOWS


def main() -> None:
    parser = argparse.ArgumentParser(description="AI 기본법 RAG API 서버")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        loop="common.event_loop:selector_loop_factory" if IS_WINDOWS else "auto",
    )


if __name__ == "__main__":
    main()
