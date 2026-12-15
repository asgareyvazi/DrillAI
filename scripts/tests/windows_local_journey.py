"""Windows CI: actual launcher and browser, backup, restore, new browser session."""
from __future__ import annotations

import http.client
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import local_workspace  # noqa: E402


def wait_ready(process: subprocess.Popen) -> None:
    until = time.monotonic() + 90
    while time.monotonic() < until:
        if process.poll() is not None:
            raise RuntimeError(f'Local launcher exited before readiness: {process.returncode}')
        try:
            with (
                urllib.request.urlopen('http://127.0.0.1:8099/api/v1/health', timeout=1) as api,
                urllib.request.urlopen('http://127.0.0.1:5173/', timeout=1) as web,
            ):
                if api.status == 200 and web.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.5)
    raise RuntimeError('Local launcher did not become ready')


def journey(workspace: Path, mode: str, log: Path) -> None:
    env = dict(os.environ, PYTHONUTF8='1')
    command = ([os.environ.get('COMSPEC', 'cmd.exe'), '/d', '/c', str(ROOT / 'Start-DrillAI.cmd')] if os.name == 'nt'
               else [sys.executable, str(ROOT / 'scripts' / 'local_launch.py')])
    with log.open('w', encoding='utf-8') as output:
        launcher = subprocess.Popen(
            [*command, '--workspace', str(workspace), '--no-browser'],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=output, stderr=subprocess.STDOUT, env=env,
        )
        try:
            wait_ready(launcher)
            # A second process must not back up this live workspace, even if it bypasses the
            # interactive port probe. No target is created when the OS-held lock is busy.
            blocked_target = log.parent / f'{mode}-busy-backup'
            probe = subprocess.run(
                [sys.executable, '-c',
                 'from pathlib import Path; from scripts.local_workspace import backup; '
                 'import sys; backup(Path(sys.argv[1]), Path(sys.argv[2]))',
                 str(workspace), str(blocked_target)],
                cwd=ROOT, text=True, capture_output=True, timeout=30,
            )
            if probe.returncode == 0 or 'in use' not in probe.stderr or blocked_target.exists():
                raise RuntimeError('Live workspace backup was not safely refused')
            # The preview proxy must not turn an untrusted Host into a loopback API request.
            for path in ('/', '/api/v1/health'):
                connection = http.client.HTTPConnection('127.0.0.1', 5173, timeout=5)
                try:
                    connection.request('GET', path, headers={'Host': 'untrusted.example'})
                    response = connection.getresponse()
                    response.read()
                    if response.status != 403:
                        raise RuntimeError(f'Unexpected local preview Host response: {response.status} for {path}')
                finally:
                    connection.close()
            node = shutil.which('node')
            if not node:
                raise RuntimeError('node is not available')
            subprocess.run([node, 'scripts/windows-local-recovery.mjs', mode], cwd=ROOT / 'frontend', check=True, timeout=120)
        finally:
            if launcher.poll() is None and launcher.stdin:
                launcher.stdin.write(b'\n')
                launcher.stdin.flush()
            try:
                launcher.wait(timeout=30)
            except subprocess.TimeoutExpired as exc:
                launcher.kill()
                launcher.wait(timeout=10)
                raise RuntimeError('Local launcher did not shut down') from exc
            if launcher.returncode:
                raise RuntimeError(f'Local launcher failed: {launcher.returncode}')


def main() -> None:
    with tempfile.TemporaryDirectory(prefix='drillai local journey ') as temp:
        root = Path(temp)
        original, backup, restored = (root / n for n in ('original', 'backup', 'restored'))
        local_workspace.initialize(original, 'synthetic-local', 'Synthetic Local', 'local-test@example.test', 'Synthetic Admin', 'Only-Synthetic-Passphrase-2026!')
        try:
            journey(original, 'create', root / 'create.log')
            # Exercise the same interactive backup tool offered to local users, with synthetic paths.
            for action, source, destination in (('B', original, backup), ('R', backup, restored)):
                subprocess.run(
                    [sys.executable, str(ROOT / 'scripts' / 'local_backup.py')],
                    input=f'{action}\n{source}\n{destination}\nYES\n', text=True,
                    cwd=ROOT, check=True, timeout=60,
                )
            # Keep the original in a different location; the next process can only read the restored path.
            original.rename(root / 'original-kept-away')
            journey(restored, 'verify', root / 'restore.log')
        except Exception:
            for name in ('create.log', 'restore.log'):
                path = root / name
                if path.is_file():
                    print(f'--- {name} ---', flush=True)
                    print(path.read_text(encoding='utf-8', errors='replace'), flush=True)
            raise
        print('WINDOWS_LOCAL_RECOVERY_OK: launcher, browser create, offline backup, restore and fresh login', flush=True)


if __name__ == '__main__':
    main()
