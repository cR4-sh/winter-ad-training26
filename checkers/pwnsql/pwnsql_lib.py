import io
import os
import re
import tempfile
import zipfile
from contextlib import contextmanager

import checklib
import psycopg2
import requests
from checklib import BaseChecker

HTTP_PORT = 8000
DB_PORT = 5432


class Credentials:
    def __init__(self, directory, db_user):
        self.db_user = db_user
        self.cert = os.path.join(directory, 'cert.pem')
        self.key = os.path.join(directory, 'key.pem')
        self.ca = os.path.join(directory, 'ca.pem')


class TestLib:
    def __init__(self, checker: BaseChecker, http_port=HTTP_PORT, db_port=DB_PORT, host=None):
        self.c = checker
        self.host = host or self.c.host
        self.http_port, self.db_port = http_port, db_port

    @property
    def api_url(self):
        return f'http://{self.host}:{self.http_port}'

    def ping(self):
        try:
            requests.get(self.api_url, timeout=5)
            return 1
        except Exception:
            return 0

    def signup(self, session: requests.Session, username: str, password: str,
               status: checklib.Status = checklib.Status.MUMBLE):
        resp = session.post(f'{self.api_url}/register', data={'username': username, 'password': password},
                            allow_redirects=False, timeout=10)
        self.c.assert_eq(resp.status_code, 302, 'Failed to sign up', status=status)

    def signin(self, session: requests.Session, username: str, password: str,
               status: checklib.Status = checklib.Status.CORRUPT):
        resp = session.post(f'{self.api_url}/login', data={'username': username, 'password': password},
                            allow_redirects=False, timeout=10)
        self.c.assert_eq(resp.status_code, 302, 'Failed to sign in', status=status)

    def credentials(self, session: requests.Session, status: checklib.Status = checklib.Status.MUMBLE):
        resp = session.get(f'{self.api_url}/creds.zip', timeout=10)
        self.c.assert_eq(resp.status_code, 200, 'No credentials issued', status=status)
        directory = tempfile.mkdtemp(prefix='pwnsql-')
        with zipfile.ZipFile(io.BytesIO(resp.content)) as archive:
            archive.extractall(directory)
        os.chmod(os.path.join(directory, 'key.pem'), 0o600)
        with open(os.path.join(directory, 'README.txt')) as readme:
            db_user = re.search(r'postgresql://(t_[0-9a-f]{12})@', readme.read())
        self.c.assert_(db_user, 'Credentials without a database user', status=status)
        return Credentials(directory, db_user.group(1))

    def rotate(self, session: requests.Session, status: checklib.Status = checklib.Status.MUMBLE):
        resp = session.post(f'{self.api_url}/rotate', allow_redirects=False, timeout=10)
        self.c.assert_eq(resp.status_code, 302, 'Certificate rotation failed', status=status)

    def diagnostics(self, session: requests.Session, sql: str, status: checklib.Status = checklib.Status.MUMBLE):
        resp = session.post(f'{self.api_url}/diagnostics', data={'sql': sql},
                            headers={'Accept': 'application/json'}, timeout=10)
        self.c.assert_eq(resp.status_code, 200, 'Diagnostics query failed', status=status)
        return resp.text

    def connects(self, creds: Credentials):
        conn = self._open(creds)
        if conn is None:
            return 0
        conn.close()
        return 1

    @contextmanager
    def cursor(self, creds: Credentials, status: checklib.Status = checklib.Status.DOWN):
        conn = self._open(creds)
        if conn is None:
            self.c.cquit(status, 'Certificate login failed')
        try:
            with conn.cursor() as cur:
                yield cur
        finally:
            conn.close()

    def _open(self, creds: Credentials):
        try:
            conn = psycopg2.connect(host=self.host, port=self.db_port, dbname=creds.db_user, user=creds.db_user,
                                    sslmode='verify-ca', sslrootcert=creds.ca, sslcert=creds.cert,
                                    sslkey=creds.key, connect_timeout=10)
        except psycopg2.OperationalError:
            return None
        conn.autocommit = True
        return conn
