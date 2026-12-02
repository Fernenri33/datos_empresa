import hashlib
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import app
from backend.auth import AuthStore, COOKIE_NAME, verify_password


class AuthTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = AuthStore(Path(directory.name) / 'auth.sqlite3')
        self.store.create_user('Persona@example.com', 'Password-for-test-123!')
        state_patch = patch.object(app.state, 'auth_store', self.store)
        state_patch.start()
        self.addCleanup(state_patch.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def login(self, email='persona@example.com', password='Password-for-test-123!'):
        return self.client.post('/api/auth/login', json={'email':email, 'password':password})

    def test_anonymous_access_is_denied_for_all_private_routes(self):
        self.assertEqual(self.client.get('/', follow_redirects=False).status_code, 303)
        for route in ['/api/auth/me', '/api/download-pdf?file=a.pdf', '/files/a.pdf',
                      '/static/index.html', '/static/charts.js', '/static/account.js',
                      '/static/ejemplos/ventas.csv', '/docs', '/openapi.json', '/redoc']:
            with self.subTest(route=route):
                self.assertEqual(self.client.get(route, follow_redirects=False).status_code, 401)
        for route in ['/api/upload', '/api/analyze', '/api/export-pdf', '/api/auth/logout']:
            self.assertEqual(self.client.post(route, json={}).status_code, 401)
        for route in ['/login', '/static/login.js', '/static/styles.css', '/health']:
            self.assertEqual(self.client.get(route).status_code, 200)

    def test_login_normalizes_email_and_enables_dashboard_and_api(self):
        response = self.login('  PERSONA@EXAMPLE.COM  ')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me').json(), {'email':'persona@example.com'})
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/static/index.html').status_code, 200)
        self.assertEqual(self.client.get('/login', follow_redirects=False).status_code, 303)
        cookie = response.headers['set-cookie'].lower()
        self.assertIn('httponly', cookie)
        self.assertIn('samesite=strict', cookie)
        self.assertIn('max-age=28800', cookie)
        self.assertEqual(response.headers['cache-control'], 'no-store')

    def test_invalid_credentials_have_the_same_generic_error(self):
        wrong = self.login(password='Incorrect-password')
        unknown = self.login(email='unknown@example.com')
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(unknown.json(), wrong.json())
        self.assertNotIn(COOKIE_NAME, self.client.cookies)

    def test_logout_revokes_token_even_if_replayed(self):
        self.login()
        token = self.client.cookies.get(COOKIE_NAME)
        self.assertEqual(self.client.post('/api/auth/logout').status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        self.client.cookies.set(COOKIE_NAME, token)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_expired_tampered_and_forged_tokens_are_rejected(self):
        self.login()
        token = self.client.cookies.get(COOKIE_NAME)
        with self.store.connect() as db:
            db.execute('UPDATE sessions SET expires_at = ?', (time.time() - 1,))
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        for invalid in [token[:-1] + ('a' if token[-1] != 'a' else 'b'), 'admin', 'a' * 43]:
            self.client.cookies.clear()
            self.client.cookies.set(COOKIE_NAME, invalid)
            self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_password_change_and_user_removal_revoke_sessions(self):
        self.login()
        self.store.set_password('persona@example.com', 'New-password-for-test-123!')
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(self.login(password='New-password-for-test-123!').status_code, 200)
        self.store.delete_user('persona@example.com')
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_multiple_accounts_have_equal_access_and_independent_sessions(self):
        self.store.create_user('second@example.com', 'Another-password-123!')
        self.login()
        first_token = self.client.cookies.get(COOKIE_NAME)
        other = TestClient(app)
        self.addCleanup(other.close)
        self.assertEqual(other.post('/api/auth/login', json={'email':'second@example.com', 'password':'Another-password-123!'}).status_code, 200)
        self.assertNotEqual(first_token, other.cookies.get(COOKIE_NAME))
        self.assertEqual(other.get('/api/auth/me').json()['email'], 'second@example.com')
        other.post('/api/auth/logout')
        self.assertEqual(self.client.get('/api/auth/me').status_code, 200)

    def test_passwords_and_session_tokens_are_not_saved_in_plaintext(self):
        self.login()
        token = self.client.cookies.get(COOKIE_NAME)
        with self.store.connect() as db:
            user = db.execute('SELECT * FROM users').fetchone()
            session = db.execute('SELECT * FROM sessions').fetchone()
            self.assertEqual(set(user.keys()), {'email', 'password_hash'})
            self.assertNotEqual(user['password_hash'], 'Password-for-test-123!')
            self.assertTrue(verify_password('Password-for-test-123!', user['password_hash']))
            self.assertEqual(session['token_hash'], hashlib.sha256(token.encode()).hexdigest())
            self.assertNotIn(token, str(dict(session)))

    def test_cross_site_login_and_authenticated_actions_are_rejected(self):
        body = {'email':'persona@example.com', 'password':'Password-for-test-123!'}
        self.assertEqual(self.client.post('/api/auth/login', json=body, headers={'Origin':'https://attacker.example'}).status_code, 403)
        self.login()
        self.assertEqual(self.client.post('/api/auth/logout', headers={'Sec-Fetch-Site':'cross-site'}).status_code, 403)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 200)
        self.assertEqual(self.client.post('/api/auth/logout', headers={'Origin':'http://testserver'}).status_code, 200)

    def test_login_rate_limit_and_secure_cookie_setting(self):
        with patch('backend.app.AUTH_COOKIE_SECURE', True):
            self.assertIn('Secure', self.login().headers['set-cookie'])
        # Exhaust the limiter without repeatedly running the expensive password hash.
        for _ in range(9):
            self.store.check_login_limit('testclient', 'persona@example.com')
        response = self.login()
        self.assertEqual(response.status_code, 429)
        self.assertIn('retry-after', response.headers)

    def test_account_creation_validation_and_duplicates(self):
        with self.assertRaises(ValueError):
            self.store.create_user('invalid-email', 'Good-password-123!')
        with self.assertRaises(ValueError):
            self.store.create_user('new@example.com', 'short')
        with self.assertRaises(ValueError):
            self.store.create_user('PERSONA@example.com', 'Good-password-123!')
        self.assertEqual(self.store.list_users(), ['persona@example.com'])


if __name__ == '__main__':
    unittest.main()
