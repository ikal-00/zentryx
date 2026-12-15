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
