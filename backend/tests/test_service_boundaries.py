"""Regression coverage for extracted write services and HTTP error mappings."""

import unittest
from unittest.mock import patch

from backend.app import create_app
from backend.dev_simulator import build_fleet_specs
from backend.services import telemetry
from backend.services.errors import AssignmentNotFound, AuthenticationError
from backend.services.simulation import RouteWalker


class ServiceBoundaryTests(unittest.TestCase):
    def test_duplicate_telemetry_acknowledgement_and_authorization(self):
        payload = {"device_id": "gps-test", "vehicle_id": "unit-test", "seq": 7}
        with (
            patch.object(telemetry, "authenticate_vehicle_device", return_value=("gps-test", None)),
            patch.object(telemetry.repository, "insert_telemetry", return_value=False),
        ):
            self.assertEqual(
                telemetry.accept_telemetry(object(), payload, "fixture"),
                {
                    "accepted": True,
                    "device_id": "gps-test",
                    "seq": 7,
                    "duplicate": True,
                },
            )
        with (
            patch.object(
                telemetry,
                "authenticate_vehicle_device",
                return_value=(None, "invalid_authorization"),
            ),
            patch.object(telemetry.repository, "insert_telemetry") as write,
        ):
            with self.assertRaises(AuthenticationError):
                telemetry.accept_telemetry(object(), payload, "fixture")
            write.assert_not_called()

    def test_service_errors_keep_http_status_and_json(self):
        app = create_app(pool=object())
        for error, status in [
            (AuthenticationError("invalid_authorization"), 401),
            (AssignmentNotFound("device_or_vehicle_not_found"), 404),
        ]:
            with patch("backend.routes.vehicles.vehicles.get_vehicle", side_effect=error):
                result = app.test_client().get("/v1/vehicles/missing")
                self.assertEqual(result.status_code, status)
                self.assertEqual(result.get_json(), {"error": str(error)})

    def test_simulator_turns_at_both_terminals(self):
        walker = RouteWalker([(19.0, -99.0), (19.0, -98.99)], 0)
        walker.step(walker.total_length_m + 10)
        self.assertEqual(walker.direction, -1)
        self.assertAlmostEqual(walker.progress_m, walker.total_length_m - 10)
        walker.step(walker.total_length_m)
        self.assertEqual(walker.direction, 1)
        self.assertAlmostEqual(walker.progress_m, 10)

    def test_fleet_simulator_specs_cover_eight_units_in_both_directions(self):
        specs = build_fleet_specs(8, 22_000.0)
        self.assertEqual(len(specs), 8)
        self.assertEqual(
            [spec.vehicle_id for spec in specs],
            [f"unit-demo-{i:02d}" for i in range(1, 9)],
        )
        self.assertEqual(len({spec.device_id for spec in specs}), 8)
        self.assertEqual({spec.direction for spec in specs}, {1, -1})
        self.assertTrue(specs[0].create_alert)
        self.assertFalse(any(spec.create_alert for spec in specs[1:]))

        reverse_walker = RouteWalker([(19.0, -99.0), (19.0, -98.99)], 500.0, direction=-1)
        reverse_walker.step(100.0)
        self.assertEqual(reverse_walker.direction, -1)
        self.assertAlmostEqual(reverse_walker.progress_m, 400.0)

    def test_provision_hardware_device_hashes_token_and_upserts(self):
        from backend import provision_device

        executed = []

        class _Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params):
                executed.append((sql, params))

        class _Conn:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def cursor(self):
                return _Cursor()

            def commit(self):
                pass

        with patch.object(provision_device.psycopg, "connect", return_value=_Conn()):
            result = provision_device.provision_hardware_device(
                "postgresql://example/zentryx",
                "gps-silice-01",
                "unit-01",
                display_name="Unidad 01",
                token="secret-hardware-token",
            )
        self.assertTrue(result["token_hash"].startswith("sha256:"))
        self.assertNotIn("secret-hardware-token", result["token_hash"])
        self.assertEqual(len(executed), 2)
        self.assertIn("INSERT INTO devices", executed[0][0])
        self.assertIn("INSERT INTO vehicles", executed[1][0])
