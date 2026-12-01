import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager

from .config import AUTH_DB


SESSION_COOKIE = 'workbench_session'
SESSION_SECONDS = 8 * 60 * 60
PASSWORD_ITERATIONS = 600_000


@contextmanager
def database():
    with closing(sqlite3.connect(AUTH_DB, timeout=5)) as connection, connection:
        yield connection


def initialize_auth():
    AUTH_DB.parent.mkdir(parents=True, exist_ok=True)
    with database() as connection:
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS account (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                username TEXT NOT NULL,
                salt BLOB NOT NULL,
                password_hash BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash BLOB PRIMARY KEY,
                expires_at INTEGER NOT NULL
            );
        ''')


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, PASSWORD_ITERATIONS)


def create_account(username, password):
    salt = secrets.token_bytes(16)
    with database() as connection:
        connection.execute(
            'INSERT INTO account VALUES (1, ?, ?, ?)',
            (username, salt, hash_password(password, salt)),
        )


def replace_account(username, password):
    salt = secrets.token_bytes(16)
    password_hash = hash_password(password, salt)
    with database() as connection:
        result = connection.execute(
            'UPDATE account SET username = ?, salt = ?, password_hash = ? WHERE id = 1',
            (username, salt, password_hash),
        )
        if not result.rowcount:
            raise LookupError('请先创建账号。')
        connection.execute('DELETE FROM sessions')


def create_session(username, password, previous_token):
    with database() as connection:
        account = connection.execute('SELECT username, salt, password_hash FROM account WHERE id = 1').fetchone()
    if account is None:
        return None
    saved_username, salt, expected_hash = account
    password_matches = hmac.compare_digest(hash_password(password, salt), expected_hash)
    if username != saved_username or not password_matches:
        return None
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with database() as connection:
        result = connection.execute(
            'INSERT INTO sessions SELECT ?, ? FROM account WHERE id = 1 AND password_hash = ?',
            (hash_token(token), now + SESSION_SECONDS, expected_hash),
        )
        if not result.rowcount:
            return None
        connection.execute('DELETE FROM sessions WHERE expires_at <= ?', (now,))
        if previous_token:
            connection.execute('DELETE FROM sessions WHERE token_hash = ?', (hash_token(previous_token),))
    return token


def hash_token(token):
    return hashlib.sha256(token.encode('utf-8')).digest()


def session_valid(token):
    if not token or len(token) != 43:
        return False
    with database() as connection:
        session = connection.execute(
            'SELECT 1 FROM sessions WHERE token_hash = ? AND expires_at > ?',
            (hash_token(token), int(time.time())),
        ).fetchone()
    return session is not None


def revoke_session(token):
    if token:
        with database() as connection:
            connection.execute('DELETE FROM sessions WHERE token_hash = ?', (hash_token(token),))
