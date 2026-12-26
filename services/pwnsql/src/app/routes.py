import re
from io import BytesIO
from urllib.parse import urlsplit
from zipfile import ZipFile, ZipInfo

from cryptography import x509
from cryptography.x509.oid import NameOID
from flask import Blueprint, Response, flash, g, redirect, render_template, request, send_file, session
from psycopg2 import Error, errors
from werkzeug.security import check_password_hash, generate_password_hash

from app import db, pki

pages = Blueprint("pages", __name__)
DB_PORT = 5432

@pages.before_request
def load_tenant():
    if request.endpoint in {"pages.index", "pages.auth", "pages.logout"}:
        return
    rows = db.query("SELECT * FROM public.tenants WHERE user_id = %s", session.get("user_id"))
    if not rows:
        session.clear()
        return redirect("/login")
    g.tenant = rows[0]

@pages.get("/")
def index():
    count = db.query("SELECT count(*) FROM public.tenants")[0]["count"]
    return render_template("index.html", count=count)

@pages.route("/login", methods=["GET", "POST"])
@pages.route("/register", methods=["GET", "POST"])
def auth():
    register = request.path == "/register"
    if request.method == "POST":
        username, password = request.form["username"], request.form["password"]
        if not re.fullmatch(r"[A-Za-z0-9_]{3,32}", username) or len(password) < 6:
            flash("Use 3–32 letters, digits or underscores and a password of at least 6 characters.")
        elif register:
            try:
                session["user_id"] = db.provision(username, generate_password_hash(password))
                return redirect("/dashboard")
            except errors.UniqueViolation:
                flash("That username is taken.")
        else:
            users = db.query("SELECT * FROM public.users WHERE username = %s", username)
            if users and check_password_hash(users[0]["password_hash"], password):
                session["user_id"] = users[0]["id"]
                return redirect("/dashboard")
            flash("Incorrect username or password.")
    return render_template("auth.html", register=register)

@pages.get("/logout")
def logout():
    session.clear()
    return redirect("/")

def certificate_name(t):
    cert = x509.load_pem_x509_certificate(t["cert_pem"].encode())
    return cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value

def panel_host():
    return urlsplit(request.host_url).hostname

def connection_uri(t):
    return (f"postgresql://{t['db_user']}@{panel_host()}:{DB_PORT}/{t['database']}"
            "?sslmode=verify-ca&sslrootcert=ca.pem&sslcert=cert.pem&sslkey=key.pem")

@pages.get("/dashboard")
def dashboard(result=None):
    t = g.tenant
    return render_template("dashboard.html", result=result, uri=connection_uri(t))

@pages.get("/creds.zip")
def download():
    t = g.tenant
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        z.writestr("cert.pem", t["cert_pem"])
        key = ZipInfo("key.pem")
        key.external_attr = 0o600 << 16
        z.writestr(key, t["key_pem"])
        z.writestr("ca.pem", pki.CA_PEM)
        z.writestr("README.txt", f'unzip creds.zip\npsql "{connection_uri(t)}"\n')
    archive.seek(0)
    response = send_file(archive, download_name="creds.zip", as_attachment=True)
    response.cache_control.no_store = True
    return response

@pages.post("/rotate")
def rotate():
    hostname = request.form.get("hostname", "").strip().lower() or None
    try:
        if hostname:
            pki.check_hostname(hostname)
        db.rotate(g.tenant, hostname)
        g.tenant = db.query("SELECT * FROM public.tenants WHERE id = %s", g.tenant["id"])[0]
    except ValueError as exc:
        flash(str(exc))
    else:
        flash(f"New certificate issued for {certificate_name(g.tenant)}; every previous one is revoked.")
    return redirect("/dashboard")

@pages.post("/diagnostics")
def diagnostics():
    html = "text/html" in request.headers.get("Accept", "")
    try:
        rows = db.query("SELECT platform.tenant_query(%s, %s) AS line", g.tenant["database"], request.form["sql"])
    except Error as exc:
        message = exc.diag.message_primary or "Query failed."
        return (dashboard(message) if html else {"error": message}), 400
    result = "\n".join(row["line"] for row in rows)
    if html:
        return dashboard(result or "No rows.")
    return Response(result, mimetype="application/x-ndjson")
