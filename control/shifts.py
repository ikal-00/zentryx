"""Driver access codes and shift history, separate from administrative sessions."""

import re
import secrets
import sqlite3
import time

from flask import abort, current_app, g, request

from . import database, digest, field, panel

SCHEMA = """
CREATE TABLE IF NOT EXISTS shift_codes(
    vehicle_id TEXT PRIMARY KEY, folio TEXT NOT NULL, operator TEXT NOT NULL,
    plate TEXT NOT NULL, code_hash TEXT UNIQUE NOT NULL, expires INTEGER NOT NULL,
    issuer INTEGER NOT NULL REFERENCES users(id));
CREATE TABLE IF NOT EXISTS shifts(
    id INTEGER PRIMARY KEY, vehicle_id TEXT NOT NULL, folio TEXT NOT NULL,
    operator TEXT NOT NULL, plate TEXT NOT NULL, started INTEGER NOT NULL,
    ended INTEGER, reason TEXT, issuer INTEGER NOT NULL REFERENCES users(id),
    token_hash TEXT UNIQUE NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS active_unit ON shifts(vehicle_id) WHERE ended IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS active_operator ON shifts(folio) WHERE ended IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS active_plate ON shifts(plate) WHERE ended IS NULL;
CREATE TABLE IF NOT EXISTS sos_alerts(
    id INTEGER PRIMARY KEY, shift_id INTEGER NOT NULL REFERENCES shifts(id),
    vehicle_id TEXT NOT NULL, folio TEXT NOT NULL, operator TEXT NOT NULL,
    plate TEXT NOT NULL, lat REAL, lon REAL, station TEXT NOT NULL,
    trigger_method TEXT NOT NULL, created_at INTEGER NOT NULL,
    resolved_at INTEGER, resolved_by INTEGER REFERENCES users(id));
"""
SHIFT_SECONDS = 8 * 3600
PUBLIC_FIELDS = "id,vehicle_id,folio,operator,plate,started,ended,reason"
SOS_FIELDS = (
    "id,shift_id,vehicle_id,folio,operator,plate,lat,lon,station,"
    "trigger_method,created_at,resolved_at,resolved_by"
)


def expire(db, now):
    db.execute("UPDATE shifts SET ended=started+?, reason='expired' "
               "WHERE ended IS NULL AND started<=?", (SHIFT_SECONDS, now-SHIFT_SECONDS))
    db.execute("DELETE FROM shift_codes WHERE expires<=?", (now,))


def busy(db, vehicle_id, folio):
    return db.execute("SELECT 1 FROM shifts WHERE ended IS NULL "
                      "AND (vehicle_id=? OR folio=?)", (vehicle_id, folio)).fetchone()


def require_admin():
    if g.user["role"] != "admin":
        abort(403)


@panel.post("/v1/control/vehicles/<vehicle_id>/code")
def issue_code(vehicle_id):
    require_admin()
    folio = field("folio", 40).upper()
    plate = field("plate", 16).upper()
    operator = field("operator")
    if not re.fullmatch(r"[A-Z0-9_-]+", folio) or not re.fullmatch(r"[A-Z0-9-]{3,16}", plate):
        abort(400)
    if not current_app.config["CONTROL_EXISTS"](vehicle_id):
        abort(404)
    code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(10))
    now = int(time.time())
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        expire(db, now)
        assigned = db.execute("SELECT * FROM assignments WHERE vehicle_id=? OR folio=?",
                              (vehicle_id, folio)).fetchall()
        if any((a["vehicle_id"], a["folio"], a["operator"]) != (vehicle_id, folio, operator)
               for a in assigned):
            return {"error": "Revisa la asignación manual de la unidad y del folio."}, 409
        if busy(db, vehicle_id, folio) or db.execute(
            "SELECT 1 FROM shifts WHERE plate=? AND ended IS NULL", (plate,)
        ).fetchone():
            return {"error": "La unidad, el folio o la placa ya tienen turno activo."}, 409
        db.execute("DELETE FROM shift_codes WHERE vehicle_id=? OR folio=? OR plate=?",
                   (vehicle_id, folio, plate))
        db.execute("INSERT INTO shift_codes VALUES(?,?,?,?,?,?,?)",
                   (vehicle_id, folio, operator, plate, digest(code), now+900, g.user["id"]))
    return {"code": code, "expires": now+900}, 201


def driver_digest():
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not re.fullmatch(r"[a-f0-9]{64}", token):
        abort(401)
    return digest(token)


def active_driver():
    row = database().execute(
        f"SELECT {PUBLIC_FIELDS} FROM shifts WHERE token_hash=? AND ended IS NULL AND started>?",
        (driver_digest(), time.time()-SHIFT_SECONDS),
    ).fetchone()
    if not row:
        abort(401)
    return dict(row)


@panel.post("/v1/driver/shifts")
def start_shift():
    # The app generates a fresh random bearer for each attempt. A lost response
    # can be retried with that same bearer without consuming a second code.
    token_hash = driver_digest()
    folio = field("folio", 40).upper()
    code_hash = digest(field("code", 12).upper())
    try:
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            expire(db, now)
            prior = db.execute("SELECT folio,ended FROM shifts WHERE token_hash=?",
                               (token_hash,)).fetchone()
            if prior:
                if prior["ended"] is not None or prior["folio"] != folio:
                    abort(401)
                return active_driver()
            code = db.execute("SELECT * FROM shift_codes WHERE code_hash=? AND folio=?",
                              (code_hash, folio)).fetchone()
            if not code:
                abort(401)
            db.execute("""INSERT INTO shifts(vehicle_id,folio,operator,plate,started,issuer,token_hash)
                          VALUES(?,?,?,?,?,?,?)""",
                       (code["vehicle_id"], folio, code["operator"], code["plate"], now,
                        code["issuer"], token_hash))
            db.execute("DELETE FROM shift_codes WHERE code_hash=?", (code_hash,))
            return active_driver(), 201
    except sqlite3.IntegrityError:
        abort(409)


