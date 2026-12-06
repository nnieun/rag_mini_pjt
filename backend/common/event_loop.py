"""Event loop helpers so async psycopg works on Windows.

psycopg's async mode cannot run on Windows' default ProactorEventLoop. Every
entry point that may touch PostgreSQL (scripts, eval scripts, the API server,
the stdio MCP server) starts its loop through these helpers. On macOS/Linux they
do nothing special.

    from common.event_loop import run_async
    run_async(main())

API server on Windows: `uv run python -m app` (or
`uvicorn app.main:app --loop common.event_loop:selector_loop_factory`).
"""

import asyncio
import sys
from collections.abc import Coroutine
from typing import Any, TypeVar

T = TypeVar("T")

IS_WINDOWS = sys.platform == "win32"


def selector_loop_factory() -> asyncio.AbstractEventLoop:
    """Loop factory for uvicorn `--loop`: a SelectorEventLoop on every platform."""
    return asyncio.SelectorEventLoop()


def run_async(coroutine: Coroutine[Any, Any, T]) -> T:
    """`asyncio.run` that uses a SelectorEventLoop on Windows."""
    if IS_WINDOWS:
        return asyncio.run(coroutine, loop_factory=asyncio.SelectorEventLoop)
    return asyncio.run(coroutine)


def use_selector_policy_on_windows() -> None:
    """For libraries that start their own loop (anyio in the MCP stdio server)."""
    if IS_WINDOWS:
        import warnings

        with warnings.catch_warnings():
            # Python 3.14부터 정책 API가 deprecated이지만 동작은 같다.
            warnings.simplefilter("ignore", DeprecationWarning)
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # type: ignore[attr-defined]
