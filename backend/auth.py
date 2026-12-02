"""Email accounts and revocable server-side sessions; no business data is stored here."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

PASSWORD_WORKERS = threading.BoundedSemaphore(2)
COOKIE_NAME = 'empresa_session'


def normalize_email(email):
    email = email.strip().casefold()
    if len(email) > 254 or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        raise ValueError('Introduce un correo electrónico válido.')
    return email


def _derive(password, salt):
    with PASSWORD_WORKERS:
        return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=2**17, r=8, p=1,
                              maxmem=256 * 1024 * 1024, dklen=32)


def hash_password(password):
    if not 12 <= len(password) <= 1024:
        raise ValueError('La contraseña debe tener entre 12 y 1024 caracteres.')
    salt = secrets.token_bytes(16)
    return f'scrypt${salt.hex()}${_derive(password, salt).hex()}'


def verify_password(password, stored):
    # An unknown email still pays the same hashing cost as a known email.
    if stored is None:
        _derive(password, b'\0' * 16)
        return False
    try:
        algorithm, salt, expected = stored.split('$')
        if algorithm != 'scrypt':
            return False
        return hmac.compare_digest(_derive(password, bytes.fromhex(salt)), bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False


class LoginRateLimited(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after


class AuthStore:
    def __init__(self, database, session_seconds=8 * 60 * 60):
        self.database = Path(database)
        self.session_seconds = session_seconds
        self._schema_lock = threading.Lock()
        self._ready = False
        self._attempt_lock = threading.Lock()
        self._attempts = {}

    @contextmanager
    def connect(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        try:
            with self._schema_lock:
                if not self._ready:
                    connection.executescript('''
                        CREATE TABLE IF NOT EXISTS users (
                            email TEXT PRIMARY KEY,
                            password_hash TEXT NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS sessions (
                            token_hash TEXT PRIMARY KEY,
                            email TEXT NOT NULL REFERENCES users(email) ON DELETE CASCADE,
                            expires_at REAL NOT NULL
                        );
                        CREATE INDEX IF NOT EXISTS sessions_email ON sessions(email);
                    ''')
                    self._ready = True
            with connection:
                yield connection
        finally:
            connection.close()

    def create_user(self, email, password):
        email = normalize_email(email)
        hashed = hash_password(password)
        try:
            with self.connect() as db:
                db.execute('INSERT INTO users(email, password_hash) VALUES (?, ?)', (email, hashed))
        except sqlite3.IntegrityError as exc:
            raise ValueError('Ya existe una cuenta con ese correo.') from exc
        return email

    def set_password(self, email, password):
        email = normalize_email(email)
        hashed = hash_password(password)
        with self.connect() as db:
            if not db.execute('UPDATE users SET password_hash = ? WHERE email = ?', (hashed, email)).rowcount:
                raise ValueError('No existe una cuenta con ese correo.')
            db.execute('DELETE FROM sessions WHERE email = ?', (email,))

    def delete_user(self, email):
        with self.connect() as db:
            if not db.execute('DELETE FROM users WHERE email = ?', (normalize_email(email),)).rowcount:
                raise ValueError('No existe una cuenta con ese correo.')

    def list_users(self):
        with self.connect() as db:
            return [row['email'] for row in db.execute('SELECT email FROM users ORDER BY email')]

    def check_login_limit(self, client, email):
        now = time.monotonic()
        keys = [('ip', client), ('email', email.strip().casefold())]
        with self._attempt_lock:
            self._attempts = {key: item for key, item in self._attempts.items() if now - item[0] < 60}
            for key in keys:
                start, count = self._attempts.get(key, (now, 0))
                if count >= 10:
                    raise LoginRateLimited(max(1, int(60 - (now - start)) + 1))
            for key in keys:
                start, count = self._attempts.get(key, (now, 0))
                self._attempts[key] = (start, count + 1)

    def authenticate(self, email, password):
        try:
            email = normalize_email(email)
        except ValueError:
            verify_password(password, None)
            return None
        with self.connect() as db:
            row = db.execute('SELECT password_hash FROM users WHERE email = ?', (email,)).fetchone()
        return email if verify_password(password, row['password_hash'] if row else None) else None

    def create_session(self, email):
        token = secrets.token_urlsafe(32)
        with self.connect() as db:
            db.execute('DELETE FROM sessions WHERE expires_at <= ?', (time.time(),))
            db.execute('INSERT INTO sessions(token_hash, email, expires_at) VALUES (?, ?, ?)',
                       (hashlib.sha256(token.encode()).hexdigest(), email, time.time() + self.session_seconds))
        return token

    def session_email(self, token):
        if not token or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
            return None
        with self.connect() as db:
            row = db.execute('SELECT email FROM sessions WHERE token_hash = ? AND expires_at > ?',
                             (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
        return row['email'] if row else None

    def end_session(self, token):
        if token:
            with self.connect() as db:
                db.execute('DELETE FROM sessions WHERE token_hash = ?', (hashlib.sha256(token.encode()).hexdigest(),))
