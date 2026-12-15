"""Safety checks for the interactive backup wrapper; no real workspace is touched."""
import io
import unittest
from unittest.mock import patch

from scripts import local_backup


class LocalBackupPromptTests(unittest.TestCase):
    def test_cancellation_never_calls_backup(self):
        with (patch('builtins.input', side_effect=['B', '/source', '/destination', 'NO']),
              patch.object(local_backup, 'backup') as copy,
              patch('sys.stdout', new_callable=io.StringIO)):
            self.assertEqual(local_backup.main(), 0)
            copy.assert_not_called()

    def test_listening_service_blocks_copy_after_confirmation(self):
        with (patch('builtins.input', side_effect=['R', '/source', '/destination', 'YES']),
              patch.object(local_backup, '_refuse_running_services', side_effect=RuntimeError('port busy')),
              patch.object(local_backup, 'restore') as copy,
              patch('sys.stdout', new_callable=io.StringIO),
              patch('sys.stderr', new_callable=io.StringIO)):
            self.assertEqual(local_backup.main(), 1)
            copy.assert_not_called()

    def test_empty_destination_is_not_accepted(self):
        with (patch('builtins.input', side_effect=['B', '/source', '']),
              patch.object(local_backup, 'backup') as copy,
              patch('sys.stdout', new_callable=io.StringIO),
              patch('sys.stderr', new_callable=io.StringIO)):
            self.assertEqual(local_backup.main(), 1)
            copy.assert_not_called()


if __name__ == '__main__':
    unittest.main()
