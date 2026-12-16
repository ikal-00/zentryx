"""Shared development simulator for the Zentryx API.

This module is intentionally opt-in through the Docker Compose ``demo`` profile.
It creates dedicated demo devices/vehicles and an active test alert, then sends
fresh telemetry through the real HTTP API so route projection, direction, ETA,
fleet tracking, offline handling and alerts can be tested end to end.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import ROUTE_PATH
from .repositories.demo import bootstrap_demo as provision_demo
from .services.simulation import RouteWalker

DEVICE_ID = os.getenv("SIM_DEVICE_ID", "gps-demo-01")
VEHICLE_ID = os.getenv("SIM_VEHICLE_ID", "unit-demo-01")
VEHICLE_COUNT = int(os.getenv("SIM_VEHICLE_COUNT", "8"))
ROUTE_ID = os.getenv("SIM_ROUTE_ID", "route-l2")
API_BASE_URL = os.getenv("DEV_API_BASE_URL", "http://api:5000").rstrip("/")
POSTGRES_URL = os.getenv("POSTGRES_URL", "")
SPEED_MPS = float(os.getenv("SIM_SPEED_MPS", "8.0"))
INTERVAL_SECONDS = float(os.getenv("SIM_INTERVAL_SECONDS", "2.0"))
START_PROGRESS_M = float(os.getenv("SIM_START_PROGRESS_M", "1200"))

OCCUPANCY_CYCLE = ("medium", "low", "high", "medium", "low", "medium", "high", "low")
SPEED_OFFSETS = (0.0, 0.5, -0.6, 0.8, -0.4, 0.3, -0.8, 0.6)


@dataclass(frozen=True)
class FleetUnitSpec:
    device_id: str
    vehicle_id: str
    display_name: str
    occupancy_level: str
    start_progress_m: float
    direction: int
    speed_mps: float
    create_alert: bool


@dataclass
class FleetUnitRuntime:
    spec: FleetUnitSpec
    token: str
    sequence: int
    walker: RouteWalker


def load_route_coordinates() -> list[tuple[float, float]]:
    data = json.loads(ROUTE_PATH.read_text(encoding="utf-8"))
    features = [
        feature
        for feature in data.get("features", [])
        if feature.get("geometry", {}).get("type") == "LineString"
    ]
    if len(features) != 1:
        raise RuntimeError("Expected exactly one L2 LineString")
    return [(float(lat), float(lon)) for lon, lat in features[0]["geometry"]["coordinates"]]


def build_fleet_specs(
    count: int,
    total_length_m: float,
    *,
    primary_device_id: str = DEVICE_ID,
    primary_vehicle_id: str = VEHICLE_ID,
    start_progress_m: float = START_PROGRESS_M,
    base_speed_mps: float = SPEED_MPS,
) -> list[FleetUnitSpec]:
    if count < 1:
        raise RuntimeError("SIM_VEHICLE_COUNT must be at least 1")

    specs: list[FleetUnitSpec] = []
    margin = min(300.0, total_length_m * 0.05)
    usable_span = max(1.0, total_length_m - 2.0 * margin)

    for index in range(count):
        if index == 0:
            device_id = primary_device_id
            vehicle_id = primary_vehicle_id
            progress = min(max(start_progress_m, 0.0), total_length_m)
        else:
            unit_num = index + 1
            device_id = f"gps-demo-{unit_num:02d}"
            vehicle_id = f"unit-demo-{unit_num:02d}"
            raw_offset = (start_progress_m + (index * usable_span / count)) % usable_span
            progress = margin + raw_offset

        direction = 1 if index % 2 == 0 else -1
        occupancy = OCCUPANCY_CYCLE[index % len(OCCUPANCY_CYCLE)]
        speed = max(2.0, base_speed_mps + SPEED_OFFSETS[index % len(SPEED_OFFSETS)])
        specs.append(
            FleetUnitSpec(
                device_id=device_id,
                vehicle_id=vehicle_id,
                display_name=f"Unidad demo {index + 1:02d}",
                occupancy_level=occupancy,
                start_progress_m=progress,
                direction=direction,
                speed_mps=speed,
                create_alert=(index == 0),
            )
        )
    return specs


def bootstrap_demo(token: str, spec: FleetUnitSpec | None = None) -> int:
    if spec is None:
        return provision_demo(POSTGRES_URL, DEVICE_ID, VEHICLE_ID, ROUTE_ID, token)
    return provision_demo(
        POSTGRES_URL,
        spec.device_id,
        spec.vehicle_id,
        ROUTE_ID,
        token,
        display_name=spec.display_name,
        occupancy_level=spec.occupancy_level,
        create_alert=spec.create_alert,
    )


def post_telemetry(
    token: str,
    sequence: int,
    lat: float,
    lon: float,
    heading: float,
    *,
    device_id: str = DEVICE_ID,
    vehicle_id: str = VEHICLE_ID,
    speed_mps: float = SPEED_MPS,
) -> None:
    payload = {
        "schema_version": 1,
        "device_id": device_id,
        "vehicle_id": vehicle_id,
        "seq": sequence,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "position": {
            "lat": lat,
            "lon": lon,
            "speed_mps": speed_mps,
            "accuracy_m": 4.0,
            "heading_deg": heading,
            "satellites": 10,
        },
    }
    request = Request(
        f"{API_BASE_URL}/v1/telemetry",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Device {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urlopen(request, timeout=5) as response:
        if response.status != 202:
            raise RuntimeError(f"Unexpected telemetry status: {response.status}")


def main() -> None:
    if SPEED_MPS <= 0 or INTERVAL_SECONDS <= 0:
        raise RuntimeError("SIM_SPEED_MPS and SIM_INTERVAL_SECONDS must be positive")

    coordinates = load_route_coordinates()
    probe_walker = RouteWalker(coordinates, 0.0)
    specs = build_fleet_specs(VEHICLE_COUNT, probe_walker.total_length_m)

    fleet: list[FleetUnitRuntime] = []
    for spec in specs:
        token = secrets.token_urlsafe(32)
        sequence = bootstrap_demo(token, spec)
        walker = RouteWalker(coordinates, spec.start_progress_m, direction=spec.direction)
        fleet.append(FleetUnitRuntime(spec=spec, token=token, sequence=sequence, walker=walker))

    unit_list = ", ".join(unit.spec.vehicle_id for unit in fleet)
    print(
        f"Zentryx shared demo started: count={len(fleet)} vehicles=[{unit_list}] "
        f"base_speed={SPEED_MPS:.1f}m/s interval={INTERVAL_SECONDS:.1f}s",
        flush=True,
    )

    tick = 0
    while True:
        tick += 1
        for unit in fleet:
            lat, lon, heading = unit.walker.step(unit.spec.speed_mps * INTERVAL_SECONDS)
            try:
                post_telemetry(
                    unit.token,
                    unit.sequence,
                    lat,
                    lon,
                    heading,
                    device_id=unit.spec.device_id,
                    vehicle_id=unit.spec.vehicle_id,
                    speed_mps=unit.spec.speed_mps,
                )
                unit.sequence += 1
            except (HTTPError, URLError, TimeoutError, RuntimeError) as error:
                print(
                    f"demo telemetry retry [{unit.spec.vehicle_id}] after error: {error}",
                    flush=True,
                )
        if tick % 10 == 0:
            print(f"demo fleet tick={tick} units={len(fleet)} synced", flush=True)
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
