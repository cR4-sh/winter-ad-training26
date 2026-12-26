#!/usr/bin/env -S python3
import json
import sys

from checklib import *
from checklib import status

import pwnsql_lib


class Checker(BaseChecker):
    vulns: int = 3
    timeout: int = 25
    uses_attack_data: bool = True

    def __init__(self, *args, **kwargs):
        super(Checker, self).__init__(*args, **kwargs)
        self.lib = pwnsql_lib.TestLib(self)

    def tenant(self, status):
        session = get_initialized_session()
        login, password = 'u' + rnd_string(12), rnd_password()
        self.lib.signup(session, login, password, status)
        return session, login, password, self.lib.credentials(session, status)

    def check(self):
        if not self.lib.ping():
            self.cquit(Status.DOWN, 'Panel did not respond')

        session, _, _, creds = self.tenant(Status.MUMBLE)
        with self.lib.cursor(creds) as cur:
            cur.execute('SELECT current_user')
            self.assert_eq(cur.fetchone()[0], creds.db_user, 'Connected as someone else')
        rows = self.lib.diagnostics(session, 'SELECT current_database() AS db')
        self.assert_(creds.db_user in rows, 'Diagnostics did not return the database name')

        self.lib.rotate(session)
        self.assert_eq(self.lib.connects(creds), 0, 'Revoked certificate is still accepted')
        creds = self.lib.credentials(session)
        with self.lib.cursor(creds) as cur:
            cur.execute('SELECT current_user')
            self.assert_eq(cur.fetchone()[0], creds.db_user, 'Rotated certificate does not work')
        self.cquit(Status.OK)

    def put(self, flag_id: str, flag: str, vuln: str):
        session, login, password, creds = self.tenant(Status.MUMBLE)
        with self.lib.cursor(creds) as cur:
            cur.execute('CREATE TABLE IF NOT EXISTS private.notes (id serial PRIMARY KEY, body text NOT NULL)')
            for body in (rnd_string(24), flag, rnd_string(24)):
                cur.execute('INSERT INTO private.notes (body) VALUES (%s)', (body,))
        self.cquit(Status.OK, json.dumps({'db_user': creds.db_user}, separators=(',', ':')),
                    f'{login}:{password}')

    def get(self, flag_id: str, flag: str, vuln: str):
        try:
            login, password = flag_id.split(':', 1)
        except ValueError:
            self.cquit(Status.CORRUPT, 'Malformed flag id')
        session = get_initialized_session()
        self.lib.signin(session, login, password, Status.CORRUPT)
        creds = self.lib.credentials(session, Status.CORRUPT)
        with self.lib.cursor(creds, Status.CORRUPT) as cur:
            cur.execute('SELECT 1 FROM private.notes WHERE body = %s', (flag,))
            found = cur.fetchone()
        self.assert_(found, 'Flag is gone', Status.CORRUPT)
        self.cquit(Status.OK)


if __name__ == '__main__':
    c = Checker(sys.argv[2])
    try:
        c.action(sys.argv[1], *sys.argv[3:])
    except c.get_check_finished_exception() as e:
        cquit(status.Status(c.status), c.public, c.private)
