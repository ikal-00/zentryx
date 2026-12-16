"""Deterministic checks for the demo circuit and the live ETA projection."""

import math
import unittest

from backend.navigation import RouteNavigator
from scripts.mock_server import VEHICLE_IDS, sim


class FleetTests(unittest.TestCase):
    def test_both_directions_and_distinct_positions(self):
        for t in range(0, int(sim.cycle), 60):
            fleet = [sim.get_vehicle_state(key, elapsed=t) for key in VEHICLE_IDS]
            directions = {bus["navigation"]["direction"] for bus in fleet}
            self.assertEqual(directions, {"forward", "reverse"})
            self.assertEqual({bus["vehicle_id"] for bus in fleet}, set(VEHICLE_IDS))
            self.assertTrue(all(bus["navigation"]["arrivals"] for bus in fleet))

    def test_every_stop_and_turnaround(self):
        speeds = set()
        for leg in sim.legs:
            self.assertTrue(15 <= leg.departure - leg.arrival <= 30)
            waiting = sim.get_vehicle_state(elapsed=leg.arrival + 1)
            nav = waiting["navigation"]
            self.assertEqual(waiting["speed_mps"], 0)
            self.assertEqual(nav["boarding_at"], leg.station["name"])
            self.assertEqual(nav["arrivals"][leg.direction][leg.station["station_id"]], 0)
            self.assertEqual(nav["eta_seconds"], math.ceil(leg.end - leg.arrival - 1))
            moving = sim.get_vehicle_state(elapsed=leg.departure + 1)
            speeds.add(moving["speed_mps"])
            self.assertGreater(moving["speed_mps"], 0)
            self.assertIsNone(moving["navigation"]["boarding_at"])
            following = sim.get_vehicle_state(elapsed=leg.end + 1)
            self.assertEqual(following["navigation"]["boarding_at"], leg.destination["name"])
        self.assertGreater(len(speeds), 1)

    def test_real_projection_excludes_passed_stops_and_unknown_direction(self):
        stations = [
            dict(station_id=str(i), stop_order=i, name=str(i), lat=0, lon=i / 100)
            for i in range(4)
        ]
        route = RouteNavigator([(0, 0), (0, 0.03)], stations)
        for heading, expected in [(90, ["2", "3"]), (270, ["1", "0"]), (None, [])]:
            result = route.navigation(lat=0, lon=0.015, heading_deg=heading, speed_mps=8)
            self.assertEqual(list(result.arrivals), expected)
            if expected:
                self.assertEqual(result.arrivals[expected[0]], round(result.eta_seconds, 1))
                self.assertLess(result.arrivals[expected[0]], result.arrivals[expected[1]])
