#!/usr/bin/env python3
"""Zentryx Local Mock API Server with Real-Time Bus Telemetry Simulation.

Runs with ZERO external dependencies (pure Python 3 standard library).
Provides all API v1 endpoints with CORS enabled, ideal for testing Flutter
(web, desktop, or mobile) locally on macOS without needing Docker or PostgreSQL.
"""

from __future__ import annotations

import bisect
import json
import math
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.navigation import RouteNavigator  # noqa: E402

VEHICLE_IDS = tuple(f"unit-demo-{i:02}" for i in range(1, 9))
ROUTES_DIR = ROOT / "app" / "assets" / "routes"
ROUTE_GEOJSON = ROUTES_DIR / "l2_ordinary_route.geojson"
STATIONS_GEOJSON = ROUTES_DIR / "l2_ordinary_stations.geojson"

PORT = int(os.getenv("PORT", "5050"))
HOST = os.getenv("HOST", "0.0.0.0")


@dataclass(frozen=True)
class Leg:
    station: dict
    destination: dict
    direction: str
    arrival: float
    departure: float
    end: float
    traffic: str


class RouteSimulation:
    def __init__(self):
        # 1. Load Route Path
        route_raw = json.loads(ROUTE_GEOJSON.read_text(encoding="utf-8"))
        features = route_raw.get("features", [])
        line_feature = next(f for f in features if f.get("geometry", {}).get("type") == "LineString")
        coords = line_feature["geometry"]["coordinates"]
        self.path_points = [{"lat": float(lat), "lon": float(lon)} for lon, lat in coords]

        self.navigator = RouteNavigator([(p["lat"], p["lon"]) for p in self.path_points], [])
        self.total_length_m = self.navigator.route_length_m

        # 3. Load Stations
        stations_raw = json.loads(STATIONS_GEOJSON.read_text(encoding="utf-8"))
        self.stations: list[dict] = []
        for feat in stations_raw.get("features", []):
            props = feat.get("properties", {})
            geom = feat.get("geometry", {})
            lon, lat = geom.get("coordinates", [0.0, 0.0])
            self.stations.append({
                "station_id": str(props.get("station_id") or props.get("id") or f"st-{len(self.stations)+1}"),
                "name": str(props.get("name", "Estación")),
                "position": {"lat": float(lat), "lon": float(lon)},
                "order": int(props.get("order", len(self.stations) + 1)),
                "active": True,
            })
        self.stations.sort(key=lambda s: s["order"])

        for station in self.stations:
            station["progress_m"] = self.navigator.project_point(**station["position"])

        # A shared circular timetable keeps position, stop times and all ETAs in sync.
        self.legs: list[Leg] = []
        self.cycle = 0.0
        for direction, stops in (("forward", self.stations), ("reverse", self.stations[::-1])):
            for index, (start, end) in enumerate(zip(stops, stops[1:])):
                dwell = 15 + (index * 7 + 11) % 16
                distance = abs(end["progress_m"] - start["progress_m"])
                if distance <= 0:
                    raise ValueError("Stations must be distinct along the route")
                # Reproducible congestion by segment, in metres per second.
                traffic, speed = (("Libre", 11), ("Moderado", 8), ("Lento", 5),
                                  ("Moderado", 7), ("Libre", 10))[index % 5]
                travel = distance / speed
                departure = self.cycle + dwell
                self.legs.append(Leg(start, end, direction, self.cycle, departure,
                                     departure + travel, traffic))
                if direction == "forward":
                    end["simulated_segment_seconds"] = round(travel)
                self.cycle = departure + travel
        self.arrival_times = [leg.arrival for leg in self.legs]
        self.start_time = time.monotonic()

    def get_vehicle_state(self, vehicle_id="unit-demo-01", *, elapsed=None) -> dict:
        if elapsed is None:
            elapsed = time.monotonic() - self.start_time
        index = VEHICLE_IDS.index(vehicle_id)
        phase = (elapsed + self.cycle * index / len(VEHICLE_IDS)) % self.cycle
        leg = self.legs[bisect.bisect_right(self.arrival_times, phase) - 1]
        stopped = phase < leg.departure
        travel = leg.end - leg.departure
        delta = leg.destination["progress_m"] - leg.station["progress_m"]
        curr_dist = leg.station["progress_m"] + delta * max(0, phase - leg.departure) / travel
        cur_lat, cur_lon = self.navigator.coordinate_at_progress(curr_dist)
        heading = self.navigator.forward_bearing_at_progress(curr_dist)
        if leg.direction == "reverse":
            heading = (heading + 180) % 360
        direction_label = "La Quebrada \u2192 Las Am\u00e9ricas"
        if leg.direction == "reverse":
            direction_label = "Las Am\u00e9ricas \u2192 La Quebrada"

        # One boarding opportunity per stop and direction, including after turnaround.
        arrivals = {"forward": {}, "reverse": {}}
        for visit in self.legs:
            waiting = visit.arrival <= phase < visit.departure
            seconds = 0 if waiting else math.ceil((visit.arrival - phase) % self.cycle)
            arrivals[visit.direction][visit.station["station_id"]] = seconds
        next_st = leg.destination
        dist_to_st = abs(next_st["progress_m"] - curr_dist)
        speed = abs(delta) / travel

        return {
            "vehicle_id": vehicle_id,
            "route_id": "route-l2",
            "status": "online",
            "position": {"lat": round(cur_lat, 6), "lon": round(cur_lon, 6)},
            "speed_mps": 0 if stopped else round(speed, 1),
            "accuracy_m": 3.8,
            "heading_deg": round(heading, 1),
            "occupancy_level": ("medium", "low", "high")[index % 3],
            "last_update": datetime.now(timezone.utc).isoformat(),
            "navigation": {
                "direction": leg.direction,
                "direction_source": "simulation",
                "traffic": leg.traffic,
                "boarding_at": leg.station["name"] if stopped else None,
                "departure_seconds": math.ceil(leg.departure - phase) if stopped else None,
                "arrivals": arrivals,
                "direction_label": direction_label,
                "progress_m": round(curr_dist, 1),
                "route_length_m": round(self.total_length_m, 1),
                "route_progress": round(curr_dist / max(1.0, self.total_length_m), 3),
                "next_station": {"station_id": next_st["station_id"], "name": next_st["name"]},
                "distance_remaining_m": round(dist_to_st, 1),
                "eta_seconds": math.ceil(leg.end - phase),
                "eta_speed_mps": round(speed, 1),
            },
        }


