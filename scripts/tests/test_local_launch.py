"""Exercise first-run decisions without a terminal, web browser or real workspace."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import local_launch


class LocalLaunchPromptTests(unittest.TestCase):
    def test_declining_first_run_never_creates_or_starts(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'new workspace'
            with (patch.object(sys, 'argv', ['launcher', '--workspace', str(target), '--no-browser']),
                  patch.object(local_launch, 'preflight', return_value='node'),
                  patch('builtins.input', return_value='NO'),
                  patch.object(local_launch, 'initialize') as initialize,
                  patch.object(local_launch, 'run') as run,
                  contextlib.redirect_stdout(io.StringIO())):
                self.assertEqual(local_launch.main(), 0)
                initialize.assert_not_called()
                run.assert_not_called()
                self.assertFalse(target.exists())

    def test_mismatched_passwords_refuse_initialization_without_echo(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'new workspace'
            output = io.StringIO()
            with (patch.object(sys, 'argv', ['launcher', '--workspace', str(target), '--no-browser']),
                  patch.object(local_launch, 'preflight', return_value='node'),
                  patch('builtins.input', side_effect=['YES', 'synthetic', 'Synthetic', 'a@example.test', 'Admin']),
                  patch.object(local_launch.getpass, 'getpass', side_effect=['synthetic-pass-one', 'synthetic-pass-two']),
                  patch.object(local_launch, 'initialize') as initialize,
                  patch.object(local_launch, 'run') as run,
                  contextlib.redirect_stdout(output), contextlib.redirect_stderr(output)):
                self.assertEqual(local_launch.main(), 1)
                initialize.assert_not_called()
                run.assert_not_called()
                self.assertNotIn('synthetic-pass', output.getvalue())
                self.assertFalse(target.exists())

    def test_confirmed_first_run_passes_credentials_only_to_initializer(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'new workspace'
            output = io.StringIO()
            with (patch.object(sys, 'argv', ['launcher', '--workspace', str(target), '--no-browser']),
                  patch.object(local_launch, 'preflight', return_value='node'),
                  patch('builtins.input', side_effect=['YES', 'synthetic', 'Synthetic', 'a@example.test', 'Admin']),
                  patch.object(local_launch.getpass, 'getpass', return_value='synthetic-pass-123'),
                  patch.object(local_launch, 'initialize') as initialize,
                  patch.object(local_launch, 'run') as run,
                  contextlib.redirect_stdout(output), contextlib.redirect_stderr(output)):
                self.assertEqual(local_launch.main(), 0)
                initialize.assert_called_once_with(target, 'synthetic', 'Synthetic', 'a@example.test', 'Admin', 'synthetic-pass-123')
                run.assert_called_once_with(target, open_browser=False)
                self.assertNotIn('synthetic-pass-123', output.getvalue())


if __name__ == '__main__':
    unittest.main()
