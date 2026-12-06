import asyncio
import sys
import unittest
from unittest.mock import patch

import common.event_loop as event_loop


class EventLoopTest(unittest.TestCase):
    def test_run_async_returns_result(self):
        async def answer():
            return 42

        self.assertEqual(event_loop.run_async(answer()), 42)

    def test_windows_path_uses_selector_loop(self):
        seen = {}

        async def loop_type():
            return type(asyncio.get_running_loop())

        with patch.object(event_loop, "IS_WINDOWS", True):
            seen["loop"] = event_loop.run_async(loop_type())
        self.assertTrue(issubclass(seen["loop"], asyncio.SelectorEventLoop))

    def test_selector_loop_factory_for_uvicorn(self):
        loop = event_loop.selector_loop_factory()
        try:
            self.assertIsInstance(loop, asyncio.SelectorEventLoop)
        finally:
            loop.close()

    def test_policy_helper_is_noop_off_windows(self):
        with patch.object(event_loop, "IS_WINDOWS", False), patch("asyncio.set_event_loop_policy") as setter:
            event_loop.use_selector_policy_on_windows()
        setter.assert_not_called()

    def test_server_entry_point_picks_selector_loop_on_windows(self):
        import app.__main__ as server

        with patch.object(server, "IS_WINDOWS", True), patch("uvicorn.run") as run, patch.object(
            sys, "argv", ["app", "--port", "9000"]
        ):
            server.main()
        self.assertEqual(run.call_args.kwargs["loop"], "common.event_loop:selector_loop_factory")
        self.assertEqual(run.call_args.kwargs["port"], 9000)
