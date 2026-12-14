import importlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from telegram.error import BadRequest
from scheduler import write_json, read_scoped

with patch.dict(os.environ, {"BOT_TOKEN": "123:test", "CHAT_ID": "-42", "MODE": "start"}):
    bot = importlib.import_module("bot")


class ManualTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        self.poll = folder / "poll.json"
        self.progress = folder / "schedule.json"
        self.client = SimpleNamespace(send_poll=AsyncMock(return_value=SimpleNamespace(message_id=55)),
                                      stop_poll=AsyncMock(), send_message=AsyncMock())
        for item in (patch.object(bot, "POLL_FILE", str(self.poll)),
                     patch.object(bot, "SCHEDULE_STATE_FILE", str(self.progress)),
                     patch.object(bot, "Bot", return_value=self.client)):
            item.start()
            self.addCleanup(item.stop)

    async def run_mode(self, mode):
        with patch.object(bot, "MODE", mode):
            await bot.main()

    def active(self, **extra):
        write_json(self.poll, {"message_id": 10, "poll_type": "first", "scope": bot.SCOPE, **extra})

    async def test_manual_start_and_duplicate_guard(self):
        await self.run_mode("start")
        await self.run_mode("start")
        self.assertEqual(self.client.send_poll.await_count, 1)
        self.client.stop_poll.assert_not_awaited()

    async def test_force_closes_first_or_tiebreak(self):
        for phase in ("first", "tiebreak"):
            self.active(poll_type=phase)
            await self.run_mode("force_start")
            self.assertEqual(read_scoped(self.poll, bot.SCOPE)["message_id"], 55)
        self.assertEqual(self.client.stop_poll.await_count, 2)

    async def test_residual_closed_poll_and_failed_stop(self):
        self.active()
        self.client.stop_poll.side_effect = BadRequest("Poll has already been closed")
        await self.run_mode("force_start")
        self.assertEqual(read_scoped(self.poll, bot.SCOPE)["message_id"], 55)
        self.active()
        self.client.send_poll.reset_mock()
        self.client.stop_poll.side_effect = BadRequest("Message to stop not found")
        with self.assertRaises(BadRequest):
            await self.run_mode("force_start")
        self.client.send_poll.assert_not_awaited()
        self.assertEqual(read_scoped(self.poll, bot.SCOPE)["message_id"], 10)

    async def test_cached_closed_results_are_not_stopped_again(self):
        self.active(closed_options=[])
        await self.run_mode("force_start")
        self.client.stop_poll.assert_not_awaited()
        self.assertEqual(read_scoped(self.poll, bot.SCOPE)["message_id"], 55)

    async def test_tiebreak_creation_and_close(self):
        self.active()
        self.client.stop_poll.return_value = SimpleNamespace(options=[
            SimpleNamespace(text="A", voter_count=3), SimpleNamespace(text="B", voter_count=3)])
        await self.run_mode("close_first")
        self.assertEqual(read_scoped(self.poll, bot.SCOPE)["poll_type"], "tiebreak")
        self.client.stop_poll.return_value = SimpleNamespace(options=[])
        await self.run_mode("close_tiebreak")
        self.assertFalse(self.poll.exists())


if __name__ == "__main__":
    unittest.main()
