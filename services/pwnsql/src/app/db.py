import secrets
from contextlib import closing, contextmanager
from pathlib import Path

import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor

from app import pki

PASSWORD = (pki.PKI / "app.password").read_text().strip()
BOOTSTRAP = sql.SQL(Path(__file__).with_name("tenant.sql").read_text())

@contextmanager
def cursor(database="control", autocommit=False):
    with closing(psycopg2.connect(host="db", dbname=database, user="app", password=PASSWORD,
                 sslmode="verify-ca", sslrootcert=str(pki.PKI / "ca.crt"), cursor_factory=RealDictCursor,
                 options="-csearch_path=pg_catalog -cstatement_timeout=10000")) as conn:
        conn.autocommit = autocommit
        with conn.cursor() as cur:
            yield cur
        conn.commit()

def query(statement, *params, database="control"):
    with cursor(database) as cur:
        cur.execute(statement, params)
        if cur.description:
            return cur.fetchall()

def record(cur, tenant_id, cert):
    cn = cert.subject.get_attributes_for_oid(pki.NameOID.COMMON_NAME)[0].value
    cur.execute("INSERT INTO public.certificates(tenant_id, cn, serial) VALUES (%s, %s, %s)",
                (tenant_id, cn, str(cert.serial_number)))

def credentials(cur, user_id, name, hostname=None):
    cert, key = pki.issue(name, hostname)
    cur.execute("""INSERT INTO public.tenants(user_id, db_user, database, cert_pem, key_pem)
                   VALUES (%s, %s, %s, %s, %s) ON CONFLICT (user_id) DO UPDATE
                   SET cert_pem = excluded.cert_pem, key_pem = excluded.key_pem RETURNING id""",
                (user_id, name, name, cert.public_bytes(pki.PEM).decode(), key))
    record(cur, cur.fetchone()["id"], cert)
    return cert

def provision(username, password_hash):
    name = "t_" + secrets.token_hex(6)
    role = sql.Identifier(name)
    with cursor() as panel, cursor(autocommit=True) as admin:
        panel.execute("INSERT INTO public.users(username, password_hash) VALUES (%s, %s) RETURNING id",
                      (username, password_hash))
        user_id = panel.fetchone()["id"]
        credentials(panel, user_id, name)
        admin.execute(sql.SQL("CREATE ROLE {} LOGIN IN ROLE tenants").format(role))
        created = False
        try:
            admin.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(role, role))
            created = True
            with cursor(name) as tenant:
                tenant.execute(BOOTSTRAP.format(tenant=role))
        except Exception:
            if created:
                admin.execute(sql.SQL("DROP DATABASE {}").format(role))
            admin.execute(sql.SQL("DROP ROLE {}").format(role))
            raise
    return user_id

def rotate(tenant, hostname=None):
    with cursor(autocommit=True) as cur:
        cert = credentials(cur, tenant["user_id"], tenant["db_user"], hostname)
        cur.execute("UPDATE public.certificates SET revoked = now() WHERE tenant_id = %s AND serial <> %s",
                    (tenant["id"], str(cert.serial_number)))
        cur.execute("SELECT serial FROM public.certificates WHERE revoked IS NOT NULL")
        pki.revoke([int(row["serial"]) for row in cur.fetchall()])
        cur.execute("SELECT pg_reload_conf()")
    with cursor(tenant["database"]) as cur:
        cur.execute("INSERT INTO platform.audit_log(event) VALUES ('certificate rotated')")
