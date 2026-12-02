import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import manage_users
from backend.auth import AuthStore


class ManageUsersTests(unittest.TestCase):
    def test_create_list_password_reset_and_delete_from_local_command(self):
        with tempfile.TemporaryDirectory() as directory, patch('manage_users.AUTH_DB_PATH', Path(directory) / 'auth.sqlite3'):
            def run(arguments, passwords=(), confirmation='ELIMINAR'):
                output = io.StringIO()
                with patch('sys.argv', ['manage_users.py', *arguments]), patch('sys.stdin.isatty', return_value=True), patch('getpass.getpass', side_effect=passwords), patch('builtins.input', return_value=confirmation), patch('sys.stdout', output):
                    result = manage_users.main()
                self.assertNotIn('Local-command-password-123!', output.getvalue())
                return result, output.getvalue()
            password = 'Local-command-password-123!'
            self.assertEqual(run(['create', 'cuenta@example.com'], [password, password])[0], 0)
            self.assertIn('cuenta@example.com', run(['list'])[1])
            store = AuthStore(Path(directory) / 'auth.sqlite3')
            token = store.create_session('cuenta@example.com')
            new_password = 'Changed-command-password-123!'
            self.assertEqual(run(['password', 'cuenta@example.com'], [new_password, new_password])[0], 0)
            self.assertIsNone(store.session_email(token))
            self.assertEqual(store.authenticate('cuenta@example.com', new_password), 'cuenta@example.com')
            self.assertEqual(run(['delete', 'cuenta@example.com'], confirmation='no')[0], 0)
            self.assertEqual(len(store.list_users()), 1)
            self.assertEqual(run(['delete', 'cuenta@example.com'])[0], 0)
            self.assertEqual(store.list_users(), [])


if __name__ == '__main__':
    unittest.main()
