"""Local experimental SQLite workspace: offline initialization and non-overwriting copies.

Passwords are read interactively, never from arguments or saved in workspace files. Backup copies
contain sensitive data and the CSRF key and are NOT encrypted. Stop all DrillAI processes first;
this tool cannot prove that another process is not writing the database or blobs.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import stat
import sys
from contextlib import closing, contextmanager
from pathlib import Path

import httpx
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from drillai.api.app import create_app
from drillai.core.config import Settings

ROOT = Path(__file__).resolve().parents[1]
FORMAT = 1


def _is_link(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


def _check_tree(root: Path) -> None:
    if not root.is_dir() or _is_link(root):
        raise ValueError('Workspace must be a real directory, not a link')
    for parent, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(parent) / name
            if _is_link(path) or not (path.is_dir() or path.is_file()):
                raise ValueError('Links, junctions and special files are not supported')


@contextmanager
def workspace_lock(root: Path):
    """Non-blocking OS lock shared by our local server and backup, not other writers.

    The persistent zero-data lock file is never removed while another process could own it;
    OS locks are released on process exit. Operators must still stop non-cooperating writers.
    """
    _check_tree(root)
    path = root / '.drillai.lock'
    flags = os.O_RDWR | os.O_CREAT | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('Workspace lock must be a regular non-linked file')
        if info.st_size == 0:
            os.write(fd, b'\0')
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('Workspace is in use by a local server or backup; stop it before continuing') from exc
        try:
            yield
        finally:
            if os.name == 'nt':
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _database_ok(path: Path) -> None:
    if not path.is_file():
        raise ValueError('Workspace database is missing')
    try:
        with closing(sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro', uri=True)) as conn:
            result = conn.execute('PRAGMA integrity_check').fetchall()
        if result != [('ok',)]:
            raise ValueError('Database integrity check failed')
    except sqlite3.Error as exc:
        raise ValueError('Database integrity check failed') from exc


def _validate_workspace(root: Path, *, allow_manifest: bool = False) -> None:
    _check_tree(root)
    try:
        metadata = json.loads((root / 'workspace.json').read_text(encoding='utf-8'))
        secret = (root / 'csrf.key').read_text(encoding='ascii').strip()
    except (OSError, ValueError) as exc:
        raise ValueError('Not a valid local workspace') from exc
    if metadata != {'format': FORMAT} or len(secret) < 32 or not (root / 'blobs').is_dir():
        raise ValueError('Not a valid local workspace')
    allowed = {'workspace.json', 'csrf.key', 'drillai.db', 'drillai.db-wal', 'drillai.db-shm', 'drillai.db-journal', 'blobs'}
    if allow_manifest:
        allowed.add('manifest.json')
    else:
        allowed.add('.drillai.lock')
    if {p.name for p in root.iterdir()} - allowed:
        raise ValueError('Unexpected files in workspace; refusing an incomplete backup')
    _database_ok(root / 'drillai.db')


def _validate_schema(root: Path) -> None:
    """Fail closed before serving a workspace from an incompatible software revision.

    Backups/restores remain available for older or newer revisions; no migration is performed here.
    """
    cfg = Config(str(ROOT / 'backend' / 'alembic.ini'))
    cfg.set_main_option('script_location', str(ROOT / 'backend' / 'alembic'))
    expected = set(ScriptDirectory.from_config(cfg).get_heads())
    try:
        with closing(sqlite3.connect(f'{(root / "drillai.db").resolve().as_uri()}?mode=ro', uri=True)) as conn:
            actual = {row[0] for row in conn.execute('SELECT version_num FROM alembic_version')}
    except sqlite3.Error as exc:
        raise ValueError('Workspace schema version cannot be read; do not reset the data') from exc
    if not expected or actual != expected:
        raise ValueError('Workspace schema does not match this software version; back up data and consult the guide; no migration was performed')


def create_local_app(root: Path):
    """Used by offline bootstrap and tests, not a public unauthenticated setup server."""
    root = root.resolve()
    # Explicit defaults prevent inherited DRILLAI_* variables from silently enabling an external
    # provider, fault injection, or a different database in this local-only mode.
    values = {name: field.get_default(call_default_factory=True) for name, field in Settings.model_fields.items()}
    values.update(environment='development', auth_enabled=True,
        database_url=f'sqlite+aiosqlite:///{(root / "drillai.db").as_posix()}',
        blob_root=root / 'blobs', session_csrf_secret=(root / 'csrf.key').read_text(encoding='ascii').strip(),
        ocr_enabled=False, llm_provider='stub', cors_origins='http://127.0.0.1:5173',
        allowed_hosts='127.0.0.1,localhost', connector_worker_enabled=False,
        notification_worker_enabled=False, scheduler_enabled=False, embedding_provider='deterministic',
        vector_backend='memory', secret_backend='env', email_provider='disabled', telegram_provider='disabled',
        connector_allow_loopback=False, connector_allow_private_networks=False)
    settings = Settings(_env_file=None, **values)
    return create_app(settings)


def initialize(root: Path, slug: str, org: str, email: str, display: str, password: str) -> None:
    # mkdir is exclusive: never touch an existing database, even after a failed initialization.
    root = root.absolute()
    root.mkdir(mode=0o700, parents=False, exist_ok=False)
    (root / 'blobs').mkdir(mode=0o700)
    (root / 'csrf.key').write_text(secrets.token_hex(32), encoding='ascii')
    os.chmod(root / 'csrf.key', 0o600)
    cfg = Config(str(ROOT / 'backend' / 'alembic.ini'))
    cfg.set_main_option('script_location', str(ROOT / 'backend' / 'alembic'))
    cfg.set_main_option('sqlalchemy.url', f'sqlite+aiosqlite:///{(root / "drillai.db").as_posix()}'.replace('%', '%%'))
    command.upgrade(cfg, 'head')

    async def bootstrap() -> None:
        app = create_local_app(root)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://localhost') as client:
                result = await client.post('/api/v1/auth/bootstrap', json={
                    'org_slug': slug, 'org_name': org, 'email': email, 'display_name': display,
                    'password': password, 'role_keys': ['admin', 'well_manager', 'engineer'],
                })
                if result.status_code != 201:
                    raise ValueError(f'Initial account creation failed (HTTP {result.status_code}); no credentials were printed')
        finally:
            await app.state.database.dispose()
    asyncio.run(bootstrap())
    # Mark a workspace usable only after the account exists; failed initialization must never
    # cause the launcher to expose an uninitialized bootstrap endpoint.
    (root / 'workspace.json').write_text(json.dumps({'format': FORMAT}), encoding='utf-8')
    _validate_workspace(root)


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _require_separate(source: Path, dest: Path) -> None:
    source = source.resolve()
    dest = dest.resolve()
    if source == dest or source in dest.parents:
        raise ValueError('Destination must not be inside the source')
    if dest.exists():
        raise FileExistsError('Destination already exists; refusing to overwrite')


def backup(source: Path, dest: Path) -> None:
    _require_separate(source, dest)
    _validate_workspace(source)
    with workspace_lock(source):
        # Revalidate after locking in case the workspace changed before acquisition.
        _validate_workspace(source)
        _backup_locked(source, dest)


def _backup_locked(source: Path, dest: Path) -> None:
    dest.mkdir(mode=0o700, parents=False, exist_ok=False)
    # SQLite online backup preserves a valid snapshot (including any WAL). Blob consistency still
    # requires all application writers to be stopped, as explicitly stated by the CLI.
    with (
        closing(sqlite3.connect(f'{(source / "drillai.db").resolve().as_uri()}?mode=ro', uri=True)) as src,
        closing(sqlite3.connect(dest / 'drillai.db')) as dst,
    ):
        src.backup(dst)
        # A backup is self-contained: do not leave committed data in WAL sidecars that restore
        # would otherwise have to reproduce alongside the database.
        if dst.execute('PRAGMA journal_mode=DELETE').fetchone()[0].lower() != 'delete':
            raise ValueError('Could not create a self-contained SQLite backup')
    for suffix in ('-wal', '-shm', '-journal'):
        if (dest / f'drillai.db{suffix}').exists():
            raise ValueError('Unexpected SQLite sidecar in backup')
    for name in ('workspace.json', 'csrf.key'):
        shutil.copy2(source / name, dest / name)
    shutil.copytree(source / 'blobs', dest / 'blobs', symlinks=False)
    _validate_workspace(dest)
    files = sorted(p for p in dest.rglob('*') if p.is_file())
    manifest = {p.relative_to(dest).as_posix(): _hash(p) for p in files}
    (dest / 'manifest.json').write_text(json.dumps({'format': FORMAT, 'files': manifest}, sort_keys=True), encoding='utf-8')


def restore(source: Path, dest: Path) -> None:
    _require_separate(source, dest)
    _check_tree(source)
    # Format 1 backups contain a single SQLite snapshot. Accepting and then omitting a WAL or
    # rollback journal could silently lose committed changes, even if its checksum is present.
    if any((source / f'drillai.db{suffix}').exists() for suffix in ('-wal', '-shm', '-journal')):
        raise ValueError('Unsupported SQLite sidecar in backup; refusing restore')
    try:
        manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
        actual = {p.relative_to(source).as_posix(): _hash(p) for p in source.rglob('*') if p.is_file() and p != source / 'manifest.json'}
        if manifest != {'format': FORMAT, 'files': actual}:
            raise ValueError('Backup integrity check failed')
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError('Backup integrity check failed') from exc
    # Validate all supported workspace contents before creating a target. SHA-256 detects accidents,
    # not malicious tampering; only restore backups from a trusted source.
    _validate_workspace(source, allow_manifest=True)
    dest.mkdir(mode=0o700, parents=False, exist_ok=False)
    for name in ('workspace.json', 'csrf.key', 'drillai.db'):
        shutil.copy2(source / name, dest / name)
    shutil.copytree(source / 'blobs', dest / 'blobs', symlinks=False)
    _validate_workspace(dest)


def main() -> None:
    parser = argparse.ArgumentParser(description='Experimental local SQLite workspaces; backups are sensitive and unencrypted.')
    subs = parser.add_subparsers(dest='action', required=True)
    init = subs.add_parser('init', help='Create a NEW workspace and initial account offline')
    init.add_argument('destination', type=Path)
    serve = subs.add_parser('serve', help='Run authenticated backend on loopback only')
    serve.add_argument('workspace', type=Path)
    for action in ('backup', 'restore'):
        sub = subs.add_parser(action)
        sub.add_argument('source', type=Path)
        sub.add_argument('destination', type=Path)
        sub.add_argument('--stopped', action='store_true', required=True, help='Confirm that ALL application processes and writers are stopped')
    args = parser.parse_args()
    try:
        if args.action == 'init':
            slug = input('Organization slug (lowercase letters, digits, hyphens): ').strip()
            org = input('Organization name: ').strip()
            email = input('Administrator email: ').strip()
            display = input('Administrator name: ').strip()
            password = getpass.getpass('New administrator passphrase: ')
            if password != getpass.getpass('Repeat passphrase: '):
                raise ValueError('Passphrases do not match')
            initialize(args.destination, slug, org, email, display, password)
        elif args.action == 'serve':
            import uvicorn
            _validate_workspace(args.workspace)
            with workspace_lock(args.workspace):
                _validate_workspace(args.workspace)
                _validate_schema(args.workspace)
                print('Backend is local-only at http://127.0.0.1:8099; press Ctrl+C to stop.')
                uvicorn.run(create_local_app(args.workspace), host='127.0.0.1', port=8099, log_level='info')
            return
        elif args.action == 'backup':
            backup(args.source, args.destination)
        else:
            restore(args.source, args.destination)
        print(f'{args.action} completed. Keep workspace and backup private; backups are not encrypted.')
    except (ValueError, OSError) as exc:
        print(f'Operation failed: {exc}. A newly created destination may be incomplete; existing data was not overwritten.', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
