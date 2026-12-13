"""Interactive wrapper for experimental local backups; no implicit overwrite or writer shutdown."""
from __future__ import annotations

import os
import socket
import sys
from pathlib import Path

if __package__:
    from .local_workspace import backup, restore
else:
    from local_workspace import backup, restore


def _refuse_running_services() -> None:
    # This detects the usual local launcher, not arbitrary database/blob writers. The explicit
    # confirmation below is still mandatory and the caller must stop all other writers as well.
    for port in (8099, 5173):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            if probe.connect_ex(('127.0.0.1', port)) == 0:
                raise RuntimeError(f'Local port {port} is in use. Stop DrillAI and other writers first.')


def main() -> int:
    default = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'DrillAI-Experimental'
    print('Experimental LOCAL backup / restore. Backups contain sensitive data and are NOT encrypted.')
    print('Stop ALL DrillAI processes and every other database/blob writer before continuing.')
    try:
        choice = input('Type B for backup or R for restore: ').strip().upper()
        if choice not in {'B', 'R'}:
            raise ValueError('Choose B or R; nothing was changed.')
        source_text = input(f'Source path (empty = {default}): ').strip()
        source = Path(source_text) if source_text else default
        destination_text = input('NEW destination path (must not already exist): ').strip()
        if not destination_text:
            raise ValueError('A new destination path is required.')
        destination = Path(destination_text)
        print(f'Source: {source}\nNew destination: {destination}')
        if input('All writers stopped and destination is correct? Type YES to continue: ').strip() != 'YES':
            print('Cancelled; nothing was changed.')
            return 0
        _refuse_running_services()
        (backup if choice == 'B' else restore)(source, destination)
        print('Completed. Store backups securely; they are not encrypted. Test restores before relying on a backup.')
        return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print(f'Operation failed: {exc}', file=sys.stderr)
        print('No existing destination was overwritten. A newly created destination may be incomplete.', file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print('\nCancelled.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
