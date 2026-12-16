"""Provision a real GPS telemetry device (e.g. Silice hardware) in PostgreSQL.

Usage inside the API container on the server:
    docker compose exec api python -m backend.provision_device gps-silice-01 unit-01 --name "Unidad 01"

Stores only the SHA-256 hash of the generated token in ``devices`` and links
the device to ``vehicles`` so the hardware can immediately POST to /v1/telemetry.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys

import psycopg

from .auth import hash_token


def provision_hardware_device(
    postgres_url: str,
    device_id: str,
    vehicle_id: str,
    *,
    route_id: str = "route-l2",
    display_name: str | None = None,
    occupancy_level: str = "unknown",
    token: str | None = None,
) -> dict:
    if not postgres_url:
        raise RuntimeError("POSTGRES_URL is required")
    if occupancy_level not in ("low", "medium", "high", "unknown"):
        raise ValueError("occupancy_level must be one of: low, medium, high, unknown")

    raw_token = token or secrets.token_urlsafe(32)
    token_hash = hash_token(raw_token)
    label = display_name or f"Unidad {vehicle_id}"

    with psycopg.connect(postgres_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO devices (device_id, name, token_hash, active, updated_at)
                VALUES (%s, %s, %s, TRUE, NOW())
                ON CONFLICT (device_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    token_hash = EXCLUDED.token_hash,
                    active = TRUE,
                    updated_at = NOW();
                """,
                (device_id, f"Silice {device_id}", token_hash),
            )
            cur.execute(
                """
                INSERT INTO vehicles (
                    vehicle_id, display_name, route_id, device_id,
                    status, occupancy_level, active, updated_at
                ) VALUES (%s, %s, %s, %s, 'unknown', %s, TRUE, NOW())
                ON CONFLICT (vehicle_id) DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    route_id = EXCLUDED.route_id,
                    device_id = EXCLUDED.device_id,
                    occupancy_level = EXCLUDED.occupancy_level,
                    active = TRUE,
                    updated_at = NOW();
                """,
                (vehicle_id, label, route_id, device_id, occupancy_level),
            )
        conn.commit()

    return {
        "device_id": device_id,
        "vehicle_id": vehicle_id,
        "route_id": route_id,
        "display_name": label,
        "token": raw_token,
        "token_hash": token_hash,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Aprovisiona un dispositivo GPS físico (Silice) en PostgreSQL."
    )
    parser.add_argument("device_id", help="Identificador único del dispositivo (ej. gps-silice-01)")
    parser.add_argument("vehicle_id", help="Identificador de la unidad (ej. unit-01)")
    parser.add_argument("--route", default="route-l2", help="Ruta asignada (default: route-l2)")
    parser.add_argument("--name", default=None, help="Nombre visible de la unidad")
    parser.add_argument(
        "--occupancy",
        default="unknown",
        choices=("low", "medium", "high", "unknown"),
        help="Nivel de ocupación inicial",
    )
    args = parser.parse_args(argv)

    postgres_url = os.getenv("POSTGRES_URL", "")
    if not postgres_url:
        print("Error: POSTGRES_URL no está definido en el entorno.", file=sys.stderr)
        return 1

    result = provision_hardware_device(
        postgres_url,
        args.device_id.strip(),
        args.vehicle_id.strip(),
        route_id=args.route.strip(),
        display_name=args.name.strip() if args.name else None,
        occupancy_level=args.occupancy,
    )

    sample_payload = json.dumps(
        {
            "schema_version": 1,
            "device_id": result["device_id"],
            "vehicle_id": result["vehicle_id"],
            "seq": 1,
            "observed_at": "2026-12-16T00:00:00Z",
            "position": {
                "lat": 19.62211,
                "lon": -99.16299,
                "speed_mps": 8.3,
                "accuracy_m": 4.7,
                "heading_deg": 124.5,
                "satellites": 10,
            },
        }
    )

    print("Dispositivo aprovisionado correctamente (guarda este token; no se vuelve a mostrar):")
    print(f"  device_id  : {result['device_id']}")
    print(f"  vehicle_id : {result['vehicle_id']}")
    print(f"  route_id   : {result['route_id']}")
    print(f"  header     : Authorization: Device {result['token']}")
    print("\nPrueba rápida con curl:")
    print(
        "  curl -X POST http://100.72.215.34:5000/v1/telemetry \\\n"
        "    -H 'Content-Type: application/json' \\\n"
        f"    -H 'Authorization: Device {result['token']}' \\\n"
        f"    -d '{sample_payload}'"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
