"""Local control server. Run from the repository root with python -m control."""

import json
import os
import secrets
import sys
import time
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
from urllib.request import urlopen

from flask import Flask, abort
from werkzeug.security import generate_password_hash

from . import connect, install, check_access, headers

DATA = os.getenv("CONTROL_DB", str(Path(__file__).parent / "instance" / "control.sqlite3"))


def create_app(path=DATA, api=None):
    app = Flask(__name__, static_folder=None)
    app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost", "10.0.2.2"]
    if api is None:
        api = os.getenv("CONTROL_API", "").rstrip("/")
    if not api:
        from scripts.mock_server import VEHICLE_IDS, sim
    local_alerts = []

    def create_local_alert(route_id, vehicle_id, alert_type, message, severity):
        alert = {
            "alert_id": f"alert-{secrets.token_hex(6)}",
            "route_id": route_id,
            "vehicle_id": vehicle_id,
            "type": alert_type,
            "message": message,
            "severity": severity,
            "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "active": True,
        }
        local_alerts.insert(0, alert)
        return alert

    def resolve_local_alert(alert_id):
        before = len(local_alerts)
        local_alerts[:] = [a for a in local_alerts if a["alert_id"] != alert_id]
        return len(local_alerts) < before

    def read(resource):
        if api:
            try:
                with urlopen(f"{api}/v1/{resource}", timeout=4) as response:
                    return json.load(response)
            except (OSError, ValueError):
                abort(503)
        if resource == "vehicles":
            elapsed = time.monotonic() - sim.start_time
            return {"vehicles": [sim.get_vehicle_state(key, elapsed=elapsed) for key in VEHICLE_IDS]}
        if resource == "routes/route-l2":
            return {"path": sim.path_points, "route_id": "route-l2"}
        if resource == "routes/route-l2/stations":
            return {"stations": sim.stations}
        return {"alerts": list(local_alerts)}

    def exists(vehicle_id):
        return any(bus["vehicle_id"] == vehicle_id for bus in read("vehicles")["vehicles"])

    # Only forward the four reads the panel needs, never arbitrary upstream URLs.
    install(
        app,
        path,
        exists,
        local_setup=True,
        secure=False,
        alert_create=create_local_alert if not api else None,
        alert_resolve=resolve_local_alert if not api else None,
    )

    @app.get("/v1/<path:resource>")
    def transit(resource):
        check_access()
        if resource not in {"vehicles", "alerts", "routes/route-l2", "routes/route-l2/stations"}:
            abort(404)
        return headers(app.json.response(read(resource)))

    return app


def init_admin():
    create_app(api="cli")
    username = input("Usuario: ").strip()
    name = input("Nombre: ").strip()
    password = getpass("Contraseña: ")
    if not username or not name or len(username) > 40 or not 12 <= len(password) <= 256:
        sys.exit("Revisa el usuario, el nombre y la contraseña (12 a 256 caracteres).")
    if password != getpass("Confirmar contraseña: "):
        sys.exit("Las contraseñas no coinciden.")
    with connect(DATA) as db:
        db.execute("INSERT INTO users(username,display_name,password_hash,role) VALUES(?,?,?,?)",
                   (username, name, generate_password_hash(password), "admin"))


if __name__ == "__main__":
    if sys.argv[1:] == ["create-admin"]:
        init_admin()
    else:
        create_app().run(host="127.0.0.1", port=int(os.getenv("CONTROL_PORT", "5080")))
