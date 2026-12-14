"""Interactive local-only Windows trial launcher; does not install or delete data."""
from __future__ import annotations

import argparse
import getpass
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

if __package__:
    from .local_workspace import _validate_schema, _validate_workspace, initialize
else:
    from local_workspace import _validate_schema, _validate_workspace, initialize

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'backend'
FRONTEND = ROOT / 'frontend'


def preflight() -> str:
    """Refuse missing components or occupied ports; never stop an unknown process."""
    node = shutil.which('node')
    if not node:
        raise RuntimeError('Node.js پیدا نشد. راهنمای پیش‌نیازهای ویندوز را ببینید.')
    if not (FRONTEND / 'node_modules' / 'vite' / 'bin' / 'vite.js').is_file():
        raise RuntimeError('وابستگی‌های رابط نصب نشده‌اند؛ ابتدا bootstrap را اجرا کنید.')
    if not (FRONTEND / 'dist' / 'index.html').is_file():
        raise RuntimeError('نسخه رابط ساخته نشده است؛ در پوشه frontend دستور npm run build را اجرا کنید.')
    for port in (8099, 5173):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            elif os.name != 'nt':
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(('127.0.0.1', port))
            except OSError as exc:
                raise RuntimeError(f'درگاه {port} اشغال است. پردازه استفاده‌کننده را بررسی کنید.') from exc
    return node


def _stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    # Ask the owned process group to shut down cleanly first. Force is a last resort only.
    try:
        if os.name == 'nt':
            process.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            process.terminate()
        process.wait(timeout=10)
        return
    except (OSError, subprocess.TimeoutExpired):
        pass
    if process.poll() is None:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], check=False, capture_output=True)
        else:
            process.kill()
        process.wait(timeout=10)


def _wait_ready(processes: list[subprocess.Popen], timeout: float = 60) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(p.poll() is not None for p in processes):
            raise RuntimeError('یکی از سرویس‌ها هنگام راه‌اندازی متوقف شد؛ پیام‌های بالا را بررسی کنید.')
        try:
            with (
                urllib.request.urlopen('http://127.0.0.1:8099/api/v1/health', timeout=1) as api,
                urllib.request.urlopen('http://127.0.0.1:5173/', timeout=1) as web,
            ):
                if api.status == 200 and web.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.5)  # wait for startup only; application checks are never retried
    raise RuntimeError('سرویس‌ها در زمان تعیین‌شده آماده نشدند.')


def run(workspace: Path, *, open_browser: bool = True) -> None:
    node = preflight()
    _validate_workspace(workspace)
    _validate_schema(workspace)
    env = os.environ.copy()
    env['DRILLAI_API_URL'] = 'http://127.0.0.1:8099'
    env['DRILLAI_LOCAL_ONLY'] = 'true'
    env['PYTHONUTF8'] = '1'
    processes: list[subprocess.Popen] = []
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
    try:
        processes.append(subprocess.Popen(
            [sys.executable, '-u', str(ROOT / 'scripts' / 'local_workspace.py'), 'serve', str(workspace)],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, creationflags=flags,
        ))
        processes.append(subprocess.Popen(
            [node, str(FRONTEND / 'node_modules' / 'vite' / 'bin' / 'vite.js'), 'preview',
             '--host', '127.0.0.1', '--port', '5173', '--strictPort'],
            cwd=FRONTEND, env=env, stdin=subprocess.DEVNULL, creationflags=flags,
        ))
        _wait_ready(processes)
        print('آدرس محلی: http://127.0.0.1:5173', flush=True)
        if open_browser:
            webbrowser.open('http://127.0.0.1:5173')
        input('برای توقف برنامه Enter را فشار دهید.\n')
    finally:
        for process in reversed(processes):
            _stop(process)


def main() -> int:
    parser = argparse.ArgumentParser(description='راه‌اندازی آزمایشی محلی DrillAI')
    default_root = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'DrillAI-Experimental'
    parser.add_argument('--workspace', type=Path, default=default_root)
    parser.add_argument('--no-browser', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        # Check prerequisites before asking for a password or creating a directory.
        preflight()
        if not args.workspace.exists():
            print('فضای کاری جدید ساخته خواهد شد؛ این حالت فقط برای داده آزمایشی است.')
            if input('برای تأیید کلمه YES را وارد کنید: ').strip() != 'YES':
                print('عملیات لغو شد.')
                return 0
            slug = input('شناسه سازمان (انگلیسی کوچک و خط تیره): ').strip()
            org = input('نام سازمان: ').strip()
            email = input('ایمیل مدیر: ').strip()
            display = input('نام مدیر: ').strip()
            password = getpass.getpass('گذرواژه مدیر: ')
            if password != getpass.getpass('تکرار گذرواژه: '):
                raise ValueError('گذرواژه‌ها یکسان نیستند.')
            initialize(args.workspace, slug, org, email, display, password)
        run(args.workspace, open_browser=not args.no_browser)
        return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print(f'راه‌اندازی ناموفق بود: {exc}', file=sys.stderr)
        print('هیچ داده موجودی عمداً بازنویسی نشده است؛ اگر پوشه جدید ناقص ماند، آن را بررسی کنید.', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    sys.exit(main())