@panel.get("/v1/driver/shift")
def current_shift():
    return active_driver()


@panel.post("/v1/driver/shift/end")
def end_shift():
    with database() as db:
        now = int(time.time())
        expire(db, now)
        db.execute("UPDATE shifts SET ended=?,reason='driver' WHERE token_hash=? AND ended IS NULL",
                   (now, driver_digest()))
        if not db.execute("SELECT 1 FROM shifts WHERE token_hash=?", (driver_digest(),)).fetchone():
            abort(401)
    return {"ok": True}


@panel.get("/v1/control/shifts")
def list_shifts():
    with database() as db:
        expire(db, int(time.time()))
        active = db.execute(f"SELECT {PUBLIC_FIELDS} FROM shifts WHERE ended IS NULL ORDER BY id DESC")
        result = [dict(row) for row in active]
        if request.args.get("history") == "1":
            recent = db.execute(f"SELECT {PUBLIC_FIELDS} FROM shifts WHERE ended IS NOT NULL "
                                "ORDER BY ended DESC, id DESC LIMIT 50")
            result.extend(dict(row) for row in recent)
    return {"shifts": result}


@panel.post("/v1/control/shifts/<int:shift_id>/end")
def end_from_panel(shift_id):
    require_admin()
    with database() as db:
        now = int(time.time())
        expire(db, now)
        db.execute("UPDATE shifts SET ended=?,reason='admin' WHERE id=? AND ended IS NULL",
                   (now, shift_id))
    return {"ok": True}


@panel.post("/v1/driver/sos")
def report_sos():
    driver = active_driver()
    payload = request.json
    lat = payload.get("lat")
    lon = payload.get("lon")
    if lat is not None:
        if isinstance(lat, bool) or not isinstance(lat, (int, float)) or not -90 <= lat <= 90:
            abort(400)
        lat = float(lat)
    if lon is not None:
        if isinstance(lon, bool) or not isinstance(lon, (int, float)) or not -180 <= lon <= 180:
            abort(400)
        lon = float(lon)
    raw_station = payload.get("station", "Corredor L2")
    if not isinstance(raw_station, str) or not raw_station.isprintable() or len(raw_station) > 100:
        abort(400)
    station = raw_station.strip() or "Corredor L2"
    method = payload.get("trigger_method", "hold_3s")
    if not isinstance(method, str) or not method.isprintable() or not 1 <= len(method.strip()) <= 40:
        abort(400)
    method = method.strip()
    now = int(time.time())
    with database() as db:
        cursor = db.execute(
            """INSERT INTO sos_alerts(
                shift_id, vehicle_id, folio, operator, plate, lat, lon,
                station, trigger_method, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                driver["id"],
                driver["vehicle_id"],
                driver["folio"],
                driver["operator"],
                driver["plate"],
                lat,
                lon,
                station,
                method,
                now,
            ),
        )
        row = db.execute(
            f"SELECT {SOS_FIELDS} FROM sos_alerts WHERE id=?",
            (cursor.lastrowid,),
        ).fetchone()
    return {"sos": dict(row)}, 201


@panel.get("/v1/control/sos")
def list_sos():
    db = database()
    active = db.execute(
        f"SELECT {SOS_FIELDS} FROM sos_alerts WHERE resolved_at IS NULL ORDER BY created_at DESC, id DESC"
    )
    result = [dict(row) for row in active]
    if request.args.get("history") == "1":
        recent = db.execute(
            f"SELECT {SOS_FIELDS} FROM sos_alerts WHERE resolved_at IS NOT NULL "
            "ORDER BY resolved_at DESC, id DESC LIMIT 25"
        )
        result.extend(dict(row) for row in recent)
    return {"sos": result}


@panel.post("/v1/control/sos/<int:sos_id>/resolve")
def resolve_sos(sos_id):
    require_admin()
    with database() as db:
        now = int(time.time())
        db.execute(
            "UPDATE sos_alerts SET resolved_at=?, resolved_by=? WHERE id=? AND resolved_at IS NULL",
            (now, g.user["id"], sos_id),
        )
    return {"ok": True}


@panel.post("/v1/control/alerts")
def create_service_alert():
    require_admin()
    creator = current_app.config.get("CONTROL_ALERT_CREATE")
    if creator is None:
        return {"error": "La publicación de avisos requiere el backend con PostgreSQL."}, 501
    message = field("message", 240)
    severity = request.json.get("severity", "warning")
    alert_type = request.json.get("type", "service")
    route_id = request.json.get("route_id") or "route-l2"
    vehicle_id = request.json.get("vehicle_id") or None
    if severity not in ("info", "warning", "critical"):
        abort(400)
    if alert_type not in ("service", "traffic", "safety", "delay"):
        abort(400)
    if not isinstance(route_id, str) or len(route_id) > 64:
        abort(400)
    if vehicle_id is not None:
        if not isinstance(vehicle_id, str) or not current_app.config["CONTROL_EXISTS"](vehicle_id):
            abort(404)
    created = creator(route_id, vehicle_id, alert_type, message, severity)
    return {"alert": created}, 201


@panel.post("/v1/control/alerts/<alert_id>/resolve")
def resolve_service_alert(alert_id):
    require_admin()
    resolver = current_app.config.get("CONTROL_ALERT_RESOLVE")
    if resolver is None:
        return {"error": "El cierre de avisos requiere el backend con PostgreSQL."}, 501
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", alert_id):
        abort(400)
    resolver(alert_id)
    return {"ok": True}
