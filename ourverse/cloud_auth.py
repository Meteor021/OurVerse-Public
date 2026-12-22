"""Cloud-only users and opaque sessions; separate from domain people and agent token."""
from __future__ import annotations
import argparse
import contextlib
import getpass
import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from pathlib import Path


class Auth:
    lifetime = 7 * 86400

    def __init__(self, root):
        self.path = Path(root) / '.cloud-auth.sqlite3'
        if not self.path.exists():
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        with self.connection() as c:
            c.executescript('''
                CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, salt TEXT NOT NULL, digest TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, name TEXT NOT NULL,
                    csrf TEXT NOT NULL, expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS captures(id TEXT PRIMARY KEY, name TEXT NOT NULL,
                    digest TEXT NOT NULL, memory_id TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0);
            ''')

    @contextlib.contextmanager
    def connection(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    @staticmethod
    def password_digest(password, salt):
        return hashlib.scrypt(password.encode('utf-8'), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()

    def set_user(self, name, password, *, rename_from=None):
        if not name or len(name) > 80 or len(password) < 8 or len(password) > 256:
            raise ValueError('用户名为 1—80 字符，密码需 8—256 字符。')
        salt = secrets.token_hex(16)
        digest = self.password_digest(password, salt)
        with self.connection() as c:
            if rename_from and rename_from != name:
                c.execute('BEGIN IMMEDIATE')
                if not c.execute('SELECT 1 FROM users WHERE name=?', (rename_from,)).fetchone():
                    raise ValueError('原用户名不存在。')
                if c.execute('SELECT 1 FROM users WHERE name=?', (name,)).fetchone():
                    raise ValueError('新用户名已存在。')
                c.execute('UPDATE users SET name=? WHERE name=?', (name, rename_from))
                c.execute('UPDATE captures SET name=? WHERE name=?', (name, rename_from))
                c.execute('DELETE FROM sessions WHERE name=?', (rename_from,))
            c.execute('INSERT INTO users VALUES (?,?,?) ON CONFLICT(name) DO UPDATE SET salt=excluded.salt,digest=excluded.digest', (name, salt, digest))
            c.execute('DELETE FROM sessions WHERE name=?', (name,))

    def delete_user(self, name):
        with self.connection() as c:
            c.execute('DELETE FROM sessions WHERE name=?', (name,))
            c.execute('DELETE FROM users WHERE name=?', (name,))

    def login(self, name, password):
        with self.connection() as c:
            row = c.execute('SELECT * FROM users WHERE name=?', (name,)).fetchone()
        salt = row['salt'] if row else '00' * 16
        computed = self.password_digest(password, salt)
        if not row or not hmac.compare_digest(computed, row['digest']):
            return None
        token, csrf = secrets.token_urlsafe(36), secrets.token_urlsafe(24)
        with self.connection() as c:
            c.execute('DELETE FROM sessions WHERE expires<?', (time.time(),))
            c.execute('INSERT INTO sessions VALUES (?,?,?,?)', (hashlib.sha256(token.encode()).hexdigest(), name, csrf, time.time() + self.lifetime))
        return token, csrf

    def session(self, token):
        if not token or len(token) > 256:
            return None
        with self.connection() as c:
            row = c.execute('SELECT s.* FROM sessions s JOIN users u ON u.name=s.name WHERE token_hash=? AND expires>?',
                            (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
        return dict(row) if row else None

    def logout(self, token):
        with self.connection() as c:
            c.execute('DELETE FROM sessions WHERE token_hash=?', (hashlib.sha256(token.encode()).hexdigest(),))


def main():
    p = argparse.ArgumentParser(description='Local cloud-account administration; never prints passwords.')
    p.add_argument('--root', required=True)
    p.add_argument('--user', required=True)
    p.add_argument('--delete', action='store_true')
    p.add_argument('--rename-from', help='Rename an existing account while setting its new password.')
    p.add_argument('--password-file', help='A protected UTF-8 password file; otherwise prompt without echo.')
    args = p.parse_args()
    root = Path(args.root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    auth = Auth(root)
    if args.delete:
        auth.delete_user(args.user)
    else:
        password = Path(args.password_file).read_text(encoding='utf-8').strip() if args.password_file else getpass.getpass('Password (8+ characters): ')
        auth.set_user(args.user, password, rename_from=args.rename_from)
    print('Cloud account updated; previous sessions revoked.')


if __name__ == '__main__':
    main()
