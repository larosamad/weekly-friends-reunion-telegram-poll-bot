import importlib
import os
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import poll_state

with patch.dict(os.environ, {'BOT_TOKEN': '123:test', 'CHAT_ID': '-42', 'MODE': 'start'}):
    bot_module = importlib.import_module('bot')


class BotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for item in (patch.object(poll_state, 'POLL_FILE', Path(self.temp.name) / 'poll.json'),
                     patch.dict(os.environ, {'BOT_TOKEN': '123:test', 'CHAT_ID': '-42'}, clear=False)):
            item.start()
            self.addCleanup(item.stop)
        self.client = SimpleNamespace(send_poll=AsyncMock(return_value=SimpleNamespace(message_id=55)),
                                      stop_poll=AsyncMock(), send_message=AsyncMock())
        item = patch.object(bot_module, 'Bot', return_value=self.client)
        item.start()
        self.addCleanup(item.stop)

    async def run_mode(self, mode, event='workflow_dispatch'):
        with patch.object(bot_module, 'MODE', mode), patch.dict(os.environ, {'GITHUB_EVENT_NAME': event}):
            await bot_module.main()

    async def test_manual_start_outside_schedule_and_active_guard(self):
        await self.run_mode('start')
        self.assertEqual(self.client.send_poll.await_count, 1)
        await self.run_mode('start')
        self.assertEqual(self.client.send_poll.await_count, 1)
        self.client.stop_poll.assert_not_awaited()

    async def test_force_closes_previous_before_replacement(self):
        poll_state.save_poll_info(10, 'tiebreak')
        await self.run_mode('force_start')
        self.client.stop_poll.assert_awaited_once_with(chat_id=-42, message_id=10)
        self.assertEqual(poll_state.load_poll_info(), {'message_id': 55, 'poll_type': 'first'})

    async def test_force_handles_closed_but_not_unknown_errors(self):
        from telegram.error import BadRequest
        poll_state.save_poll_info(10, 'first')
        self.client.stop_poll.side_effect = BadRequest('Poll has already been closed')
        await self.run_mode('force_start')
        self.assertEqual(poll_state.load_poll_info()['message_id'], 55)
        poll_state.save_poll_info(10, 'first')
        self.client.send_poll.reset_mock()
        self.client.stop_poll.side_effect = BadRequest('Message to stop not found')
        with self.assertRaises(BadRequest):
            await self.run_mode('force_start')
        self.client.send_poll.assert_not_awaited()
        self.assertEqual(poll_state.load_poll_info()['message_id'], 10)

    async def test_scheduled_start_skips_completed_cycle_but_next_cycle_runs(self):
        sunday = datetime(2026, 12, 13, 12, tzinfo=ZoneInfo('Europe/Rome'))
        with patch.object(poll_state, 'cycle_id', return_value=poll_state.cycle_id(sunday)):
            await self.run_mode('start')
        poll_state.delete_poll_info()
        with patch.object(bot_module, 'cycle_id', return_value=poll_state.cycle_id(sunday)):
            await self.run_mode('start', 'schedule')
        self.assertEqual(self.client.send_poll.await_count, 1)
        with patch.object(bot_module, 'cycle_id', return_value='2026-12-20'):
            await self.run_mode('start', 'schedule')
        self.assertEqual(self.client.send_poll.await_count, 2)

    async def test_tiebreak_and_empty_tiebreak_cleanup(self):
        poll_state.save_poll_info(10, 'first')
        self.client.stop_poll.return_value = SimpleNamespace(options=[
            SimpleNamespace(text='A', voter_count=3), SimpleNamespace(text='B', voter_count=3)])
        await self.run_mode('close_first')
        self.assertEqual(poll_state.load_poll_info()['poll_type'], 'tiebreak')
        self.client.stop_poll.return_value = SimpleNamespace(options=[])
        await self.run_mode('close_tiebreak')
        self.assertIsNone(poll_state.load_poll_info())
        self.client.send_message.assert_not_awaited()

    def test_legacy_state_and_rome_cycle(self):
        legacy = poll_state.envelope({'message_id': 10, 'poll_type': 'first'})
        legacy.pop('last_start_cycle')
        self.assertEqual(poll_state.read_state(legacy)['poll']['message_id'], 10)
        self.assertIsNone(poll_state.read_state(legacy)['last_start_cycle'])
        self.assertEqual(poll_state.cycle_id(datetime(2026, 12, 14, tzinfo=ZoneInfo('Europe/Rome'))), '2026-12-13')


if __name__ == '__main__':
    unittest.main()
