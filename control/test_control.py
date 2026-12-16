import secrets
import tempfile
import unittest
from pathlib import Path

from . import connect
from .__main__ import create_app


class ControlTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.app = create_app(self.path, api="")
        self.client = self.app.test_client()
        self.admin = dict(username="admin", display_name="Prueba", password=secrets.token_urlsafe(20))
        self.route = "/v1/control/vehicles/unit-demo-01/assignment"
        self.data = {"folio": "OP-101", "operator": "Operador de prueba"}
        self.assertEqual(self.client.post("/v1/control/setup", json=self.admin).status_code, 201)

    def test_login_and_revoke(self):
        c = self.client
        self.assertEqual(c.post("/v1/control/setup", json=self.admin).status_code, 403)
        self.assertEqual(c.get(self.route).status_code, 401)
        self.assertEqual(c.get("/v1/vehicles").status_code, 401)
        response = c.post("/v1/control/login", json=self.admin)
        self.assertIn("HttpOnly", response.headers["Set-Cookie"])
        self.assertEqual(c.put(self.route, json=self.data).status_code, 200)
        self.assertNotIn(self.data["folio"], c.get("/v1/vehicles").text)
        self.assertEqual(c.delete(self.route, json={}, headers={"Origin": "https://other.test"}).status_code, 403)
        self.assertEqual(c.post("/v1/control/logout", json={}).status_code, 200)
        self.assertEqual(c.get(self.route).status_code, 401)
        db = connect(self.path)
        self.addCleanup(db.close)
        self.assertTrue(db.execute("SELECT password_hash FROM users").fetchone()[0].startswith("scrypt:"))

    def test_roles_expiry_and_conflicts(self):
        c = self.client
        c.post("/v1/control/login", json=self.admin)
        viewer = dict(self.admin, username="visor", role="viewer")
        self.assertEqual(c.post("/v1/control/users", json=viewer).status_code, 201)
        self.assertEqual(c.put(self.route, json=self.data).status_code, 200)
        self.assertEqual(c.put(self.route, json=self.data).status_code, 409)
        second = self.route.replace("01", "02")
        self.assertEqual(c.put(second, json=self.data).status_code, 409)
        client = self.app.test_client()
        token = client.post("/v1/control/token", json=viewer).json["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        current = client.get(self.route, headers=headers).json["assignment"]
        self.assertEqual(current["folio"], "OP-101")
        self.assertEqual(client.delete(self.route, headers=headers, json=current).status_code, 403)
        self.assertEqual(client.post("/v1/control/users", headers=headers, json=viewer).status_code, 403)
        self.assertEqual(c.delete(self.route, json=current).status_code, 200)
        db = connect(self.path)
        self.addCleanup(db.close)
        with db:
            db.execute("UPDATE sessions SET expires=0")
        self.assertEqual(client.get(self.route, headers=headers).status_code, 401)

    def test_driver_shift_lifecycle(self):
        admin = self.client
        admin.post("/v1/control/login", json=self.admin)
        endpoint = "/v1/control/vehicles/unit-demo-03"
        issue = admin.post(endpoint + "/code", json={**self.data, "plate": "MEX-2048"})
        self.assertEqual(issue.status_code, 201)
        driver = self.app.test_client()
        headers = {"Authorization": "Bearer " + secrets.token_hex(32)}
        access = {"folio": self.data["folio"], "code": issue.json["code"]}
        start = "/v1/driver/shifts"
        self.assertEqual(driver.post(start, json=access).status_code, 401)
        response = driver.post(start, headers=headers, json=access)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["vehicle_id"], "unit-demo-03")
        self.assertEqual(driver.post(start, headers=headers, json=access).json, response.json)
        replay = {"Authorization": "Bearer " + secrets.token_hex(32)}
        self.assertEqual(driver.post(start, headers=replay, json=access).status_code, 401)
        self.assertEqual(driver.get("/v1/control/shifts", headers=headers).status_code, 401)
        self.assertEqual(driver.get(endpoint + "/assignment", headers=headers).status_code, 401)
        fleet = driver.get("/v1/vehicles", headers=headers)
        self.assertEqual(fleet.status_code, 200)
        self.assertNotIn(self.data["operator"], fleet.text)
        self.assertEqual(admin.get("/v1/control/shifts").json["shifts"], [response.json])
        self.assertEqual(admin.put(self.route, json=self.data).status_code, 409)
        self.assertEqual(driver.post("/v1/driver/shift/end", headers=headers, json={}).status_code, 200)
        self.assertEqual(driver.get("/v1/vehicles", headers=headers).status_code, 401)
        self.assertEqual(admin.get("/v1/control/shifts").json["shifts"], [])
        history = admin.get("/v1/control/shifts?history=1").json["shifts"]
        self.assertEqual(history[0]["reason"], "driver")

    def test_code_replacement_and_admin_close(self):
        c = self.client
        c.post("/v1/control/login", json=self.admin)
        endpoint = "/v1/control/vehicles/unit-demo-02/code"
        driver = self.app.test_client()
        headers = {"Authorization": "Bearer " + secrets.token_hex(32)}
        data = {**self.data, "plate": "MEX-2048"}
        first, second = [c.post(endpoint, json=data).json["code"] for _ in range(2)]
        for code, status in [(first, 401), (second, 201)]:
            response = driver.post("/v1/driver/shifts", headers=headers,
                                   json={"code": code, "folio": data["folio"]})
            self.assertEqual(response.status_code, status)
        close = f"/v1/control/shifts/{response.json['id']}/end"
        self.assertEqual(c.post(close, json={}).status_code, 200)
        self.assertEqual(driver.get("/v1/driver/shift", headers=headers).status_code, 401)

    def test_driver_sos_lifecycle_and_permissions(self):
        admin = self.client
        admin.post("/v1/control/login", json=self.admin)
        viewer_data = dict(self.admin, username="visor_sos", role="viewer")
        self.assertEqual(admin.post("/v1/control/users", json=viewer_data).status_code, 201)
        viewer = self.app.test_client()
        viewer.post("/v1/control/login", json=viewer_data)

        code = admin.post(
            "/v1/control/vehicles/unit-demo-04/code",
            json={**self.data, "plate": "MEX-4040"},
        ).json["code"]
        driver = self.app.test_client()
        driver_headers = {"Authorization": "Bearer " + secrets.token_hex(32)}
        self.assertEqual(
            driver.post(
                "/v1/driver/shifts",
                headers=driver_headers,
                json={"folio": self.data["folio"], "code": code},
            ).status_code,
            201,
        )

        sos_payload = {
            "lat": 19.6221,
            "lon": -99.163,
            "station": "Ecatepec",
            "trigger_method": "hold_3s",
        }
        self.assertEqual(driver.post("/v1/driver/sos", json=sos_payload).status_code, 401)
        created = driver.post("/v1/driver/sos", headers=driver_headers, json=sos_payload)
        self.assertEqual(created.status_code, 201)
        sos_id = created.json["sos"]["id"]
        self.assertEqual(created.json["sos"]["vehicle_id"], "unit-demo-04")
        self.assertEqual(created.json["sos"]["station"], "Ecatepec")

        self.assertEqual(len(viewer.get("/v1/control/sos").json["sos"]), 1)
        self.assertEqual(viewer.post(f"/v1/control/sos/{sos_id}/resolve", json={}).status_code, 403)
        self.assertEqual(admin.post(f"/v1/control/sos/{sos_id}/resolve", json={}).status_code, 200)
        self.assertEqual(admin.get("/v1/control/sos").json["sos"], [])
        history = admin.get("/v1/control/sos?history=1").json["sos"]
        self.assertEqual(len(history), 1)
        self.assertIsNotNone(history[0]["resolved_at"])

    def test_service_alerts_publish_and_resolve(self):
        admin = self.client
        admin.post("/v1/control/login", json=self.admin)
        viewer_data = dict(self.admin, username="visor_alert", role="viewer")
        admin.post("/v1/control/users", json=viewer_data)
        viewer = self.app.test_client()
        viewer.post("/v1/control/login", json=viewer_data)

        payload = {
            "message": "Retraso por lluvia en Las Américas",
            "severity": "warning",
            "type": "traffic",
        }
        self.assertEqual(viewer.post("/v1/control/alerts", json=payload).status_code, 403)
        res = admin.post("/v1/control/alerts", json=payload)
        self.assertEqual(res.status_code, 201)
        alert_id = res.json["alert"]["alert_id"]
        active = admin.get("/v1/alerts").json["alerts"]
        self.assertTrue(any(a["alert_id"] == alert_id for a in active))

        self.assertEqual(
            admin.post(f"/v1/control/alerts/{alert_id}/resolve", json={}).status_code, 200
        )
        self.assertEqual(admin.get("/v1/alerts").json["alerts"], [])