sim = RouteSimulation()


class MockApiHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Concise logging
        sys.stderr.write(f"[{datetime.now().strftime('%H:%M:%S')}] {self.command} {self.path} -> {args[1]}\n")

    def _send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS, PUT, DELETE")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, Accept")

    def do_OPTIONS(self):
        self.send_response(204)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")

        if path in ("", "/v1/health"):
            self._reply_json({"status": "ok"})
        elif path == "/v1/ready":
            self._reply_json({"status": "ready", "database": "ok", "postgis_version": "3.4-sim"})
        elif path == "/v1/routes":
            self._reply_json({
                "routes": [{
                    "route_id": "route-l2",
                    "name": "Mexibús Línea 2 · Servicio ordinario",
                    "active": True,
                    "line_id": "mexibus-l2",
                    "line_label": "L2",
                    "network_name": "Mexibús",
                    "service_id": "l2-ordinary",
                    "service_name": "Servicio ordinario",
                    "origin_name": "La Quebrada",
                    "destination_name": "Las Américas",
                    "direction_forward_label": "La Quebrada → Las Américas",
                    "direction_reverse_label": "Las Américas → La Quebrada",
                    "default_speed_mps": 8.0,
                }]
            })
        elif path == "/v1/routes/route-l2":
            self._reply_json({
                "route_id": "route-l2",
                "service_id": "l2-ordinary",
                "network_name": "Mexibús",
                "line_label": "L2",
                "origin_name": "La Quebrada",
                "destination_name": "Las Américas",
                "path": sim.path_points,
            })
        elif path in ("/v1/routes/route-l2/stations", "/v1/stations"):
            self._reply_json({"route_id": "route-l2", "stations": sim.stations})
        elif path == "/v1/vehicles":
            elapsed = time.monotonic() - sim.start_time
            fleet = [sim.get_vehicle_state(key, elapsed=elapsed) for key in VEHICLE_IDS]
            self._reply_json({"vehicles": fleet})
        elif path.removeprefix("/v1/vehicles/") in VEHICLE_IDS:
            self._reply_json(sim.get_vehicle_state(path.rsplit("/", 1)[1]))
        elif path == "/v1/alerts":
            self._reply_json({
                "alerts": [{
                    "alert_id": "alert-01",
                    "route_id": "route-l2",
                    "vehicle_id": None,
                    "type": "traffic",
                    "message": "Tráfico moderado en Vía José López Portillo",
                    "severity": "warning",
                    "active": True,
                }]
            })
        else:
            self.send_response(404)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error":"not_found"}')

    def _reply_json(self, data: dict, status: int = 200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    server = ThreadingHTTPServer((HOST, PORT), MockApiHandler)
    print("=" * 66)
    print(f"🚀 Zentryx Mock API Server activo en: http://localhost:{PORT}")
    print(f"📡 Telemetría en vivo activa para: {len(VEHICLE_IDS)} unidades (Línea 2 Mexibús)")
    print(f"🌐 CORS habilitado para Flutter Web y Chrome")
    print(f"Para conectar la app móvil:")
    print(f"  flutter run -d chrome --dart-define=ZENTRYX_API_BASE_URL=http://localhost:{PORT}")
    print("=" * 66, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.", flush=True)


if __name__ == "__main__":
    main()
