"""Control web UI and private API. Public vehicle payloads stay independent."""

import hashlib
import re
import secrets
import sqlite3
import time
from pathlib import Path

from flask import Blueprint, abort, current_app, g, jsonify, render_template, request
from werkzeug.security import check_password_hash, generate_password_hash

panel = Blueprint("control", __name__, static_folder="static", static_url_path="/control/assets",
                  template_folder="templates")
TTL = 8 * 3600
COOKIE = "zentryx_session"
DUMMY = generate_password_hash(secrets.token_hex(24))


def connect(path):
    db = sqlite3.connect(path, timeout=8)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def install(
    app,
    path,
    vehicle_exists,
    *,
    local_setup=False,
    secure=True,
    alert_create=None,
    alert_resolve=None,
):
    from .shifts import SCHEMA

    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    try:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users(
                id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL, password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin','viewer')));
            CREATE TABLE IF NOT EXISTS sessions(
                digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
                expires INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS attempts(ip TEXT NOT NULL, at INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS assignments(
                vehicle_id TEXT PRIMARY KEY, folio TEXT NOT NULL UNIQUE,
                operator TEXT NOT NULL, updated_by INTEGER NOT NULL REFERENCES users(id),
                updated_at INTEGER NOT NULL, version TEXT NOT NULL);
        """)
        db.executescript(SCHEMA)
    finally:
        db.close()
    app.config.update(
        CONTROL_DB=path,
        CONTROL_EXISTS=vehicle_exists,
        CONTROL_SETUP=local_setup,
        CONTROL_SECURE=secure,
        CONTROL_ALERT_CREATE=alert_create,
        CONTROL_ALERT_RESOLVE=alert_resolve,
    )
    app.register_blueprint(panel)
    app.teardown_appcontext(close_db)


def close_db(error):
    db = g.pop("control_db", None)
    if db is not None:
        db.close()


def database():
    if "control_db" not in g:
        g.control_db = connect(current_app.config["CONTROL_DB"])
    return g.control_db


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def setup_allowed():
    return (current_app.config["CONTROL_SETUP"] and request.remote_addr == "127.0.0.1"
            and request.host.split(":")[0] in {"localhost", "127.0.0.1"}
            and not database().execute("SELECT 1 FROM users LIMIT 1").fetchone())


@panel.before_request
def check_access():
    if request.endpoint == "control.static":
        return
    if request.method not in ("GET", "HEAD"):
        request.max_content_length = 4096
        if not request.is_json or request.headers.get("Sec-Fetch-Site") == "cross-site":
            abort(403)
        if request.origin and request.origin != request.host_url.rstrip("/"):
            abort(403)
        if not isinstance(request.get_json(silent=True), dict):
            abort(400)
    if request.endpoint in ("control.login", "control.setup", "control.token",
                            "control.start_shift", "control.current_shift", "control.end_shift",
                            "control.report_sos"):
        # Driver endpoints check a separate bearer and can never issue panel credentials.
        return
    token = request.cookies.get(COOKIE, "")
    if "Authorization" in request.headers:
        scheme, _, value = request.headers["Authorization"].partition(" ")
        token = value if scheme.lower() == "bearer" else ""
    g.session_hash = digest(token)
    g.user = database().execute("""
        SELECT id,username,display_name,role FROM users JOIN sessions ON users.id=sessions.user_id
        WHERE digest=? AND expires>?
    """, (g.session_hash, time.time())).fetchone() if token else None
    if not g.user and request.endpoint == "transit":
        from .shifts import active_driver

        active_driver()
        return
    if not g.user and request.endpoint != "control.index":
        abort(401)


@panel.after_request
def headers(response):
    response.headers.update({
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https://tile.openstreetmap.org; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'; object-src 'none'",
    })
    return response


@panel.route("/")
def index():
    if g.user:
        return render_template("map.html", user=g.user)
    return render_template("login.html", setup=setup_allowed())


def field(key, limit=80):
    value = request.json.get(key)
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit or not value.isprintable():
        abort(400)
    return value.strip()


def create_user(first):
    db = database()
    name = field("display_name")
    username = field("username", 40)
    password = request.json.get("password")
    role = "admin" if first else field("role")
    if (not re.fullmatch(r"[a-zA-Z0-9_.@-]{3,40}", username)
            or role not in ("admin", "viewer")
            or not isinstance(password, str) or not 12 <= len(password) <= 256):
        abort(400)
    hashed = generate_password_hash(password, method="scrypt")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if first and not setup_allowed():
                abort(403)
            db.execute("INSERT INTO users(username,display_name,password_hash,role) VALUES(?,?,?,?)",
                       (username, name, hashed, role))
    except sqlite3.IntegrityError:
        return {"error": "Usuario ocupado"}, 409
    return {"username": username}, 201


@panel.post("/v1/control/setup")
def setup():
    if not setup_allowed():
        abort(403)
    return create_user(True)


@panel.post("/v1/control/users")
def users():
    if g.user["role"] != "admin":
        abort(403)
    return create_user(False)


def sign_in(browser):
    db = database()
    now = int(time.time())
    username = field("username", 40)
    password = request.json.get("password")
    if not isinstance(password, str) or len(password) > 256:
        abort(400)
    with db:
        db.execute("DELETE FROM attempts WHERE at<=?", (now-300,))
        count = db.execute("SELECT count(*) FROM attempts WHERE ip=?", (request.remote_addr,))
        if count.fetchone()[0] >= 10:
            abort(429)
        attempt = db.execute("INSERT INTO attempts VALUES(?,?)", (request.remote_addr, now)).lastrowid
    user = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if not check_password_hash(user["password_hash"] if user else DUMMY, password) or not user:
        abort(401)
    secret = secrets.token_urlsafe(32)
    with db:
        db.execute("DELETE FROM attempts WHERE rowid=?", (attempt,))
        db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
        db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(secret), user["id"], now+TTL))
    if not browser:
        return {"access_token": secret, "token_type": "Bearer", "expires_in": TTL}
    response = jsonify(username=user["username"])
    response.set_cookie(COOKIE, secret, httponly=True, samesite="Strict",
                        secure=current_app.config["CONTROL_SECURE"], max_age=TTL)
    return response


@panel.post("/v1/control/login")
def login():
    return sign_in(True)


@panel.post("/v1/control/token")
def token():
    return sign_in(False)


@panel.post("/v1/control/logout")
def logout():
    with database() as db:
        db.execute("DELETE FROM sessions WHERE digest=?", (g.session_hash,))
    response = jsonify(ok=True)
    response.delete_cookie(COOKIE)
    return response


@panel.route("/v1/control/vehicles/<vehicle_id>/assignment", methods=["GET", "PUT", "DELETE"])
def assignment(vehicle_id):
    from .shifts import busy, expire

    db = database()
    if request.method == "GET":
        row = db.execute("SELECT vehicle_id,folio,operator,updated_at,version FROM assignments "
                         "WHERE vehicle_id=?", (vehicle_id,)).fetchone()
        return {"assignment": dict(row) if row else None}
    if g.user["role"] != "admin":
        abort(403)
    if not current_app.config["CONTROL_EXISTS"](vehicle_id):
        abort(404)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            expire(db, int(time.time()))
            proposed = None if request.method == "DELETE" else field("folio", 40).upper()
            if busy(db, vehicle_id, proposed):
                return {"error": "Finaliza el turno activo antes de cambiar la asignación."}, 409
            row = db.execute("SELECT version FROM assignments WHERE vehicle_id=?", (vehicle_id,)).fetchone()
            if request.json.get("version") != (row["version"] if row else None):
                return {"error": "La asignación cambió. Vuelve a abrir la unidad."}, 409
            if request.method == "DELETE":
                db.execute("DELETE FROM assignments WHERE vehicle_id=?", (vehicle_id,))
            else:
                folio = proposed
                if not re.fullmatch(r"[A-Z0-9_-]+", folio):
                    abort(400)
                db.execute("""
                    INSERT INTO assignments VALUES(?,?,?,?,?,?)
                    ON CONFLICT(vehicle_id) DO UPDATE SET folio=excluded.folio,
                    operator=excluded.operator, updated_by=excluded.updated_by,
                    updated_at=excluded.updated_at, version=excluded.version
                """, (vehicle_id, folio, field("operator"), g.user["id"], int(time.time()),
                      secrets.token_hex(12)))
            db.execute("DELETE FROM shift_codes WHERE vehicle_id=? OR folio=?", (vehicle_id, proposed))
    except sqlite3.IntegrityError:
        return {"error": "El folio ya está asignado a otra unidad."}, 409
    return {"ok": True}
