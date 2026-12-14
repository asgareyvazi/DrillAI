"""Isolated synthetic tests; no existing workspace is touched."""
import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import httpx
from scripts import local_workspace as workspace


class LocalWorkspaceTests(unittest.TestCase):
    def test_initialize_auth_and_offline_backup_restore(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original, backup, restored = (root / n for n in ('original', 'backup', 'restored'))
            workspace.initialize(original, 'local-test', 'Synthetic', 'user@example.test', 'Admin', 'Only-Synthetic-Passphrase-2026!')
            blob = original / 'blobs' / 'test.txt'
            blob.write_text('synthetic document', encoding='utf-8')
            (original / 'blobs' / 'manifest.json').write_text('synthetic attachment', encoding='utf-8')
            with self.assertRaises(FileExistsError):
                workspace.initialize(original, 'local-test', 'Synthetic', 'user@example.test', 'Admin', 'Only-Synthetic-Passphrase-2026!')
            # The application and backup cooperate on an OS-held lock; a second writer is refused.
            with workspace.workspace_lock(original):
                with self.assertRaisesRegex(ValueError, 'in use'):
                    workspace.backup(original, root / 'busy-backup')
                self.assertFalse((root / 'busy-backup').exists())
            marker = root / 'lock-holder-ready'
            child_code = (
                'import sys,time; from pathlib import Path; from scripts.local_workspace import workspace_lock\n'
                'with workspace_lock(Path(sys.argv[1])):\n'
                ' Path(sys.argv[2]).write_text("ready"); time.sleep(60)\n'
            )
            holder = subprocess.Popen([sys.executable, '-c', child_code, str(original), str(marker)], cwd=workspace.ROOT)
            try:
                deadline = time.monotonic() + 30
                while not marker.exists() and holder.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(marker.exists(), 'lock holder must be ready')
                with self.assertRaisesRegex(ValueError, 'in use'):
                    workspace.backup(original, root / 'busy-child-backup')
                self.assertFalse((root / 'busy-child-backup').exists())
            finally:
                holder.terminate()
                holder.wait(timeout=15)
            # Process death releases the OS lock even though the lock file remains.
            workspace.backup(original, backup)
            self.assertFalse((backup / '.drillai.lock').exists())
            workspace.restore(backup, restored)
            self.assertEqual((restored / 'blobs' / 'test.txt').read_text(encoding='utf-8'), 'synthetic document')
            self.assertEqual((restored / 'blobs' / 'manifest.json').read_text(encoding='utf-8'), 'synthetic attachment')
            self.assertEqual((original / 'csrf.key').read_bytes(), (restored / 'csrf.key').read_bytes())
            with self.assertRaises(FileExistsError):
                workspace.restore(backup, restored)
            async def check_login():
                with patch.dict(os.environ, {'DRILLAI_AUTH_ENABLED': 'false', 'DRILLAI_E2E_FAULTS': 'true', 'DRILLAI_LLM_PROVIDER': 'openai_compatible'}):
                    app = workspace.create_local_app(restored)
                self.assertTrue(app.state.database.settings.auth_enabled)
                self.assertFalse(app.state.database.settings.e2e_faults)
                self.assertEqual(app.state.database.settings.llm_provider, 'stub')
                try:
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://localhost') as client:
                        anonymous = await client.get('/api/v1/projects')
                        self.assertEqual(anonymous.status_code, 401)
                        result = await client.post('/api/v1/auth/login', json={'email': 'user@example.test', 'password': 'Only-Synthetic-Passphrase-2026!', 'org_slug': 'local-test'})
                        self.assertEqual(result.status_code, 200)
                        self.assertIn('HttpOnly', result.headers['set-cookie'])
                finally:
                    await app.state.database.dispose()
            asyncio.run(check_login())
            # A manifest-valid but unsupported WAL must not be silently discarded on restore.
            manifest_path = backup / 'manifest.json'
            original_manifest = manifest_path.read_text(encoding='utf-8')
            wal = backup / 'drillai.db-wal'
            wal.write_bytes(b'synthetic sidecar that must not be ignored')
            manifest = json.loads(original_manifest)
            manifest['files']['drillai.db-wal'] = workspace._hash(wal)
            manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'sidecar'):
                workspace.restore(backup, root / 'with-sidecar')
            self.assertFalse((root / 'with-sidecar').exists())
            wal.unlink()
            manifest_path.write_text(original_manifest, encoding='utf-8')
            (backup / 'blobs' / 'test.txt').write_text('corrupt', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'integrity'):
                workspace.restore(backup, root / 'tampered')
            self.assertFalse((root / 'tampered').exists())

    def test_failed_account_bootstrap_never_creates_a_servable_workspace(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'incomplete'
            with self.assertRaises(ValueError):
                workspace.initialize(target, 'local-test', 'Synthetic', 'user@example.test', 'Admin', 'short')
            self.assertFalse((target / 'workspace.json').exists())
            with self.assertRaises(ValueError):
                workspace._validate_workspace(target)

    def test_schema_mismatch_refuses_serving_but_allows_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'source'
            workspace.initialize(source, 'local-test', 'Synthetic', 'user@example.test', 'Admin', 'Only-Synthetic-Passphrase-2026!')
            workspace._validate_schema(source)
            with closing(sqlite3.connect(source / 'drillai.db')) as db:
                db.execute("UPDATE alembic_version SET version_num = 'synthetic-mismatch'")
                db.commit()
            with self.assertRaisesRegex(ValueError, 'schema'):
                workspace._validate_schema(source)
            serve = subprocess.run(
                [sys.executable, str(workspace.ROOT / 'scripts' / 'local_workspace.py'), 'serve', str(source)],
                text=True, capture_output=True, timeout=30,
            )
            self.assertNotEqual(serve.returncode, 0)
            self.assertIn('schema', serve.stderr)
            # Preserve recovery access even when this software cannot safely serve the database.
            workspace.backup(source, root / 'backup')
            workspace.restore(root / 'backup', root / 'restored')
            with self.assertRaisesRegex(ValueError, 'schema'):
                workspace._validate_schema(root / 'restored')
            with closing(sqlite3.connect(source / 'drillai.db')) as db:
                self.assertEqual(db.execute('SELECT version_num FROM alembic_version').fetchone()[0], 'synthetic-mismatch')

    def test_rejects_unrelated_or_corrupt_database(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / 'not-workspace'
            src.mkdir()
            with self.assertRaises(ValueError):
                workspace.backup(src, root / 'backup')
            self.assertFalse((root / 'backup').exists())

    def test_nested_destination_and_symlinks_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / 'data'
            src.mkdir()
            (src / 'workspace.json').write_text('{"format": 1}', encoding='utf-8')
            (src / 'csrf.key').write_text('x' * 64, encoding='utf-8')
            (src / 'blobs').mkdir()
            with closing(sqlite3.connect(src / 'drillai.db')) as db:
                db.execute('create table test (id integer)')
                db.commit()
            with self.assertRaises(ValueError):
                workspace.backup(src, src / 'nested')
            try:
                (src / 'blobs' / 'link').symlink_to(root, target_is_directory=True)
            except OSError:
                # Simulate a detected Windows reparse point without requiring symlink privileges.
                (src / 'blobs' / 'link').write_text('not followed', encoding='utf-8')
                real_check = workspace._is_link
                with (patch.object(workspace, '_is_link', side_effect=lambda p: p.name == 'link' or real_check(p)),
                      self.assertRaises(ValueError)):
                    workspace.backup(src, root / 'backup')
            else:
                with self.assertRaises(ValueError):
                    workspace.backup(src, root / 'backup')

if __name__ == '__main__':
    unittest.main()
