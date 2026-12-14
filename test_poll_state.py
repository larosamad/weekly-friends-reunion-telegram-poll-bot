import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import poll_state
import state_store


class StateTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.repo = root / 'source'
        self.remote = root / 'remote.git'
        self.repo.mkdir()
        self.command(root, 'init', '--bare', str(self.remote))
        self.command(self.repo, 'init', '-b', 'main')
        (self.repo / 'README.md').write_text('Source only\n', encoding='utf-8')
        self.command(self.repo, 'add', 'README.md')
        self.command(self.repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.com', 'commit', '-m', 'Initial')
        self.command(self.repo, 'remote', 'add', 'origin', str(self.remote))
        self.command(self.repo, 'push', 'origin', 'main')
        self.poll_file = self.repo / '.runtime' / 'poll_info.json'
        for target in [
            patch.object(poll_state, 'POLL_FILE', self.poll_file),
            patch.object(state_store, 'POLL_FILE', self.poll_file),
            patch.object(state_store, 'ROOT', self.repo),
            patch.object(state_store, 'REVISION', self.poll_file.with_name('revision.json')),
            patch.dict(os.environ, {'BOT_TOKEN': '123:test-token', 'CHAT_ID': '-10042', 'GITHUB_REPOSITORY_ID': 'repo-1'}),
        ]:
            target.start()
            self.addCleanup(target.stop)

    @staticmethod
    def command(cwd, *args):
        return subprocess.run(['git', *args], cwd=cwd, check=True, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.strip()

    def test_roundtrip_keeps_source_clean_and_uses_orphan_branch(self):
        state_store.restore()
        self.assertIsNone(poll_state.load_poll_info())
        poll_state.save_poll_info(132, 'first')
        state_store.persist()
        self.assertEqual(self.command(self.remote, 'ls-tree', '--name-only', 'bot-state'), 'state.json')
        self.assertEqual(self.command(self.remote, 'rev-list', '--count', 'bot-state'), '1')
        self.assertEqual(self.command(self.remote, 'ls-tree', '--name-only', 'main'), 'README.md')
        self.assertEqual(self.command(self.repo, 'branch', '--show-current'), 'main')
        self.poll_file.unlink()
        state_store.restore()
        self.assertEqual(poll_state.load_poll_info(), {'message_id': 132, 'poll_type': 'first'})

    def test_foreign_repository_state_is_ignored(self):
        state_store.restore()
        poll_state.save_poll_info(132, 'first')
        state_store.persist()
        with patch.dict(os.environ, {'GITHUB_REPOSITORY_ID': 'fork-id'}):
            state_store.restore()
            self.assertIsNone(poll_state.load_poll_info())
            state_store.persist()
            self.assertIsNone(poll_state.load_poll_info())

    def test_bot_and_chat_changes_cannot_reuse_poll(self):
        poll_state.save_poll_info(132, 'first')
        for env in [{'CHAT_ID': '-10099'}, {'BOT_TOKEN': '456:another-token'}]:
            with self.subTest(env=env), patch.dict(os.environ, env):
                self.assertIsNone(poll_state.load_poll_info())

    def test_closed_poll_stays_closed_and_unchanged_save_has_no_commit(self):
        state_store.restore()
        poll_state.save_poll_info(132, 'first')
        state_store.persist()
        poll_state.delete_poll_info()
        state_store.persist()
        state_store.restore()
        self.assertIsNone(poll_state.load_poll_info())
        self.assertEqual(poll_state.load_state()['last_start_cycle'], poll_state.cycle_id())
        before = self.command(self.remote, 'rev-parse', 'bot-state')
        state_store.persist()
        self.assertEqual(before, self.command(self.remote, 'rev-parse', 'bot-state'))
        content = self.command(self.remote, 'show', 'bot-state:state.json')
        self.assertNotIn('test-token', content)
        self.assertNotIn('-10042', content)

    def test_corrupt_state_fails_instead_of_starting_duplicate(self):
        self.poll_file.parent.mkdir()
        self.poll_file.write_text('{broken', encoding='utf-8')
        with self.assertRaises(ValueError):
            poll_state.load_poll_info()
        data = poll_state.envelope(None)
        data['poll'] = {'message_id': 'invalid', 'poll_type': 'first'}
        with self.assertRaises(ValueError):
            poll_state.read_envelope(data)

    def test_mode_guards(self):
        first = {'message_id': 132, 'poll_type': 'first'}
        second = {'message_id': 133, 'poll_type': 'tiebreak'}
        self.assertTrue(poll_state.mode_allowed('start', None))
        self.assertFalse(poll_state.mode_allowed('start', first))
        self.assertTrue(poll_state.mode_allowed('close_first', first))
        self.assertFalse(poll_state.mode_allowed('close_first', second))
        self.assertTrue(poll_state.mode_allowed('close_tiebreak', second))
        self.assertFalse(poll_state.mode_allowed('close_tiebreak', None))

    def test_missing_local_state_does_not_clear_remote_poll(self):
        state_store.restore()
        poll_state.save_poll_info(132, 'first')
        state_store.persist()
        latest = self.command(self.remote, 'rev-parse', 'bot-state')
        self.poll_file.unlink()
        with self.assertRaises(RuntimeError):
            state_store.persist()
        self.assertEqual(latest, self.command(self.remote, 'rev-parse', 'bot-state'))

    def test_concurrent_remote_change_is_not_overwritten(self):
        state_store.restore()
        poll_state.save_poll_info(132, 'first')
        state_store.persist()
        state_store.restore()
        old_revision = state_store.REVISION.read_text(encoding='utf-8')
        poll_state.save_poll_info(133, 'tiebreak')
        state_store.persist()
        latest = self.command(self.remote, 'rev-parse', 'bot-state')
        state_store.REVISION.write_text(old_revision, encoding='utf-8')
        poll_state.save_poll_info(134, 'first')
        with self.assertRaises(RuntimeError):
            state_store.persist()
        self.assertEqual(latest, self.command(self.remote, 'rev-parse', 'bot-state'))

    def test_explicit_legacy_import(self):
        legacy = self.repo / 'legacy.json'
        legacy.write_text(json.dumps({'message_id': 132, 'poll_type': 'first'}), encoding='utf-8')
        state_store.import_legacy(str(legacy))
        state_store.restore()
        self.assertEqual(poll_state.load_poll_info()['message_id'], 132)
        with self.assertRaises(RuntimeError):
            state_store.import_legacy(str(legacy))


if __name__ == '__main__':
    unittest.main()
